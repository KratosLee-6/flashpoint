#!/usr/bin/env python3
"""域4（产物侧）留档的离线汇总：**零模型调用**。

    python tools/e3-product-analyze.py [留档文件]

**为什么主报告用连续指标而不是「过没过阈值」**：
二值指标 `novel_and_grounded` 依赖一个阈值，而阈值是**人定的**——
若为了「让实验出信号」去调它，那就和放宽校验让测试通过是同一类错误。
所以这里的默认输出是 `new_ratio` / `parent_ratio` / `specificity` 的**分布**，
二值只作为参考列一并给出。
"""
from __future__ import annotations

import io
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))          # 为了 import app.fusion.*
ARMS = ('model_only', 'a_only', 'b_only', 'concatenation', 'fusion')
SRC = ROOT / 'app' / 'fusion' / 'evaluations' / 'e3-five-arm-product.json'


def med(xs):
    """中位数。**偶数个元素取两个中间值的平均**。

    早期版本取 `index len//2`，那是偏大的那个（6 个里排好序后拿第 4 个），
    于是所有中位数系统性偏乐观——而输出看起来完全正常，没有任何异常。
    """
    xs = sorted(xs)
    if not xs:
        return 0.0
    n = len(xs)
    return xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2


def main() -> int:
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else SRC
    d = json.load(io.open(src, encoding='utf-8'))
    by = {}
    for r in d.get('records', []):
        res = r.get('result')
        if res and res.get('direction_count'):
            by.setdefault(r['arm'], []).append(res)

    # **按留档里实际存在的臂排序**，不要写死臂名——域4 追加过 `fusion_open`，
    # 写死的列表会让新臂直接显示成「无有效样本」，像是没跑过一样。
    order = [a for a in ARMS if a in by]
    order += sorted(a for a in by if a not in ARMS)
    ARMS_USED = order
    print(f'留档 {src.name}｜模型 {d.get("model")}｜材料对 {d.get("pair")}')
    print()
    head = (f'{"臂":16s}{"n":>3s}{"方向":>6s}{"新颖率":>9s}{"落地率":>9s}'
            f'{"具体性":>9s}{"产物清单":>10s}{"既新又落地":>12s}')
    print(head)
    print('-' * len(head))
    summary = {}
    for arm in ARMS_USED:
        rs = by.get(arm, [])
        if not rs:
            print(f'{arm:16s}（无有效样本）')
            continue
        row = {
            'runs': len(rs),
            'directions': med([r['direction_count'] for r in rs]),
            'new_ratio': med([r['mean_new_ratio'] for r in rs]),
            'parent_ratio': med([r['mean_parent_ratio'] for r in rs]),
            'specificity': med([r['mean_specificity'] for r in rs]),
            'artifacts_ok_rate': med([r['artifacts_ok_rate'] for r in rs]),
            'grounded_rate': med([r['grounded_rate'] for r in rs]),
        }
        summary[arm] = row
        print(f'{arm:16s}{row["runs"]:>3d}{row["directions"]:>6.0f}'
              f'{row["new_ratio"]:>9.0%}{row["parent_ratio"]:>9.0%}'
              f'{row["specificity"]:>+9.2f}{row["artifacts_ok_rate"]:>10.0%}'
              f'{row["grounded_rate"]:>12.0%}')

    print()
    print('逐次明细（连续指标）：')
    for arm in ARMS_USED:
        rs = by.get(arm, [])
        if not rs:
            continue
        for i, r in enumerate(rs, 1):
            print(f'  {arm:15s} #{i}  新颖 {r["mean_new_ratio"]:.0%}  '
                  f'落地 {r["mean_parent_ratio"]:.0%}  '
                  f'具体性 {r["mean_specificity"]:+.2f}  '
                  f'产物清单 {r["artifacts_ok_rate"]:.0%}  '
                  f'既新又落地 {r["grounded_rate"]:.0%}')

    print()
    print('**产物有没有在复述材料**（fusion 臂给的材料是那份已定好的融合方案）：')
    from app.fusion.evaluations.e3_novelty import echo_ratio
    import re
    material = io.open(ROOT / 'app' / 'fusion' / 'evaluations' /
                       'e3-fusion-method.md', encoding='utf-8').read()
    mat_titles = [re.sub(r'^方向\s*[A-Z]\s*[·:：]\s*', '', s.splitlines()[0].strip())
                  for s in material.split('## ')
                  if s.strip() and not s.strip().startswith(('A 的取舍', 'B 的取舍'))]
    for arm in ARMS_USED:
        rs = by.get(arm, [])
        if not rs:
            continue
        # 逐条留档需要原始 declared，这里重新从留档取
        echo = tot = 0
        for rec in d.get('records', []):
            if rec['arm'] != arm:
                continue
            for cand in ((rec.get('declared') or {}).get('directions') or []):
                tot += 1
                title = str(cand.get('title', ''))
                if any(echo_ratio(title, m)['echo'] for m in mat_titles):
                    echo += 1
        print(f'  {arm:15s} 方向 {tot:2d} 个，与材料回声 {echo:2d} 个'
              f'（{echo / max(1, tot):.0%}）')

    d.setdefault('analysis', {})['by_arm_median'] = summary
    print('\n（未写回留档；如需归档请显式加 --write）')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
