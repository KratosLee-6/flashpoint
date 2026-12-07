#!/usr/bin/env python3
"""**失效面优先为何不触发** —— 分布诊断（零模型调用、确定性）。

    python app/fusion/evaluations/collision_path.py            # 打印分布
    python app/fusion/evaluations/collision_path.py --write    # 刷新冻结基线

## 它要回答的问题

`collision_gold.py` 量出一个反常的数：`degenerate_share = 94.3%`——
`collide.py` 在真实材料上几乎只跑它自己称作**主路径**的「失效面优先」，
而后者只产出 5.9%。

**但那个数不解释「为什么」。** 本脚本把断在哪一步逐层拆开。

## 断点在哪：一层层往下查

`collide()` 只有两个能提前退出的地方，而**第一个根本不是原因**：

| 断点 | 含义 | 2026-10-04 实测 |
|---|---|---|
| S1 | `shared_axes` 为空 → `collide()` 直接 return | **0 对** |
| S2 | `shared_axes` 非空，但 `bridge_failures` 的 `gaps` 为空 → 退化路径接管 | **28 对** |
| S3 | `gaps` 非空，但候选全被丢进 `unanchored`（没抓手） | **7 对** |
| — | 走失效面路径且拿到抓手 | **1 对** |

所以**主路径不触发的原因不在 `collide()`，在 `bridge_failures` 的判据链**：

    1. 从一侧 `conditions` 抽**强场景词**
       —— 只从**引号字面量**或 **`==` 右值**里抽
    2. 该词首字母大写，或含 `/` `.`   ← 才算「强」
    3. 另一侧 `constraints` 里没提这个词  ← 才算一个 gap

**实测 36 对里 28 对连第 1 步都过不去**——两侧都抽不出强场景词。

## 为什么抽不出来（这是本诊断的真正结论）

逐包量下来，**9 个包里只有 1 个抽得出强场景词**（`device-key-attestation` 的 `Windows`）。
其余的条件分支长这样：

    if k not in ALLOWED_KEYS:              ← `not in` 不是 `==`，抽不出
    if not g or g in [".", "..", "/"]:      ← 同上
    if env_var_name not in env:            ← 同上
    if scan["critical"]:                   ← 引号里的 critical 小写 → 降级成 weak
    「新模型一定更好」这个假设被当成事实写进报告   ← 中文自然语言，压根不是代码
    Regex 模式：「open(image_path, "rb")」   ← 引号里的 rb 在 stop 词表里

**换句话说：失效面能不能产出，取决于包的条件分支是否恰好写成
`X == "ProperNoun"` 这种形态。** 这不是算法「弱」，是**判据窄到只在一种书写风格下成立**。

## 它不做什么

**它不判断这是不是缺陷。** 放宽 `_scenario_terms` 的抽取范围是一个可能的修法，
但 `capability._scenario_terms` 的 docstring 明确写着：

> 噪声比漏报更糟：每个 gap 都要有人或模型去处理，噪声会淹没真信号。

所以放宽会换来多少真信号、又会引入多少 `nonce`/`val`/`tid` 这类噪声，
**必须先量**。本脚本只负责把现状量清楚，修法与口径由机主定。
"""
from __future__ import annotations

import argparse
import itertools
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from app.fusion.capability import _scenario_terms, bridge, bridge_failures   # noqa: E402
from app.fusion.engine import inspect_packages                                # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
BASELINE = ROOT / 'app' / 'fusion' / 'evaluations' / 'collision-path.json'

CANDIDATES = sorted(
    [p for p in (ROOT / 'skillhub-skill').iterdir() if p.is_dir() and (p / 'SKILL.md').exists()]
    + [p for p in (ROOT / 'app' / 'examples').iterdir() if p.is_dir() and (p / 'SKILL.md').exists()]
)


def _package_profile(path: Path) -> dict:
    """一个包自身的能力层概况。**自比只为拿单包结构**，不进任何碰撞判据。"""
    packet = inspect_packages(path, path, goal='')
    items = packet['capability']['A'].get('items') or {}
    conditions = items.get('conditions') or []
    strong, weak = set(), set()
    for entry in conditions:
        s, w = _scenario_terms(str(entry.get('text', '')))
        strong |= s
        weak |= w
    return {
        'conditions': len(conditions),
        'constraints': len(items.get('constraints') or []),
        'strong_terms': sorted(strong),
        'weak_terms': sorted(weak),
        'condition_samples': [str(e.get('text', ''))[:70] for e in conditions[:2]],
    }


def diagnose() -> dict:
    """逐对量「断在哪一步」，并给每个包一个抽取概况。"""
    packages = {p.name: _package_profile(p) for p in CANDIDATES}
    rows = []
    for a, b in itertools.combinations(CANDIDATES, 2):
        packet = inspect_packages(a, b, goal='')
        cap_a, cap_b = packet['capability']['A'], packet['capability']['B']
        failures = bridge_failures(cap_a, cap_b)
        collision = packet.get('collision') or {}
        shared = bridge(cap_a, cap_b).get('shared_axes') or []
        candidates = collision.get('candidates') or []
        unanchored = collision.get('unanchored') or []
        if not shared:
            stage = 'S1_shared_empty'
        elif not failures.get('gap_count'):
            stage = 'S2_no_gap_degenerate_took_over'
        elif not candidates:
            stage = 'S3_gap_but_unanchored'
        else:
            stage = 'primary_path_with_anchors'
        rows.append({
            'a': a.name, 'b': b.name, 'stage': stage,
            'shared_axes': len(shared),
            'strong_terms_checked': failures.get('checked', 0),
            'strong_terms_covered': failures.get('covered', 0),
            'weak_terms_ignored': failures.get('weak_terms', 0),
            'gap_count': failures.get('gap_count', 0),
            'candidates': len(candidates), 'unanchored': len(unanchored),
        })

    by_stage: dict = {}
    for row in rows:
        by_stage.setdefault(row['stage'], []).append('%s × %s' % (row['a'], row['b']))
    return {
        'package_count': len(CANDIDATES),
        'pair_count': len(rows),
        'stage_counts': {k: len(v) for k, v in sorted(by_stage.items())},
        'packages_with_strong_terms': sorted(
            n for n, d in packages.items() if d['strong_terms']),
        'packages_without_strong_terms': sorted(
            n for n, d in packages.items() if not d['strong_terms']),
        'pairs': rows,
        'package_profiles': packages,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--write', action='store_true', help='把本次结果写成新的冻结基线')
    args = ap.parse_args()
    report = diagnose()

    print(f'真实包 {report["package_count"]} 个 / {report["pair_count"]} 对\n')
    print('断点分布：')
    for stage, count in report['stage_counts'].items():
        print(f'  {stage:34s} {count:3d} 对')
    print()
    print(f'抽得出强场景词的包（{len(report["packages_with_strong_terms"])} 个）：'
          f'{"、".join(report["packages_with_strong_terms"]) or "（无）"}')
    print(f'抽不出的包（{len(report["packages_without_strong_terms"])} 个）：'
          f'{"、".join(report["packages_without_strong_terms"]) or "（无）"}')
    print('\n抽不出的包，其 conditions 原文长这样（这就是判据窄在哪儿）：')
    for name in report['packages_without_strong_terms']:
        for sample in report['package_profiles'][name]['condition_samples']:
            print(f'  {name[:22]:22s} {sample}')

    if args.write:
        BASELINE.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
        print(f'\n已刷新冻结基线 → {BASELINE.name}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
