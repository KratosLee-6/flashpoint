#!/usr/bin/env python3
"""补足闭环（`synthesize_fill`）× fuse 留档：对 accepted 结果里 `needs_ai_fill`
的候选跑产品既有的第二轮补足，并用同一个核对器复评。

    FLASHPOINT_KEY_FILE=... FLASHPOINT_MODEL=glm-4.5-air \
        python tools/fill-from-fuse.py --evidence fuse-glm45air-gen1.json --round 1 --pick A

## 它验收什么（fill.py 的设计要点）

补完之后**仍由同一个核对器复评**，不信模型说「已补足」：
`disposition` 允许 `still_blocked` / `not_recommended`，`still_missing` 允许诚实说
「这个缺口补不了」。看三件事：
1. 补足请求能否通过 fill 契约（过不了是真实缺陷，不是「模型不行」）；
2. 复评的 disposition / still_missing 是否与第一次的 gaps 对得上；
3. 每个 gap 是否被恰好处理一次（引用指纹核对是 fill.validate 的职责）。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _key import load_key                                    # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.fusion.engine import inspect_packages, synthesize_fill   # noqa: E402

ENDPOINT = os.environ.get('FLASHPOINT_ENDPOINT', 'https://open.bigmodel.cn/api/paas/v4/chat/completions')
MODEL = os.environ.get('FLASHPOINT_MODEL', 'glm-4.5-air')
THINKING = os.environ.get('FLASHPOINT_THINKING', 'disabled')
TIMEOUT = int(os.environ.get('FLASHPOINT_TIMEOUT', '600'))
EVAL = ROOT / 'app' / 'fusion' / 'evaluations'

#: fuse 留档里的包对 → 重建 packet 所需（packet 是确定性的，同参数必得同 packet）
GOALS = {
    ('outline-writer', 'device-key-attestation'): '把设备密钥证明里逐条核验的纪律，用到写作提纲的事实核查上',
    ('anti-cheat-scoring', 'outline-writer'): '把防刷信号计分的阈值与申诉纪律，用到写作提纲的事实核查上',
}


def locate(name: str) -> Path:
    for folder in ('skillhub-skill', 'app/examples'):
        p = ROOT / folder / name
        if (p / 'SKILL.md').exists():
            return p
    raise SystemExit('missing package: ' + name)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--evidence', required=True, help='evaluations 下 fuse 留档文件名')
    ap.add_argument('--round', type=int, default=1, help='取第几轮（1 起）')
    ap.add_argument('--pick', default='A', help='候选朝向 A/B/C')
    ap.add_argument('--stem', default=None)
    args = ap.parse_args()
    stem = args.stem or ('fill-' + args.evidence.replace('.json', '') + '-r%d%s' % (args.round, args.pick))
    dest = EVAL / (stem + '.json')
    if dest.exists():
        print('拒绝：%s 已存在。换 --stem。' % dest.name)
        return 1
    key = load_key()
    if not key:
        print('缺少密钥')
        return 1
    data = json.loads((EVAL / args.evidence).read_text(encoding='utf-8'))
    rec = data['records'][args.round - 1]
    if rec.get('outcome') != 'accepted':
        print('该轮不是 accepted（%s），没有可补足的候选。' % rec.get('outcome'))
        return 1
    a, b = data['a'], data['b']
    goal = data.get('goal') or GOALS.get((a, b), '')
    packet = inspect_packages(locate(a), locate(b), goal=goal)
    cand = next((c for c in rec['result']['candidates']
                 if c['orientation'] == args.pick), None)
    if not cand:
        print('没有朝向 %s 的候选' % args.pick)
        return 1
    gaps = cand.get('gaps_to_fill') or []
    print('候选 %s「%s」：disposition=%s，认领=%s，gaps %d 条'
          % (cand['orientation'], cand['title'], cand['disposition'],
             cand['expected_outcome']['outcome_class'], len(gaps)))
    for g in gaps:
        print('  · %s' % g)
    if not gaps:
        print('该候选没有 gaps_to_fill，不在第 5 类，无需补足。')
        return 1
    t0 = time.time()
    report = synthesize_fill(packet, cand, endpoint=ENDPOINT, model=MODEL, api_key=key,
                             timeout=TIMEOUT, max_tokens=32768,
                             thinking=THINKING or None)
    summary = {
        'when': time.strftime('%Y-%m-%d %H:%M'), 'evidence': args.evidence,
        'round': args.round, 'pick': args.pick, 'model': MODEL,
        'gaps_in': gaps,
        'validated': report.get('validated'),
        'disposition': report.get('disposition'),
        'still_missing': report.get('still_missing'),
        'elapsed_seconds': report.get('elapsed_seconds'),
        'reanchor': report.get('reanchor'),
        'detail': {k: v for k, v in report.items()
                   if k not in ('validated', 'disposition', 'still_missing')},
    }
    dest.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    print('补足 %.0fs：usable_claimed=%s，verified=%s，still_missing=%s'
          % (time.time() - t0, report.get('usable_claimed'),
             report.get('verified'), report.get('still_missing')))
    print('留档 → %s' % dest.name)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
