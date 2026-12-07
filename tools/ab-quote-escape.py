#!/usr/bin/env python3
"""提示词侧预防「JSON 引号转义不配对」的受控对照。

    $env:FLASHPOINT_API_KEY = ...
    python tools/ab-quote-escape.py --rounds 4

## 要验证的假设

2026-10-04 实测：3 次采样里 **2 次**死在同一个缺陷上——

    "Windows 分支条件（platform.system() == \\"Windows"）—— 作为 AST 场景",

模型把 `"Windows"` 的**开引号转义了、闭引号忘了**，字符串提前结束。

**这个缺陷不可代码修复**（要补 `\\"` 就得猜字符串本该在哪里结束 = 替模型改写它的主张）。
所以只剩**提示词侧**这一条路：明确告诉模型别在 JSON 字符串值里直接嵌 `\\"`。

本脚本**不改产品**——它在拼装好的 system 消息后面**追加或不加**那一行，
两个臂走的是同一条验证链，**唯一变量就是那一行提示词**。

## 判据

只看**严格解析是否成功**，不看别的。缺陷率的差别就是答案。
失败样本的 json 原始判定一并记下来——**看缺陷有没有换一种形状**，
而不是只数个数。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))  # 同目录的 _key
from _key import load_key

ROOT = Path(__file__).resolve().parents[1]

sys.path.insert(0, str(Path(__file__).resolve().parent))  # 同目录的 _evidence_stamp
from _evidence_stamp import stamp
sys.path.insert(0, str(ROOT))

from app.fusion.engine import inspect_packages, messages, request_model, unfence  # noqa: E402
from app.fusion.json_repair import parse_lenient                              # noqa: E402
from app.fusion import providers                                              # noqa: E402

ENDPOINT = os.environ.get('FLASHPOINT_ENDPOINT', 'https://api.minimax.cn/v1/chat/completions')
MODEL = os.environ.get('FLASHPOINT_MODEL', 'MiniMax-M3')
THINKING = os.environ.get('FLASHPOINT_THINKING', 'disabled')
MAX_TOKENS = int(os.environ.get('FLASHPOINT_MAX_TOKENS', '32768'))
TIMEOUT = int(os.environ.get('FLASHPOINT_TIMEOUT', '400'))
DEST = ROOT / 'app' / 'fusion' / 'evaluations' / 'ab-quote-escape.json'

GOAL = '把静态分析里的证据链方法用到设备密钥证明上'
PAIR = ('ast-static-scan-arch', 'device-key-attestation')

#: 待验证的那一行。**先在工具里量，验证有效再写进 `contract.PROMPT_INVARIANTS`**——
#: 反过来做就是拿产品赌一个未测的假设，而那正是本项目反复出问题的地方。
LINE = ('JSON string values must never contain a raw escaped quote such as \\". '
        'When a value needs to quote source code that itself uses double quotes, '
        'use single quotes around the code instead of escaping the inner ones, '
        'or describe the construct in words. A missing escape makes the whole '
        'response unparseable and nothing is saved.')


def locate(name: str) -> Path:
    for folder in ('skillhub-skill', 'app/examples'):
        p = ROOT / folder / name
        if (p / 'SKILL.md').exists():
            return p
    raise SystemExit('missing package: ' + name)


def one(packet, key: str, with_line: bool) -> dict:
    wire = messages(packet)
    body_messages = [dict(m) for m in wire]
    if with_line:
        # 只动 system 的末尾，**其他一切不变**——两个臂的差别就只有这一行。
        body_messages[0]['content'] = body_messages[0]['content'] + '\n' + LINE
    extra = {'response_format': {'type': 'json_object'}}
    if THINKING:
        extra['thinking'] = {'type': THINKING}
    _h, body, _u = providers.build_request('openai', body_messages, MODEL, MAX_TOKENS,
                                            extra, endpoint=ENDPOINT)
    t0 = time.time()
    raw = request_model(ENDPOINT, key, body, TIMEOUT)
    text = providers.parse_response('openai', raw)['text']
    rec = {'elapsed': round(time.time() - t0, 1),
           'finish': raw['choices'][0].get('finish_reason')}
    try:
        parse_lenient(unfence(text))
        rec['parse'] = 'OK'
    except Exception as exc:
        message = str(exc)
        # ⚠️ **`parse_lenient` 抛错不等于「语法坏了」。** 它也会因为
        # 「重复键」或「非有限数字」抛——而那两种情况下 **JSON 语法是好的**，
        # 是我们自己的严格检查拒的。
        # ⚠️ 第一版把两者都记成 `FAIL`，于是
        # 「4 次里 2 次失败」被读成「提示词没用」——而真实情况是
        # **那 2 次的语法完全正确**。**判据算错，结论就反了**（本项目第三次栽在这）。
        if 'Duplicate JSON key' in message:
            rec['parse'] = 'DUPLICATE_KEY'      # 语法是好的，我们自己拒的
        elif 'Non-finite' in message:
            rec['parse'] = 'NON_FINITE'         # 同上
        else:
            rec['parse'] = 'SYNTAX'             # 真正的语法问题
        rec['why'] = message[-120:]
    return rec


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--rounds', type=int, default=4)
    args = ap.parse_args()
    key = load_key()
    if not key:
        print('缺少 FLASHPOINT_API_KEY（只从环境变量读）')
        return 1

    packet = inspect_packages(locate(PAIR[0]), locate(PAIR[1]), goal=GOAL)
    arms = {'with_line': [], 'without_line': []}
    for n in range(1, args.rounds + 1):
        for arm, flag in (('with_line', True), ('without_line', False)):
            rec = one(packet, key, flag)
            rec['round'] = n
            arms[arm].append(rec)
            print('%-13s 第 %d 次 -> %-5s %s'
                  % (arm, n, rec['parse'], rec.get('why', '')[:80]), flush=True)

    summary = {}
    for arm, records in arms.items():
        dist = {}
        for r in records:
            dist[r['parse']] = dist.get(r['parse'], 0) + 1
        summary[arm] = {'rounds': len(records), 'outcomes': dist,
                        'syntax_fail': dist.get('SYNTAX', 0),
                        'parse_ok': dist.get('OK', 0),
                        'fail_reasons': [r.get('why', '') for r in records
                                         if r['parse'] != 'OK']}

    DEST.write_text(json.dumps(stamp(
        {'when': '2026-10-04', 'goal': GOAL, 'pair': list(PAIR), 'model': MODEL,
         'line_under_test': LINE,
         'note': '两个臂唯一差别是 system 末尾那一行；产品代码未改。'
                 'OUTCOME 分类：OK / SYNTAX(真语法坏) / DUPLICATE_KEY(语法好、我们拒) / NON_FINITE',
         'arms': arms, 'summary': summary}, ensure_ascii=False, indent=2), encoding='utf-8'))

    print('\n%-14s %-26s %s' % ('臂', '结果分布', '语法失败'))
    for arm, s in summary.items():
        dist = ' '.join('%s=%d' % (k, v) for k, v in sorted(s['outcomes'].items()))
        print('%-14s %-26s %d/%d' % (arm, dist, s['syntax_fail'], s['rounds']))
    print('\n**语法失败才是这条提示词要治的病。**'
          ' DUPLICATE_KEY 语法是好的、是我们自己的严格检查拒的，'
          '**那是另一个类别，别混进来算。**')
    print('\n留档 → %s' % DEST.name)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
