"""量一条曲线：**单次输出压到多小，断裂率才可接受。**

    python tools/size-break-curve.py --rounds 4

## 为什么先量这个，而不是直接做分段

`fulltext-n16-fingerprint.txt` 量出来：断点占全文的比例在 **1.5% ～ 100%** 之间，
中位 42%，**极差 65 倍**。

→ **任何固定切分点都不可靠。** 「用历史断点选切分点」只在同一次运行内成立，
而要同一次运行内知道断点就得先跑完整篇——自相矛盾。
→ 真正该回答的是：**单次输出压到多小，断裂率才可接受。**

## 四个尺寸档

| 档 | 只要求输出 | 预期规模 |
|---|---|---|
| `reviews` | `direction_reviews` | 最小 |
| `one_candidate` | `candidates[0]` 单个对象 | 小 |
| `profiles` | `profiles` | 中 |
| `candidates` | `candidates` 三条 | 大 |

`full` 档**复用已有的 16 份**（`fulltext-n16`），不重跑。

## 诚实的说明：这不是「只改长度」

每一档改的是**任务**（只写一段），不是「同一任务但写短点」。
HTTP 黑盒下没法只改长度而保持任务不变。
所以本实验量的是「**限制任务 → 输出变小 → 断裂率变化**」，
正是 P3 分段设计要依赖的那条关系。**不要把它读成「长度是唯一变量」。**

## 三条判据必须一起看

1. **合法性**：严格 `json.loads` 过不过
2. **实际尺寸**：模型真的写了多少字（不是我们要求多少）
3. **要求的那段写全了没**：条数 ≥ 骨架钉死的数量

只看第 1 条会得出错误结论——tool 臂 8/8 合法却只有 1/8 完整。
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from collections import Counter
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
sys.path.insert(0, str(ROOT))

from _key import load_key                                    # noqa: E402
from app.fusion import providers                             # noqa: E402
from app.fusion.completeness import classify                # noqa: E402
from app.fusion.engine import (inspect_packages, messages, request_model,   # noqa: E402
                               unfence, skeleton)

EVAL = ROOT / 'app' / 'fusion' / 'evaluations'
ENDPOINT = 'https://api.minimax.cn/v1/chat/completions'
MODEL = 'MiniMax-M3'
PAIR = ('ast-static-scan-arch', 'device-key-attestation')
GOAL = '把静态分析里的证据链方法用到设备密钥证明上'
MAX_TOKENS, TIMEOUT = 32768, 400

#: 每一档：名字 → (要求模型只输出什么, 该档数哪个顶层键, 该档**期望写几条**)
#:
#: ⚠️ **期望条数必须 > 0，否则这一档是废的。**
#: 第一版有 `reviews` 档（direction_reviews），而这个 packet 的
#: `rule_directions.suggestions` **是空的** → 要求数 0 → 模型正确地回了 24 字符
#: `{}`。不查要求数的话，24 字符 + legal=True 看起来就像
#: 「压小输出就成功」——**那正是本实验要防的那个陷阱**。
#: 所以下面每档都写死期望条数，且运行前硬校验。
ARMS = {
    'one_candidate':  ('`candidates` 里的**第一条**（只要一个候选对象）',
                       'candidates', 1),
    'two_candidates': ('`candidates` 里的**前两条**',
                       'candidates', 2),
    'candidates':     ('`candidates`（orientation 为 A、B、C 各一条）',
                       'candidates', 3),
    'profiles':       ('`profiles`（A、B 两个包各自的能力/留存/依赖/缺口）',
                       'profiles', 2),
}

DIRECTIVE = ('\n\n【本次只写一段】只输出 {what} 这一个顶层键，'
             '其余顶层键一律不要出现。仍必须输出一个完整的、合法的 JSON 对象。')


def locate(name):
    for folder in ('skillhub-skill', 'app/examples'):
        p = ROOT / folder / name
        if (p / 'SKILL.md').exists():
            return p
    raise SystemExit('missing package: ' + name)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--rounds', type=int, default=4)
    ap.add_argument('--stem', default='size-curve')
    ap.add_argument('--only', choices=sorted(ARMS), help='只跑一档（调试用）')
    args = ap.parse_args()

    dest = EVAL / (args.stem + '.json')
    if dest.exists():
        print('拒绝：%s 已存在。换 --stem。' % dest.name)
        return 1
    key = load_key()
    if not key:
        print('缺少密钥（只从环境变量或本地文件读）')
        return 1

    packet = inspect_packages(locate(PAIR[0]), locate(PAIR[1]), goal=GOAL)
    pre = skeleton(packet)
    need = {s: len(pre.get(s) or []) for s in ('profiles', 'candidates',
                                                'direction_reviews')}

    arms = {args.only: ARMS[args.only]} if args.only else ARMS

    # **废档硬失败**：要求数为 0 的档位不许跑。理由见 ARMS 处的注释——
    # 它会产出「24 字符 + 合法」这种看着极好、实则无意义的点。
    dead = [name for name, (_w, _k, want) in arms.items()
            if want > 0 and need[_k] < want]
    if dead:
        print('拒绝：%s 在这个 packet 上要求数不够（骨架 %s）——'
              '这一档会退化成「没东西可写」。换包或换档位。'
              % ('、'.join(dead), need))
        return 1

    records = []
    for arm, (what, key_name, want) in arms.items():
        wire = messages(packet)
        wire[-1] = dict(wire[-1])
        wire[-1]['content'] = wire[-1]['content'] + DIRECTIVE.format(what=what)
        extra = {'thinking': {'type': 'disabled'}}
        _h, body, _u = providers.build_request('openai', wire, MODEL, MAX_TOKENS,
                                              extra, endpoint=ENDPOINT)
        for n in range(1, args.rounds + 1):
            t0 = time.time()
            rec = {'arm': arm, 'round': n, 'key': key_name,
                   'required': want, 'contract_requires': need[key_name]}
            try:
                raw = request_model(ENDPOINT, key, body, TIMEOUT)
            except Exception as exc:
                # ⚠️ **必须区分「本地 bug」和「传输失败」。**
                # 第一版把保存文件的变量也命名成 `body`，覆盖了那一档复用的
                # 请求体，于是第 2 轮起 `request_model` 收到的是 WindowsPath，
                # 抛 TypeError——而留档里记成「传输失败」。
                # **本地 bug 伪装成网络问题，比崩了更坏。**
                kind = ('local_bug' if isinstance(exc, (TypeError, AttributeError,
                                                        NameError, KeyError))
                        else 'transport')
                rec.update(outcome='error', error_kind=kind,
                           exc_type=type(exc).__name__,
                           detail='%s: %s' % (type(exc).__name__, exc)[:200])
                print('%-14s 第%d次：**%s** %s' % (arm, n, kind,
                                               str(exc)[:70]), flush=True)
                records.append(rec)
                continue
            text = unfence(providers.parse_response('openai', raw)['text'])
            rec.update(elapsed=round(time.time() - t0, 1), chars=len(text),
                       finish=raw['choices'][0].get('finish_reason'))
            try:
                obj = json.loads(text)
            except ValueError as exc:
                out_path = EVAL / ('%s-%s-r%02d.txt' % (args.stem, arm, n))
                out_path.write_text(text, encoding='utf-8')
                rec['file'] = out_path.name
                rec.update(outcome='broken', legal=False, count=None, want=want,
                           verdict=classify(text, pre).verdict,
                           json_error=str(exc)[:80])
                print('%-14s 第%d次：%-6d字 断裂（%s）  %.0fs'
                      % (arm, n, rec['chars'], rec['verdict'], rec['elapsed']),
                      flush=True)
                records.append(rec)
                continue
            got = len(obj.get(key_name) or []) if isinstance(obj, dict) else 0
            out_path = EVAL / ('%s-%s-r%02d.txt' % (args.stem, arm, n))
            out_path.write_text(text, encoding='utf-8')
            rec['file'] = out_path.name
            rec.update(outcome='ok', legal=True, count=got, want=want,
                       verdict=classify(text, pre).verdict,
                       enough=got >= want)
            print('%-14s 第%d次：%-6d字 合法 %s=%d/%d %s  %.0fs'
                  % (arm, n, rec['chars'], key_name, got, want,
                     '✓' if rec['enough'] else '✗', rec['elapsed']), flush=True)
            records.append(rec)

    dest.write_text(json.dumps(
        {'when': '2026-10-06', 'endpoint': ENDPOINT, 'model': MODEL,
         'rounds_per_arm': args.rounds, 'arms': list(arms), 'required': need,
         'note': '每一档改的是**任务**（只写一段），不是「同一任务但写短点」。'
                 'HTTP 黑盒下无法只改长度。',
         'records': records}, ensure_ascii=False, indent=2), encoding='utf-8')
    print('\n留档 → %s' % dest.name)
    report(dest, need)
    return 0


def report(dest, need):
    data = json.loads(dest.read_text(encoding='utf-8'))
    recs = data['records']
    lines = ['=' * 92, '输出尺寸 vs 断裂率（单次只写一段）', '=' * 92,
             'full 档基线取自 fulltext-n16（16 份：中位 24700 字，严格 JSON 0/16 合法）',
             '', '%-16s %6s %6s %8s %8s %10s'
             % ('档', '样本', '合法', '中位字数', '达档', '中位耗时')]
    for arm in data['arms'] + ['full(基线)']:
        rs = [r for r in recs if r['arm'] == arm]
        if not rs:
            lines.append('%-16s %6d %6s %8s %8s %10s'
                         % (arm, 16, '0/16', '24700', '0/16', '113s'))
            continue
        n = len(rs)
        legal = sum(1 for r in rs if r.get('legal'))
        enough = sum(1 for r in rs if r.get('enough'))
        sizes = [r['chars'] for r in rs if r.get('chars')]
        ts = [r['elapsed'] for r in rs if r.get('elapsed')]
        lines.append('%-16s %6d %6s %8s %7s %10s'
                     % (arm, n, '%d/%d' % (legal, n),
                        int(statistics.median(sizes)) if sizes else '-',
                        '%d/%d' % (enough, n),
                        '%.0fs' % statistics.median(ts) if ts else '-'))
    lines += ['', '-' * 92,
              '**读法**：档位越小，字数越小，合法率与「段写全」应当同时上升。',
              '若「合法率上升但段写全没上升」，说明它只是把失败搬了个地方——',
              '那正是 P0-C 栽过的坑（语法 0/16 → 0/8，完整率没动）。']
    out = '\n'.join(lines)
    (EVAL / 'size-break-curve.txt').write_text(out, encoding='utf-8')
    print('\n' + out)
    print('\n留档 → size-break-curve.txt')


if __name__ == '__main__':
    raise SystemExit(main())
