#!/usr/bin/env python3
"""碰撞候选的**本地接地评估**：不调模型，直接回答「这个算法算出来的东西站不站得住」。

    python app/fusion/evaluations/collision_gold.py            # 打印报告
    python app/fusion/evaluations/collision_gold.py --write    # 刷新冻结基线

## 它替代的是什么

2026-10-01~02 为了回答「融合到底有没有用」，跑了四轮 E3 对照实验、共约 50 次真实调用，
**四轮全部因为小样本噪声被撤回**。而其中有一个问题**根本不需要调用模型**：

> `collide.py` 算出来的碰撞候选，作为落点站不站得住？

那是个**纯本地、确定性、零额度**的问题——它只需要把候选拿出来，
逐条问「这条候选在文本上可不可辨认、有没有实际内容」。本脚本就干这件事。

## 它量的是什么（四个指标）

| 指标 | 问的是什么 | 为什么重要 |
|---|---|---|
| `frontmatter_side_rate` | 候选两侧里有多少是包元数据 | 元数据当规则 = 拿自我介绍当共同点 |
| `signature_collisions` | 有多少候选的 `(gap, anchors)` 完全相同 | 相同 = **对模型而言是同一个候选** |
| `degenerate_share` | 走退化路径（规则×动作）的占比 | 退化路径比失效面弱，占比高说明主路径没 firing |
| `anchored_share` | 有抓手的候选占比 | 没抓手的已移到 `unanchored`，不该混进来 |

## 它不是什么

**它不做人工判定，也不声称测到了「语义正确性」。** 没有真值标注，
所以**测不出精确率/召回率**——那需要人逐条判断「这算不算真碰撞」，
而本项目目前只有**单一标注者**（就是写这段的人），没有第二标注者做一致性校验。

它测的是**结构性缺陷**：那些不需要主观判断、一眼能看出不对的东西。
2026-10-03 第一次跑就抓到两个真缺陷（frontmatter 混入、候选不自辨认），
两个都是靠**看原始输出**发现的，看汇总数字发现不了。

## 冻结基线

`collision-gold.json` 存着上一次刷新时的数字。`--write` 才更新它。
`test_collision_gold.py` 用它当回归基线：**算法改动让这些指标变差就红**。
数字本身不是判据，**「不许悄悄变差」才是**。
"""
from __future__ import annotations

import argparse
import itertools
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from app.fusion.engine import inspect_packages            # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
BASELINE = ROOT / 'app' / 'fusion' / 'evaluations' / 'collision-gold.json'

CANDIDATES = sorted(
    [p for p in (ROOT / 'skillhub-skill').iterdir() if p.is_dir() and (p / 'SKILL.md').exists()]
    + [p for p in (ROOT / 'app' / 'examples').iterdir() if p.is_dir() and (p / 'SKILL.md').exists()]
)

#: YAML frontmatter 的保留字段。出现在候选侧就说明**抽的是包元数据，不是方法**。
FRONTMATTER = re.compile(
    r'^(description|summary|title|name|version|author|license|allowed-?tools|metadata|'
    r'version|homepage|keywords|categories)\s*[:：]', re.I)


def _is_degenerate(candidate: dict) -> bool:
    return '退化路径' in (candidate.get('why') or '')


def measure() -> dict:
    """跑遍全部两两组合，算出四个结构性指标。**纯本地、零模型调用。**"""
    pairs = []
    total = degenerate = anchored = 0
    side_total = side_frontmatter = 0
    candidate_with_frontmatter = 0
    signatures: dict = {}

    for a, b in itertools.combinations(CANDIDATES, 2):
        packet = inspect_packages(a, b, goal='')
        collision = packet.get('collision') or {}
        cands = collision.get('candidates') or []
        unanchored = collision.get('unanchored') or []
        produced = cands + unanchored
        total += len(produced)
        degenerate += sum(1 for c in produced if _is_degenerate(c))
        anchored += len(cands)

        pair_has_frontmatter = False
        for c in produced:
            for side in ('a', 'b'):
                text = str(((c.get('pair') or {}).get(side) or {}).get('text') or '')
                side_total += 1
                if FRONTMATTER.match(text.strip()):
                    side_frontmatter += 1
                    pair_has_frontmatter = True
            # **候选对模型而言的身份**就是 (gap, anchors)——
            # 结构字段 `pair` 模型不会去比对，所以它不参与签名。
            key = (a.name, b.name, c.get('gap'), tuple(c.get('anchors') or []))
            signatures[key] = signatures.get(key, 0) + 1
        if pair_has_frontmatter:
            candidate_with_frontmatter += 1

        pairs.append({
            'a': a.name, 'b': b.name,
            'candidates': len(cands), 'unanchored': len(unanchored),
            'degenerate': sum(1 for c in produced if _is_degenerate(c)),
        })

    duplicate = sum(n - 1 for n in signatures.values() if n > 1)
    return {
        'package_count': len(CANDIDATES),
        'pair_count': len(pairs),
        'candidate_total': total,
        # **绝对量比比例更能说明问题。** 2026-10-04 词表放宽后
        # `anchored_share` 从 0.914 降到 0.875（因为诚实地多产出了
        # 一些「算出来但没抓手」的候选），**而可锚定候选从 128 涨到 147、
        # 零候选的对从 13 减半到 6**。只看比例会把这次改进判成退步。
        'usable_candidates': sum(p['candidates'] for p in pairs),
        'pairs_without_usable': sum(1 for p in pairs if not p['candidates']),
        'anchored_share': round(anchored / total, 4) if total else None,
        'degenerate_share': round(degenerate / total, 4) if total else None,
        # **这才是核心指标**：签名重复 = 两个候选对模型来说是同一个。
        'signature_collisions': duplicate,
        'frontmatter_side_rate': round(side_frontmatter / side_total, 4) if side_total else None,
        'frontmatter_candidate_count': candidate_with_frontmatter,
        'pairs': pairs,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--write', action='store_true', help='把本次结果写成新的冻结基线')
    args = ap.parse_args()

    report = measure()
    print(f'真实包 {report["package_count"]} 个 / {report["pair_count"]} 对，'
          f'候选共 {report["candidate_total"]} 个\n')
    for key in ('anchored_share', 'degenerate_share', 'frontmatter_side_rate'):
        value = report[key]
        print(f'  {key:26s} {value:.1%}' if value is not None else f'  {key:26s} n/a')
    print(f'  {"signature_collisions":26s} {report["signature_collisions"]}'
          '   ← 0 才对：重复签名 = 对模型而言是同一个候选')
    print(f'  {"frontmatter_candidates":26s} {report["frontmatter_candidate_count"]}'
          '   ← 0 才对：包元数据不该当规则/动作')

    if args.write:
        BASELINE.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
        print(f'\n已刷新冻结基线 → {BASELINE.name}')
    elif BASELINE.exists():
        old = json.loads(BASELINE.read_text(encoding='utf-8'))
        print('\n与冻结基线相比：')
        for key in ('signature_collisions', 'frontmatter_side_rate',
                    'degenerate_share', 'anchored_share'):
            print(f'  {key:26s} {old.get(key)} → {report.get(key)}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
