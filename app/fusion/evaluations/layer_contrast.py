#!/usr/bin/env python3
"""新旧两层在同一批**真实** Skill 包上的对照（2026-09-30）。

背景：`directions.py` 在文本里找共同词，因此跨域的一对常常产出为空；
`capability.py` 改在话语结构上做桥接。本脚本拿仓库里现成的真实包跑一遍全部两两组合，
回答一个具体问题：**新层找到的、旧层找不到的，究竟是些什么对？**

    python app/fusion/evaluations/layer_contrast.py
"""
from __future__ import annotations

import itertools
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from app.fusion.capability import POLICY, bridge, extract    # noqa: E402
from app.fusion.directions import directions              # noqa: E402
from app.fusion.engine import inspect_packages            # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
CANDIDATES = sorted(
    [p for p in (ROOT / 'skillhub-skill').iterdir() if p.is_dir() and (p / 'SKILL.md').exists()]
    + [p for p in (ROOT / 'app' / 'examples').iterdir() if p.is_dir() and (p / 'SKILL.md').exists()]
)


def main() -> int:
    if len(CANDIDATES) < 2:
        print('真实包不足两个，无法对照')
        return 1
    print(f'参与对照的真实包（{len(CANDIDATES)} 个，{len(CANDIDATES) * (len(CANDIDATES) - 1) // 2} 对）\n')
    rows = []
    for a, b in itertools.combinations(CANDIDATES, 2):
        packet = inspect_packages(a, b, goal='')
        packages = {label: packet['packages'][label] for label in ('A', 'B')}
        old = directions(packages, '', {'A': [], 'B': []})
        cap_a, cap_b = extract('A', packages['A']), extract('B', packages['B'])
        new = bridge(cap_a, cap_b)
        rows.append({
            'pair': f'{a.name} × {b.name}',
            'old_count': len(old['suggestions']),
            'old_status': old['status'],
            'old_titles': [s.get('title') or s.get('id') for s in old['suggestions']][:3],
            'new_status': new['status'],
            'shared': len(new['shared_axes']),
            'axes_a': cap_a['profile']['has'],
            'axes_b': cap_b['profile']['has'],
            'surfaces': new['surface_count'],
        })

    width = [40, 10, 24, 8, 8]
    header = ['包对', '旧层方向数', '旧层状态', '新层状态', '落点']
    print(''.join(h.ljust(w) for h, w in zip(header, width)))
    for row in rows:
        print(''.join(str(v).ljust(w) for v, w in zip(
            [row['pair'], row['old_count'], row['old_status'], row['new_status'], row['surfaces']], width)))

    only_new = [r for r in rows if r['old_count'] == 0 and r['surfaces'] > 0]
    only_old = [r for r in rows if r['old_count'] > 0 and r['surfaces'] == 0]
    both = [r for r in rows if r['old_count'] > 0 and r['surfaces'] > 0]
    neither = [r for r in rows if r['old_count'] == 0 and r['surfaces'] == 0]
    print(f'\n两层都找到        {len(both)} 对')
    print(f'只有新层找到      {len(only_new)} 对  ← 旧算法按构造看不到的跨域机会')
    print(f'只有旧层找到      {len(only_old)} 对')
    print(f'两层都没找到      {len(neither)} 对')
    if only_new:
        print('\n「只有新层找到」明细（旧层在此产出为空）：')
        for row in only_new:
            print(f"  {row['pair']}  共同结构轴 {row['shared']} 个 · 落点 {row['surfaces']} 处")
    if only_old:
        print('\n「只有旧层找到」明细（新层给不出落点，值得复核）：')
        for row in only_old:
            print(f"  {row['pair']}")
    _boundary(rows, only_old, neither)
    return 0


def _boundary(rows, only_old, neither):
    """新层在哪儿失效，以及失效的机制是什么。

    「新层更好」这个说法本身没有证据力——要给出**它在哪些条件下给不出东西**，
    数字才有意义。而且「给不出」有三种**性质完全不同**的机制，混在一起说就成了废话：

    1. 只有一边抽不出任何结构轴：不是算法坏了，是**那份材料没写出做法**（没步骤、
       没约束、没校验）。模型能做的只是凭空发明，不该由这一层给方向。
    2. 两边**有**共同轴，但数量低于 `POLICY['bridge']['min_shared_axes']`：这是**门槛**问题，
       不是原理问题。这类对子最值得复核——只差一个轴。
    3. 两边结构轴完全不相交：按构造给不出落点，**必须**退回模型探索或人工判断。

    写这个函数时我把 2 和 3 混成了一类，输出把「其实共享 1 个轴」错标成「完全不相交」——
    分类错了，结论就会反过来。分开写。
    """
    threshold = POLICY['bridge']['min_shared_axes']
    print()
    print('=' * 78)
    print('失效边界 · 新层在哪些对上给不出落点，以及为什么（门槛 min_shared_axes=%d）' % threshold)
    print('=' * 78)

    def one_side_empty(row):
        return bool(row['axes_a']) != bool(row['axes_b'])

    blind = [r for r in neither if one_side_empty(r)]
    below = [r for r in neither if not one_side_empty(r) and 0 < r['shared'] < threshold]
    disjoint = [r for r in neither if not one_side_empty(r) and not r['shared']]

    def show(label, group, extra=None):
        if not group:
            return
        print()
        print(label)
        for row in group:
            common = '/'.join(sorted(set(row['axes_a']) & set(row['axes_b']))) or '无'
            print('  %s' % row['pair'])
            if extra:
                print('      %s' % extra(row, common))
            print('      A: %s' % ('/'.join(row['axes_a']) or '无（这一侧没写出做法）'))
            print('      B: %s' % ('/'.join(row['axes_b']) or '无（这一侧没写出做法）'))

    show('【有一边抽不出任何结构轴】——不是算法失效，是那份材料没写出做法：', blind,
         lambda r, c: '共同 %d 个 · A %d 个 / B %d 个' % (r['shared'], len(r['axes_a']), len(r['axes_b'])))
    show('【有共同结构轴但不足门槛】——只差 1 个轴；这是门槛选择问题，不是原理问题：', below,
         lambda r, c: '共同 %d 个（%s）· 门槛 %d' % (r['shared'], c, threshold))
    show('【两边结构轴完全不相交】——按构造给不出落点，应退回模型探索或人工判断：', disjoint,
         lambda r, c: '共同 0 个')

    if only_old:
        print()
        print('【旧层找到、新层没有】——旧层靠共同词，新层靠结构，这类对子说明两者互补：')
        for row in only_old:
            print('  %s  共同结构轴 %d 个' % (row['pair'], row['shared']))
            print('      旧层给出：%s' % ('、'.join(t for t in row['old_titles'] if t) or '（未命名）'))
            print('      A 独有 %s · B 独有 %s' % (
                '/'.join(set(row['axes_a']) - set(row['axes_b'])) or '无',
                '/'.join(set(row['axes_b']) - set(row['axes_a'])) or '无'))
    covered = len(rows) - len(only_old) - len(neither)
    print()
    print('小结：新层有落点 %d/%d 对。给不出时是**如实说给不出**（no_structural_overlap）——'
          '不给方向比给错方向安全。这条旧层做不到：旧层给不出时状态是空的，不解释原因。'
          % (covered, len(rows)))


if __name__ == '__main__':
    raise SystemExit(main())
