"""抓 function-call 臂的**完整 arguments**——那是判据的阴性对照。

    python tools/capture-toolarm.py --rounds 8

## 为什么需要它

`fulltext-n16` 抓到 16 份失败全文，但**零成功样本**。
只拿失败样本验判据，任何「一律判不完整」的判据看起来都很有用——
没有阴性对照就无法证伪一个判据的分辨力（`completeness-discrimination.py`
正是按这个理由拒判的）。

而 function-call 臂天生就是阴性对照的来源：
`toolcall-probe.json` 已经证明 M3 的 arguments **受 schema 约束**，
所以每一份 arguments 都是**语法合法**的模型产出。
它们在「结构是否合法」这条轴上与 json 臂的 16 份形成对照；
至于在「内容是否写全」这条轴上判成什么，正是要测的。

## 为什么不复用 e2e-sample

`e2e-sample.py` 走 `engine.synthesize`，拿不到原始正文——
在它里面加「先存一次再合成一次」会让**每轮发两次请求**，
成本翻倍且两臂不再可比。所以这里自己发一次请求、直接存 arguments。
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
sys.path.insert(0, str(ROOT))

from _key import load_key                                    # noqa: E402
from app.fusion import providers                             # noqa: E402
from app.fusion.engine import (inspect_packages, messages, request_model,   # noqa: E402
                               result_tool, RESULT_TOOL_NAME)

EVAL = ROOT / 'app' / 'fusion' / 'evaluations'
ENDPOINT = 'https://api.minimax.cn/v1/chat/completions'
MODEL = 'MiniMax-M3'
PAIR = ('ast-static-scan-arch', 'device-key-attestation')
GOAL = '把静态分析里的证据链方法用到设备密钥证明上'
MAX_TOKENS, TIMEOUT = 32768, 400


def locate(name):
    for folder in ('skillhub-skill', 'app/examples'):
        p = ROOT / folder / name
        if (p / 'SKILL.md').exists():
            return p
    raise SystemExit('missing package: ' + name)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--rounds', type=int, default=8)
    ap.add_argument('--stem', default='toolarm-n8')
    ap.add_argument('--force', action='store_true', help='索引已存在时明确覆盖')
    args = ap.parse_args()

    dest = EVAL / (args.stem + '.json')
    if dest.exists() and not args.force:
        print('拒绝：%s 已存在。换 --stem，或加 --force。' % dest.name)
        return 1

    key = load_key()
    if not key:
        print('缺少密钥（只从环境变量或本地文件读）')
        return 1

    packet = inspect_packages(locate(PAIR[0]), locate(PAIR[1]), goal=GOAL)
    wire = messages(packet)
    extra = {'tools': [result_tool()],
             'tool_choice': {'type': 'function',
                             'function': {'name': RESULT_TOOL_NAME}},
             'thinking': {'type': 'disabled'}}
    _h, body, _u = providers.build_request('openai', wire, MODEL, MAX_TOKENS,
                                          extra, endpoint=ENDPOINT)

    records = []
    for n in range(1, args.rounds + 1):
        t0 = time.time()
        rec = {'round': n}
        try:
            raw = request_model(ENDPOINT, key, body, TIMEOUT)
        except Exception as exc:
            rec.update(outcome='error',
                       detail='%s: %s' % (type(exc).__name__, exc)[:200])
            print('第 %2d 次：传输失败' % n, flush=True)
            records.append(rec)
            continue
        choice = raw['choices'][0]
        calls = choice.get('message', {}).get('tool_calls') or []
        rec.update(elapsed=round(time.time() - t0, 1),
                   finish=choice.get('finish_reason'),
                   completion_tokens=(raw.get('usage') or {}).get('completion_tokens'))
        if not calls:
            rec.update(outcome='no_tool_call', chars=0)
            print('第 %2d 次：没有 tool_call（finish=%s）'
                  % (n, rec['finish']), flush=True)
            records.append(rec)
            continue
        arg = (calls[0].get('function') or {}).get('arguments') or ''
        path = EVAL / ('%s-r%02d.txt' % (args.stem, n))
        path.write_text(arg, encoding='utf-8')
        try:
            json.loads(arg)
            legal = True
        except ValueError:
            legal = False
        rec.update(outcome='ok', chars=len(arg), legal_json=legal,
                   file=path.name)
        print('第 %2d 次：%d 字  finish=%-10s 合法JSON=%-5s %.1fs'
              % (n, rec['chars'], rec['finish'], legal, rec['elapsed']), flush=True)
        records.append(rec)

    ok = [r for r in records if r.get('outcome') == 'ok']
    dest.write_text(json.dumps(
        {'when': '2026-10-06', 'endpoint': ENDPOINT, 'model': MODEL,
         'carrier': 'tool', 'stem': args.stem, 'rounds': args.rounds,
         'legal_json': sum(1 for r in ok if r['legal_json']),
         'records': records},
        ensure_ascii=False, indent=2), encoding='utf-8')
    print('\n%d/%d 份 arguments 是合法 JSON。留档 → %s'
          % (sum(1 for r in ok if r['legal_json']), args.rounds, dest.name))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
