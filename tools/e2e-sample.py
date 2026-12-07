#!/usr/bin/env python3
"""端到端验收采样：把所有修复装上之后，M3 到底能不能跑通完整流程？

    $env:FLASHPOINT_API_KEY = ...
    python tools/e2e-sample.py --rounds 8

## 为什么不再做 A/B

2026-10-04 这一天做了一连串 A/B，**每一个都只有每臂 4 次**
（本项目第八次栽在小样本上）。而这些 A/B 加起来回答的还是同一个问题：

> 现在这条链路，端到端跑得通吗？

所以不再拆臂，**直接加大端到端采样**，并把失败**分类**记下来。
分类是重点：今天三次诊断的结论都被我自己**错误的分类**带偏过，
所以分类口径必须写死在这里，而不是每次临时写。

## 分类口径（写死，且顺序有意义）

| 类别 | 判据 | 为什么单独列 |
|---|---|---|
| `accepted` | 过契约 | — |
| `truncated` | `Model output was incomplete` | 输出被长度截断 |
| `json_syntax` | 解析器报 `json 自己的判定` | **真语法坏**，本产品不修 |
| `json_strict` | `repaired but then rejected by the strict checks` | ⚠️ **语法是好的**，被重复键/非有限数字拒 |
| `shape` | 契约抱怨**字段/数组数量** | 骨架正对着这类 |
| `content` | 引文/锚点/类别等**语义**问题 | 契约该拒的 |
| `timeout` | 连接或超时 | — |

⚠️ **`json_syntax` 与 `json_strict` 必须分开**——这是本项目第三次栽在这：
`parse_lenient` 抛错不等于「语法坏了」，它也会因为重复键抛。
把两者混为一谈时，我一度把「4 次里 2 次失败」读成「修复无效」，
**而那 2 次的语法其实完全正确**。**判据算错，结论就反。**

⚠️ **`shape` 必须排在 `content` 之前判**——`candidates[0]...` 这种文案
既是形状问题又带候选关键词，顺序反了会被误记成语义问题。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))  # 同目录的 _key
from _key import load_key

ROOT = Path(__file__).resolve().parents[1]

sys.path.insert(0, str(Path(__file__).resolve().parent))  # 同目录的 _evidence_stamp
from _evidence_stamp import stamp
sys.path.insert(0, str(ROOT))

from app.fusion.engine import inspect_packages, synthesize   # noqa: E402

ENDPOINT = os.environ.get('FLASHPOINT_ENDPOINT', 'https://api.minimax.cn/v1/chat/completions')
MODEL = os.environ.get('FLASHPOINT_MODEL', 'MiniMax-M3')
THINKING = os.environ.get('FLASHPOINT_THINKING', 'disabled')
MAX_TOKENS = int(os.environ.get('FLASHPOINT_MAX_TOKENS', '32768'))
TIMEOUT = int(os.environ.get('FLASHPOINT_TIMEOUT', '400'))
DEST = ROOT / 'app' / 'fusion' / 'evaluations' / 'e2e-sample.json'
#: 供 config_guard 比对；由 main() 按 --with-skeleton 赋值
skeleton_flag = 'on'
#: 供 config_guard 比对；由 main() 按 --carrier 赋值
carrier_flag = 'json'
count_brief_flag = 'off'

GOAL = '把静态分析里的证据链方法用到设备密钥证明上'
PAIR = ('ast-static-scan-arch', 'device-key-attestation')

#: 鉴权失败的迹象。**这不是产品行为**，不该写进留档（见 write_guard）。
AUTH_HINT = re.compile(
    r'login fail|密钥无效|未提供|unauthor|invalid api key|401', re.I)

#: 契约抱怨**字段/数组数量**的那些。注意 `candidates[...]` 也在里面，
#: 所以本判据**必须排在语义判据之前**。
SHAPE = re.compile(
    r'must hold exactly|Invalid array length|multiplicities|'
    r'缺少 \[|多出 \[|not one of|is not of type|'
    r'has fewer|has more|Exact number|恰好|必须恰好|数量|长度')
CONTENT = re.compile(
    r'Evidence|quotation|anchor|reanchor|coverage|retention|'
    r'blocked|blocker|outcome_class|gaps_to_fill|引文|归属|方向')


def classify(message: str) -> str:
    """把一次失败归到**唯一一个**类别。顺序即优先级，别随便改。"""
    if 'Model output was incomplete' in message or 'requested tools' in message:
        return 'truncated'
    # ⚠️ 语法坏 vs 语法好但被我们拒——两者都从 parse_lenient 抛出，**必须分开**。
    if 'repaired but then rejected by the strict checks' in message:
        return 'json_strict'
    if 'json 自己的判定' in message or 'not one this product repairs' in message:
        return 'json_syntax'
    if 'connection/timeout' in message or 'IncompleteRead' in message:
        return 'timeout'
    if SHAPE.search(message):
        return 'shape'
    if CONTENT.search(message):
        return 'content'
    return 'other'


def locate(name: str) -> Path:
    for folder in ('skillhub-skill', 'app/examples'):
        p = ROOT / folder / name
        if (p / 'SKILL.md').exists():
            return p
    raise SystemExit('missing package: ' + name)


def one(packet, key: str, n: int, carrier: str = 'json',
         count_brief: bool = False) -> dict:
    t0 = time.time()
    try:
        out = synthesize(packet, endpoint=ENDPOINT, model=MODEL, api_key=key,
                         timeout=TIMEOUT, max_tokens=MAX_TOKENS,
                         thinking=THINKING or None, carrier=carrier,
                         count_brief=count_brief)
    except Exception as exc:
        message = '%s: %s' % (type(exc).__name__, exc)
        return {'round': n, 'outcome': classify(message),
                'elapsed': round(time.time() - t0, 1),
                'detail': message[:500]}
    reanchor = out.get('reanchor') or {}
    return {
        'round': n, 'outcome': 'accepted', 'elapsed': round(time.time() - t0, 1),
        'candidates': len(out['result']['candidates']),
        'reanchor_fixed': reanchor.get('fixed'),
        'reanchor_unfixed': len(reanchor.get('rejected') or []),
        'json_repairs': len(out.get('json_repairs') or []),
        'assembly_pinned': len((out.get('assembly') or {}).get('pinned') or []),
        'classes': sorted(c['claimed_class'] for c in
                          ((out.get('spark') or {}).get('candidates') or [])),
    }


def write_guard(records: list) -> str:
    """**没认证过、或配置对不上，就不许覆盖留档。**

    实测事故两次：
    1. 用占位密钥跑 `--rounds 1`，服务商回「login fail」，
       脚本照样把 n=8 的真实 `e2e-sample.json` 覆盖成了 1 轮占位数据。
    2. `DEST` 写死，跑 n≥16 会把 n=8 的基线覆盖掉——
       而基线正是**唯一的前瞻对照物**，覆盖之后就没有「改造前」可依。

    留档是**证据**。返回空串表示可以写；否则返回拒绝理由。
    """
    if not records:
        return '没有任何采样结果'
    if all(r['outcome'] == 'other' and AUTH_HINT.search(r.get('detail') or '')
           for r in records):
        return ('全部 %d 次都卡在鉴权上（服务商说 login fail / 密钥无效）。'
                '这不是产品行为，留档保持原样。' % len(records))
    return ''


def config_guard(rounds: int, force: bool) -> str:
    """配置与既有留档不一致时拒绝覆盖，除非显式 `--force`。"""
    if force or not DEST.is_file():
        return ''
    try:
        old = json.loads(DEST.read_text(encoding='utf-8'))
    except (json.JSONDecodeError, OSError):
        return ''
    diffs = []
    if old.get('rounds') != rounds:
        diffs.append('rounds %s → %d' % (old.get('rounds'), rounds))
    if old.get('model') != MODEL:
        diffs.append('model %s → %s' % (old.get('model'), MODEL))
    if old.get('with_skeleton') != skeleton_flag:
        diffs.append('with_skeleton %s → %s'
                     % (old.get('with_skeleton'), skeleton_flag))
    if old.get('carrier') != carrier_flag:
        diffs.append('carrier %s → %s' % (old.get('carrier'), carrier_flag))
    if str(old.get('count_brief', 'off')) != count_brief_flag:
        diffs.append('count_brief %s → %s'
                     % (old.get('count_brief', 'off'), count_brief_flag))
    if not diffs:
        return ''
    return ('既有留档的配置与本次不同（%s）。基线是唯一的对照物，'
            '覆盖后就没有「改造前」可依。改用新文件名，或加 --force 明确覆盖。'
            % '；'.join(diffs))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--rounds', type=int, default=8)
    ap.add_argument('--with-skeleton', choices=('on', 'off'), default='on')
    ap.add_argument('--carrier', choices=('json', 'tool'), default='json',
                    help="结构化结果的承载通道：json=裸 JSON 正文；"
                         "tool=function-call 的 arguments（P0-C，默认关闭）")
    ap.add_argument('--count-brief', choices=('on', 'off'), default='off',
                    help='把契约的数量边界用人话再讲一遍（P1 窄化版，'
                         '从 schema 自动生成，默认关闭）')
    ap.add_argument('--force', action='store_true',
                    help='配置与既有留档不同时也明确覆盖（默认拒绝）')
    ap.add_argument('--out', help='另存到指定文件名，不动既有留档')
    args = ap.parse_args()
    global DEST, skeleton_flag, carrier_flag, count_brief_flag
    if args.out:
        DEST = ROOT / 'app' / 'fusion' / 'evaluations' / args.out
    skeleton_flag = args.with_skeleton
    carrier_flag = args.carrier
    count_brief_flag = args.count_brief
    key = load_key()
    if not key:
        print('缺少 FLASHPOINT_API_KEY（只从环境变量读）')
        return 1

    packet = inspect_packages(locate(PAIR[0]), locate(PAIR[1]), goal=GOAL)
    blocked = config_guard(args.rounds, args.force)
    if blocked:
        print('拒绝写留档：%s' % blocked)
        print('留档 %s 保持原样。' % DEST.name)
        return 1

    records = []
    for n in range(1, args.rounds + 1):
        rec = one(packet, key, n, args.carrier,
                   args.count_brief == 'on')
        records.append(rec)
        print('第 %2d 次 -> %-12s %5.1fs  %s'
              % (n, rec['outcome'], rec['elapsed'],
                 rec.get('detail', '')[:80]), flush=True)

    dist = {}
    for r in records:
        dist[r['outcome']] = dist.get(r['outcome'], 0) + 1
    accepted = [r for r in records if r['outcome'] == 'accepted']

    blocked = write_guard(records)
    if blocked:
        print('\n拒绝写留档：%s' % blocked)
        print('留档 %s 保持原样。' % DEST.name)
        return 1

    DEST.write_text(json.dumps(stamp(
        {'when': '2026-10-04', 'goal': GOAL, 'pair': list(PAIR), 'model': MODEL,
         'thinking': THINKING, 'max_completion_tokens': MAX_TOKENS,
         'with_skeleton': args.with_skeleton,
         'count_brief': args.count_brief,
         'all_fixes_in_place': ['skeleton_wired', 'json_repair', 'unfence',
                                'quote_escape_prompt_invariant',
                                'relocation_mark_stripped'],
         'note': '分类口径见本文件模块 docstring；json_syntax 与 json_strict 必须分开',
         'rounds': args.rounds, 'distribution': dist, 'records': records}),
        ensure_ascii=False, indent=2), encoding='utf-8')

    print('\n分布（%d 次采样）' % len(records))
    for k in sorted(dist):
        print('  %-12s %d  (%.0f%%)' % (k, dist[k], 100.0 * dist[k] / len(records)))
    if accepted:
        print('\n通过 %d 次。重锚定 修正/未能重锚：%s'
              % (len(accepted),
                 [(r['reanchor_fixed'], r['reanchor_unfixed']) for r in accepted]))
    print('\n留档 → %s' % DEST.name)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
