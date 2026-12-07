#!/usr/bin/env python3
"""骨架子任务的**受控对照测量**：附上本地空骨架，到底帮不帮上忙？

    $env:FLASHPOINT_API_KEY = ...
    python tools/ab-skeleton.py --rounds 4

## 为什么要专门测它

2026-10-03 接线时**没测**就接了，理由是「减少形状类失败是显然的」。
后来实测六次发现**形状类失败基线本来就是 0**，于是那次测量**在原理上就无法定论**。

**接线本身已由机主裁定保留。** 本脚本负责补上那份缺失的对照：
同一个材料对、同一个模型、同一组参数，**唯一变量是「提示词里附不附骨架」**。

## 两个臂走的是同一条验证链

`synthesize(..., with_skeleton=False)` 只是**不附 `answer_template`**，
装配（`assemble`）与契约（`validate_result`）**完全一样**。
所以差异只能来自模型看到的东西不同，**不会**来自我们放宽了什么。

## 口径

按**失败类别**统计，而不是只看「通过了几次」——
本项目已经吃过六次小样本的亏，**类别分布比通过率更能说明问题**：

| 类别 | 判据 |
|---|---|
| `accepted` | 过契约 |
| `truncated` | `Model output was incomplete` |
| `json` | `Invalid or ambiguous JSON`（本产品修不了的那两类） |
| `shape` | 契约抱怨**字段/数组数量**（骨架正对着这类） |
| `content` | 引文/锚点/类别等**语义**问题 |
| `timeout` | 连接或超时 |
| `other` | 以上都不是 |

**n 每臂默认 4。** 这个量级**不足以定论**（前六轮都栽在小样本上），
所以本脚本只输出读数，**结论留给机主**。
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
DEST = ROOT / 'app' / 'fusion' / 'evaluations' / 'ab-skeleton.json'

GOAL = '把静态分析里的证据链方法用到设备密钥证明上'
PAIR = ('ast-static-scan-arch', 'device-key-attestation')

#: 契约抱怨**字段/数组数量**的那几句 = **形状类**，也就是骨架正对着的那一类。
#: ⚠️ **形状类的判据必须排在语义类之前。** 第一版把 `candidate` 之类放进语义关键词，
#: 结果 `candidates[0].ablation_checks must hold exactly 2`（一眼就是形状类）
#: 被判成了 content —— **分类器自己错了，那一臂的分布就不可信**。
#: 这类工具的错和它要量的东西一样致命：**量错了还给人看，比不量更坏**。
SHAPE = re.compile(
    r'must hold exactly|Invalid array length|multiplicities|'
    r'缺少 \[|多出 \[|not one of|is not of type|'
    r'has fewer|has more|Exact number|exact count|'
    r'恰好|必须恰好|数量|长度')


def classify(message: str) -> str:
    if 'Model output was incomplete' in message or 'requested tools' in message:
        return 'truncated'
    if 'Invalid or ambiguous JSON' in message:
        return 'json'
    if 'connection/timeout' in message or 'IncompleteRead' in message:
        return 'timeout'
    # **形状类先判。** 顺序反了就会把数组数量问题误记成语义问题。
    if SHAPE.search(message):
        return 'shape'
    if any(k in message for k in ('Evidence', 'quotation', 'anchor', 'reanchor',
                                   'coverage', 'retention', 'blocked',
                                   'blocker', 'outcome_class', 'gaps_to_fill')):
        return 'content'
    return 'other'


def locate(name: str) -> Path:
    for folder in ('skillhub-skill', 'app/examples'):
        p = ROOT / folder / name
        if (p / 'SKILL.md').exists():
            return p
    raise SystemExit('missing package: ' + name)


def one_round(packet, with_skeleton: bool, key: str) -> dict:
    started = time.time()
    try:
        out = synthesize(packet, endpoint=ENDPOINT, model=MODEL, api_key=key,
                         timeout=TIMEOUT, max_tokens=MAX_TOKENS,
                         thinking=THINKING or None, with_skeleton=with_skeleton)
    except Exception as exc:
        message = '%s: %s' % (type(exc).__name__, exc)
        return {'outcome': classify(message), 'elapsed': round(time.time() - started, 1),
                'detail': message[:400]}
    reanchor = out.get('reanchor') or {}
    spark = out.get('spark') or {}
    return {
        'outcome': 'accepted',
        'elapsed': round(time.time() - started, 1),
        'candidates': len(out['result']['candidates']),
        'reanchor_fixed': reanchor.get('fixed'),
        'reanchor_unfixed': len(reanchor.get('rejected') or []),
        'json_repairs': len(out.get('json_repairs') or []),
        'assembly_truncated': len((out.get('assembly') or {}).get('truncated') or []),
        'assembly_pinned': len((out.get('assembly') or {}).get('pinned') or []),
        'classes': sorted(c['claimed_class'] for c in (spark.get('candidates') or [])),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--rounds', type=int, default=4, help='每个臂的采样次数')
    args = ap.parse_args()

    key = load_key()
    if not key:
        print('缺少 FLASHPOINT_API_KEY（只从环境变量读，不要作为命令行参数传入）')
        return 1

    packet = inspect_packages(locate(PAIR[0]), locate(PAIR[1]), goal=GOAL)
    arms = {'skeleton_on': [], 'skeleton_off': []}
    for round_no in range(1, args.rounds + 1):
        for arm, flag in (('skeleton_on', True), ('skeleton_off', False)):
            rec = one_round(packet, flag, key)
            rec['round'] = round_no
            arms[arm].append(rec)
            print('%-13s 第 %d 次 -> %-10s %s'
                  % (arm, round_no, rec['outcome'], rec.get('detail', '')[:90]), flush=True)

    summary = {}
    for arm, records in arms.items():
        counts = {}
        for r in records:
            counts[r['outcome']] = counts.get(r['outcome'], 0) + 1
        fixed = [r['reanchor_fixed'] for r in records if r['outcome'] == 'accepted']
        unfixed = [r['reanchor_unfixed'] for r in records if r['outcome'] == 'accepted']
        summary[arm] = {
            'rounds': len(records), 'counts': counts,
            'accepted': counts.get('accepted', 0),
            'reanchor_fixed': fixed, 'reanchor_unfixed': unfixed,
            'elapsed': [r['elapsed'] for r in records],
        }

    DEST.write_text(json.dumps(stamp(
        {'when': '2026-10-04', 'goal': GOAL, 'pair': list(PAIR), 'model': MODEL,
         'thinking': THINKING, 'max_completion_tokens': MAX_TOKENS,
         'note': '每臂样本量小，只报读数不下结论',
         'arms': arms, 'summary': summary}, ensure_ascii=False, indent=2), encoding='utf-8'))

    print('\n%-14s %-28s %s' % ('臂', '失败类别分布', '重锚定 修正/未能重锚'))
    for arm, s in summary.items():
        dist = ' '.join('%s=%d' % (k, v) for k, v in sorted(s['counts'].items()))
        print('%-14s %-28s %s' % (arm, dist, '%s / %s' % (s['reanchor_fixed'],
                                                s['reanchor_unfixed'])))
    print('\n留档 → %s' % DEST.name)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
