#!/usr/bin/env python3
"""用**第二版口径**重评域4 的全部留档——**零模型调用**。

    python tools/e3-rescore-product.py

## 为什么需要它

第一版评分口径**奖励命名语言**：`pairing` 臂第三次新颖率 62%、第二次 11%，
同一批产出只因方向标题用英文还是中文就差 5 倍。改口径后如果重跑实验，
既花钱又引入新的运行间噪声。

但**原始产出全都留在留档里**（每条记录都有 `declared`），
所以换尺子重算是**零成本**的——这与 `e3-rescore.py` 换语料是同一个道理。

## 三点纪律

  · **旧口径原样并排输出**。换个尺子量出来的结果不能当成「改进」，
    只能让新旧并排，看结论是否**翻转**。
  · 只读留档，**不发任何请求**。
  · 报告 `grounding_v2` 时区分 `None`（无声明 = 无证据）与 `0.0`（声明了但核不到）。
    这两件事意义完全不同，混为一谈就会得出「模型不借用母包」的错误结论。
"""
from __future__ import annotations

import io
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.fusion.evaluations.e3_novelty import score_direction_v2  # noqa: E402

EVALS = ROOT / 'app' / 'fusion' / 'evaluations'
ARCHIVES = ('e3-five-arm-product.json', 'e3-five-arm-product-open.json',
            'e3-five-arm-product-bridge2.json', 'e3-five-arm-product-pairing.json',
            'e3-five-arm-product-failures.json', 'e3-five-arm-product-bonly.json')
ARM_ORDER = ('model_only', 'a_only', 'b_only', 'concatenation',
             'fusion', 'fusion_open', 'both_bridge', 'pairing', 'failures')


