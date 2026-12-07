"""抓失败的**原始正文**，看错误位置到底长什么样。

    $env:FLASHPOINT_API_KEY = ...
    python tools/capture-failures.py --rounds 6

## 为什么必须看原文

2026-10-04 那天，「看原始输出」每次都推翻了我的假设：
- 以为只有 1 处尾随逗号 → 真实有 5 处
- 以为是数组缺逗号 → 真实是引号转义不配对
- 以为提示词修好了语法 → n=8 之后仍有 4/8

而 `Expecting ',' delimiter` 这句话**已经误导过我两次**：
它说的是「这里少了个逗号」，但真实原因可能是**别的东西把结构弄坏了**，
报错位置只是**症状出现的地方**，不是病因。

## 这个脚本抓什么

对每个失败样本：原文 + 报错位置 + **该位置前后各 400 字符**。
看到上下文才知道是「多一个逗号」还是「字符串提前结束」还是「括号层级错了」。

**只抓失败的**——成功的没有诊断价值。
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

from app.fusion.engine import (inspect_packages, messages, request_model,   # noqa: E402
                               _text_files, unfence)
from app.fusion.json_repair import parse_lenient                            # noqa: E402
from app.fusion import providers                                            # noqa: E402

ENDPOINT = os.environ.get('FLASHPOINT_ENDPOINT', 'https://api.minimax.cn/v1/chat/completions')
MODEL = os.environ.get('FLASHPOINT_MODEL', 'MiniMax-M3')
THINKING = os.environ.get('FLASHPOINT_THINKING', 'disabled')
MAX_TOKENS = int(os.environ.get('FLASHPOINT_MAX_TOKENS', '32768'))
TIMEOUT = int(os.environ.get('FLASHPOINT_TIMEOUT', '400'))
DEST = ROOT / 'app' / 'fusion' / 'evaluations' / 'failure-captures.json'
TXT = ROOT / 'app' / 'fusion' / 'evaluations' / 'failure-captures.txt'

GOAL = '把静态分析里的证据链方法用到设备密钥证明上'
PAIR = ('ast-static-scan-arch', 'device-key-attestation')
#: 从报错里抠出 json 的位置（我们自己带上去的，`json 自己的判定：…（…，字符 N）`）
POS = re.compile(r'字符 (\d+)）')
CTX = 400


def locate(name: str) -> Path:
    for folder in ('skillhub-skill', 'app/examples'):
        p = ROOT / folder / name
        if (p / 'SKILL.md').exists():
            return p
    raise SystemExit('missing package: ' + name)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--rounds', type=int, default=6)
    ap.add_argument('--want', type=int, default=3, help='抓够几个失败样本就停')
    args = ap.parse_args()
    key = load_key()
    if not key:
        print('缺少 FLASHPOINT_API_KEY（只从环境变量读）')
        return 1

    packet = inspect_packages(locate(PAIR[0]), locate(PAIR[1]), goal=GOAL)
    wire = messages(packet)
    extra = {'response_format': {'type': 'json_object'}}
    if THINKING:
        extra['thinking'] = {'type': THINKING}
    _h, body, _u = providers.build_request('openai', wire, MODEL, MAX_TOKENS,
                                            extra, endpoint=ENDPOINT)

    captures, report = [], []
    for n in range(1, args.rounds + 1):
        t0 = time.time()
        try:
            raw = request_model(ENDPOINT, key, body, TIMEOUT)
        except Exception as exc:
            report.append({'round': n, 'outcome': 'transport',
                           'detail': str(exc)[:120]})
            print('第 %d 次：传输失败' % n, flush=True)
            continue
        text = providers.parse_response('openai', raw)['text']
        stripped = unfence(text)
        rec = {'round': n, 'elapsed': round(time.time() - t0, 1),
               'chars': len(stripped),
               'finish': raw['choices'][0].get('finish_reason'),
               'completion_tokens': (raw.get('usage') or {}).get('completion_tokens')}
        try:
            parse_lenient(stripped)
            rec['outcome'] = 'parsed'
            print('第 %d 次：解析通过（%d 字）' % (n, len(stripped)), flush=True)
        except Exception as exc:
            message = str(exc)
            rec['outcome'] = 'syntax' if 'json 自己的判定' in message else 'strict'
            rec['message'] = message[:300]
            m = POS.search(message)
            if m:
                pos = int(m.group(1))
                rec['error_pos'] = pos
                rec['context'] = stripped[max(0, pos - CTX):pos + 120]
            captures.append({'rec': rec, 'text': stripped})
            print('第 %d 次：%s%s' % (n, rec['outcome'],
                                     (' @%d' % rec['error_pos']) if m else ''), flush=True)
        report.append(rec)
        if len(captures) >= args.want:
            print('抓够 %d 个失败样本，停。' % args.want, flush=True)
            break

    DEST.write_text(json.dumps(stamp(report, ensure_ascii=False, indent=2), encoding='utf-8'))
    lines = []
    for i, cap in enumerate(captures, 1):
        r = cap['rec']
        lines.append('=' * 100)
        lines.append('失败样本 %d（round %d，%d 字，%s）'
                     % (i, r['round'], r['chars'], r['message'][:90]))
        lines.append('-' * 100)
        lines.append('错误位置 %s 前后各 %d 字符：' % (r.get('error_pos'), CTX))
        lines.append(r.get('context', '(没拿到位置)'))
        lines.append('')
    TXT.write_text('\n'.join(lines), encoding='utf-8')
    print('\n留档 → %s（逐次）与 %s（上下文）' % (DEST.name, TXT.name))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
