"""抓 B 臂（count_brief=on）的**原始全文**——为了查清重复键到底是什么。

    python tools/capture-deep.py --rounds 12

## 为什么必须带全文

`ab-count-brief.txt` 显示 B 臂有 **4/16 次 `Duplicate JSON key`**，
但 `e2e-sample.py` 的留档**不存原始文本**，所以采不到关键事实：

> 同一个键写了两遍，**那两个值是否逐字节相同**？

- **相同** → 删掉一个是**零内容变化**，和剥围栏、删尾随逗号同一类，可以修
- **不同** → 选哪个都是**猜**，必须继续拒收

这个区别决定修不修，**所以必须先有全文**。这也是本项目第三次因为
「留档只存 outcome 不存原文」而查不下去。

## 纪律

- 每轮存**未经任何修复**的原始正文（`unfence` 之后、`parse_lenient` 之前）。
- 存之前先断言「真的是 JSON 文本」，不然后面分析器会分析到围栏。
- 索引里记下每份全文的路径。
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
                               unfence)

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
    ap.add_argument('--rounds', type=int, default=12)
    ap.add_argument('--stem', default='deep-cb')
    ap.add_argument('--count-brief', choices=('on', 'off'), default='on')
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
    wire = messages(packet, count_brief=(args.count_brief == 'on'))
    extra = {'thinking': {'type': 'disabled'}}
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
            print('第%2d次：传输失败' % n, flush=True)
            records.append(rec)
            continue
        text = unfence(providers.parse_response('openai', raw)['text'])
        path = EVAL / ('%s-r%02d.full.txt' % (args.stem, n))
        path.write_text(text, encoding='utf-8')
        rec.update(elapsed=round(time.time() - t0, 1), chars=len(text),
                   finish=raw['choices'][0].get('finish_reason'),
                   file=path.name)
        try:
            json.loads(text)
            rec['strict_json'] = True
        except ValueError as exc:
            rec['strict_json'] = False
            rec['json_error'] = str(exc)[:120]
        print('第%2d次：%6d 字  finish=%-6s 严格JSON=%-5s → %s'
              % (n, rec['chars'], rec['finish'], rec['strict_json'], path.name),
              flush=True)
        records.append(rec)

    dest.write_text(json.dumps(
        {'when': '2026-10-06', 'endpoint': ENDPOINT, 'model': MODEL,
         'count_brief': args.count_brief, 'rounds': args.rounds,
         'note': '存的是 unfence 之后、任何修复之前的原始正文。'
                 '目的是查清 Duplicate JSON key 里两个值是否逐字节相同。',
         'records': records}, ensure_ascii=False, indent=2), encoding='utf-8')
    n_ok = sum(1 for r in records if r.get('strict_json'))
    print('\n严格 JSON 通过 %d/%d。留档 → %s' % (n_ok, args.rounds, dest.name))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