def med(xs):
    """中位数。**偶数个元素取两个中间值的平均**——
    早期版本取 `index len//2`，那是偏大的那个（6 个里排好序后拿第 4 个），
    于是所有中位数系统性偏乐观，而输出看起来完全正常。
    """
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return None
    n = len(xs)
    if n % 2:
        return xs[n // 2]
    return (xs[n // 2 - 1] + xs[n // 2]) / 2


def fmt(v):
    return '   —  ' if v is None else f'{v:>5.0%}'


def main() -> int:
    a = (ROOT / 'skillhub-skill' / 'ast-static-scan-arch' / 'SKILL.md').read_text(encoding='utf-8')
    b = (ROOT / 'skillhub-skill' / 'device-key-attestation' / 'SKILL.md').read_text(encoding='utf-8')

    # **必须能指定读哪些留档。** 同一个臂可能同时存在于多个留档里
    # （旧的五臂那次 + 后来单独放大的那次）。无脑合并会让它变成 11 次，
    # 而对手只有 8 次——**臂间比较的样本量必须对等**。
    # 2026-10-01 就是差点拿 11 vs 8 的不等样本下结论。
    only = None
    for arg in sys.argv[1:]:
        if arg.startswith('--only='):
            only = tuple(x for x in arg.split('=', 1)[1].split(',') if x)
    wanted = only or ARCHIVES

    rows = {}
    per_run = {}
    source = {}
    for name in wanted:
        path = EVALS / name
        if not path.exists():
            print(f'（跳过：留档 {name} 不存在）')
            continue
        doc = json.loads(path.read_text(encoding='utf-8'))
        for rec in doc.get('records', []):
            declared = rec.get('declared') or {}
            scored = [score_direction_v2(c, a, b)
                      for c in (declared.get('directions') or [])]
            if not scored:
                continue
            rows.setdefault(rec['arm'], []).extend(scored)
            source.setdefault(rec['arm'], set()).add(name)
            # 按**运行**记一次均值。**只用可测方向**（分母达标）——
            # 不可测的不能当 0 混进均值，那等于把「测不出来」说成「测出来是零」。
            measurable_runs = [s['novelty_v2'] for s in scored
                               if s['measurable'] and s['novelty_v2'] is not None]
            per_run.setdefault(rec['arm'], []).append(
                sum(measurable_runs) / len(measurable_runs) if measurable_runs else None)

    print('第二版口径重评（零调用）。变化：新颖只看机制文本不看标题；'
          '落地以「借用声明可核验」为主。\n')
    head = (f'{"臂":16s}{"方向":>5s}{"可测":>6s}{"可测率":>8s}{"新颖v1":>9s}'
            f'{"新颖v2":>9s}{"落地v2":>9s}{"既新又落地":>11s}')
    print(head)
    print('-' * len(head))
    order = [x for x in ARM_ORDER if x in rows] + sorted(x for x in rows if x not in ARM_ORDER)
    summary = {}
    for arm in order:
        rs = rows[arm]
        measurable = [r for r in rs if r['measurable'] and r['novelty_v2'] is not None]
        # **可测比例必须打出来**：分母不足的方向若被静默丢弃，剩下的比例就不可比——
        # 某臂的「既新又落地 0%」可能只是因为它更多方向分母不足，而不是质量差。
        summary[arm] = {
            'directions': len(rs), 'measurable': len(measurable),
            'measurable_rate': round(len(measurable) / len(rs), 3),
            'novelty_v2': med([r['novelty_v2'] for r in rs]),
            'grounding_v2': med([r['grounding_v2'] for r in rs]),
            'novel_and_grounded': med([1.0 if r['novel_and_grounded_v2'] else 0.0
                                       for r in rs]),
        }
        print(f'{arm:16s}{len(rs):>5d}{len(measurable):>6d}'
              f'{len(measurable) / len(rs):>8.0%}'
              f'{fmt(med([r["novelty_v1"] for r in rs])):>9s}'
              f'{fmt(med([r["novelty_v2"] for r in rs])):>9s}'
              f'{fmt(med([r["grounding_v2"] for r in rs])):>9s}'
              f'{fmt(med([1.0 if r["novel_and_grounded_v2"] else 0.0 for r in rs])):>11s}')

    print('\n新旧口径下「既新又落地」排序：')
    def grounded_rate(arm, key):
        rs = rows.get(arm, [])
        v = med([1.0 if r[key] else 0.0 for r in rs])
        return v if v is not None else 0.0
    v1 = sorted(order, key=lambda x: -grounded_rate(x, 'novel_and_grounded_v2'))
    print('  v2 口径:', ' > '.join(f'{a}({grounded_rate(a,"novel_and_grounded_v2"):.0%})' for a in v1))

    # **运行间极差必须一起报。** 前面那句「失效面让新颖率翻倍」就栽在这里：
    # 头一批 failures 的三次是 25% / 4% / 22%，中位数看着不错但极差 21 个点，
    # 根本不足以说「翻倍」。只报中位数而不报极差，等于把噪声当信号。
    print()
    print('运行间极差（每次调用一个值；极差大 = 中位数不可当结论用）：')
    for arm in order:
        vals = sorted(per_run.get(arm, []))
        if len(vals) < 2:
            continue
        print(f'  {arm:16s} n={len(vals):2d}  极差 {(vals[-1] - vals[0]) * 100:4.0f}%  '
              + ' '.join(f'{v * 100:.0f}%' for v in vals))
    print()
    print('**新颖 v1 与 v2 完全相同**——因为第一版就已经只看 new_mechanism 不看标题。')
    print('真正的语言效应在**机制文本本身**：模型用中文写机制就不会写出新造标识符，')
    print('于是 `markers` 少、新颖率低。所以新颖率这一列仍然依赖语言，**不可直接采信**。')
    print('可靠的是「落地 v2」——它在母包原文里逐条可核，编造核不到。')

    # **两个口径必须并排报，且不一致时要自己喊出来。**
    # 2026-10-01 实测：运行中位数口径给 29% vs 29%（打平），
    # 可信分母方向中位数口径给 22% vs 33%（双包更好）——
    # 两个口径给出不同答案，说明这个差异**不可信**，而不是「某一边对」。
    print()
    print('两个口径并排（不一致 = 不可信，不是「某一边对」）：')
    print(f'{"臂":16s}{"运行中位":>10s}{"可信分母方向中位":>18s}{"可信方向n":>12s}')
    for arm in order:
        runs = per_run.get(arm, [])
        big = [r['novelty_v2'] for r in rows.get(arm, [])
               if r['markers_in_mechanism'] >= 8]
        run_med = med(runs)
        big_med = med(big)
        flag = ''
        if run_med is not None and big_med is not None:
            gap_run = max(runs) - min(runs) if runs else 0
            if abs(run_med - big_med) > 0.05:
                flag = f'  ← 两口径差 {abs(run_med - big_med) * 100:.0f}%，且同臂极差 {gap_run * 100:.0f}%'
        print(f'{arm:16s}{fmt(run_med):>10s}{fmt(big_med):>18s}{len(big):>12d}{flag}')
    print()
    print('口径 A（运行中位）：反映「典型一次调用」，无选择偏差，但含小分母噪声。')
    print('口径 B（可信分母）：噪声小，但过滤本身有选择偏差（写得详细的留下、简短的丢掉）。')
    print('**两口径不一致时，任何「谁更好」的结论都不该写。**')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
