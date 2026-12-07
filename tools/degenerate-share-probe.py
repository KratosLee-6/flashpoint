"""重测 `degenerate_share`：守卫轴加上之后，90% 退化到底降不降。

    python tools/degenerate-share-probe.py

## 为什么必须重测

`collision-gold.json` 里的 `degenerate_share = 0.9048` 是在
**9 个包里只有 2 个抽得出强场景词**的状态下测出来的（`collision-path.json`）。

`collision_gold.py` 自己的注释写着：

> `degenerate_share` = 走退化路径（规则×动作）的占比
> 退化路径比失效面弱，**占比高说明主路径没 firing**

而退化路径之所以接管，正是因为抽不出缺口。
所以「90% 退化」这个数**很可能量的是词表窄，不是火花本身空洞**。
不重测就没法区分这两件事。

## 做法

`collision_gold.measure()` 是纯本地、零模型调用的。
只需 monkeypatch `ENVIRONMENT_LEXICON` 跑两遍，对比读数——
**生产代码磁盘不改**。
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'app' / 'fusion' / 'evaluations'))

from app.fusion import capability                      # noqa: E402
from app.fusion.evaluations import collision_gold     # noqa: E402

#: `guard_axis_probe.py` 在 `tools/` 下，而本脚本的 sys.path 只加了
#: 仓库根与 evaluations/ —— 直接 import 会 ModuleNotFoundError。按路径加载。
import importlib.util                              # noqa: E402
_spec = importlib.util.spec_from_file_location(
    'guard_axis_probe', ROOT / 'tools' / 'guard-axis-probe.py')
_gap = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_gap)
GUARD_LEXICON = _gap.GUARD_LEXICON

METRICS = ('degenerate_share', 'anchored_share', 'signature_collisions',
           'frontmatter_side_rate')
PAIRS = ('candidate_total', 'usable_candidates', 'pairs_without_usable')


def main() -> int:
    base = collision_gold.measure()
    old = capability.ENVIRONMENT_LEXICON
    capability.ENVIRONMENT_LEXICON = old + GUARD_LEXICON
    try:
        probe = collision_gold.measure()
    finally:
        capability.ENVIRONMENT_LEXICON = old       # **还原，不留痕**

    lines = ['=' * 84,
             'degenerate_share 重测（monkeypatch 词表，生产代码磁盘未改）',
             '=' * 84, '',
             '%-28s %12s %12s' % ('指标', '现状', '加守卫轴'),
             '-' * 84]
    for k in METRICS:
        lines.append('%-28s %12s %12s' % (k, base.get(k), probe.get(k)))
    for k in PAIRS:
        lines.append('%-28s %12s %12s' % (k, base.get(k), probe.get(k)))
    b, p = base.get('degenerate_share'), probe.get('degenerate_share')
    if b is None or p is None:
        print('**读不出来——缺数据，不下结论。**')
        return 1
    delta = b - p

    lines.append('-' * 84)
    lines.append('退化占比变化：%.1f%% → %.1f%%（降 %.1f 个百分点）'
                 % (100 * b, 100 * p, 100 * delta))
    lines.append('可核验候选（usable_candidates）变化：%d → %d（%+d）'
                 % (base.get('usable_candidates') or 0,
                    probe.get('usable_candidates') or 0,
                    (probe.get('usable_candidates') or 0)
                    - (base.get('usable_candidates') or 0)))
    lines.append('抓手率（anchored_share）变化：%s → %s'
                 % (base.get('anchored_share'), probe.get('anchored_share')))

    d_deg = delta
    d_usable = ((probe.get('usable_candidates') or 0)
                - (base.get('usable_candidates') or 0))
    d_anch = ((probe.get('anchored_share') or 0)
              - (base.get('anchored_share') or 0))

    # **两轴必须同时成立。** 第一版只看 degenerate_share 就宣布成功，
    # 于是把「覆盖率上升 + 可核验候选掉 18 个」说成了胜利。
    # 这与 P0-C 的坑同形：**一个漂亮的指标掩盖了另一个变差的指标。**
    deg_ok = d_deg is not None and d_deg > 0.01
    usable_ok = d_usable >= 0 and d_anch >= 0

    lines.append('=' * 84)
    lines.append('两轴判据')
    lines.append('  ① 退化占比下降      ：%s（降 %.1f pp）'
                 % ('成立' if deg_ok else '不成立', 100 * (d_deg or 0)))
    lines.append('  ② 可核验候选不减少  ：%s（%+d，抓手率 %+.3f）'
                 % ('成立' if usable_ok else '**不成立**', d_usable, d_anch))
    lines.append('')

    if deg_ok and usable_ok:
        lines += ['**两轴都成立：守卫轴既提高覆盖率，又没牺牲可核验性。**',
                  '可以进入下一轮收窄（给 `outline-writer` 那类「有 gap 无候选」设上界）。']
    elif deg_ok and not usable_ok:
        lines += [
            '**结论：只成立一半——这是「把失败搬了个地方」，不是改进。**',
            '',
            '  · 退化占比确实降了 %.1f 个百分点（主路径开始 firing）；' % (100 * d_deg),
            '  · **但可核验候选掉了 %d 个，抓手率掉了 %.1f 个百分点。**' % (-d_usable, -100 * d_anch),
            '',
            ' 也就是说：守卫轴**造出了更多缺口，也造出了更多「拿不出抓手」的候选**。',
            '这与 `guard-axis-probe` 里那两类红旗一致——',
            '① `anti-cheat-scoring × consent-default-deny` 的 gap_count=4；',
            '② `outline-writer` 的 4 对全部变成「有 gap 无候选」（S3）。',
            '',
            '**所以守卫轴现在不能进 `gap_count` 的计算。**',
            '缺口数量上升本身不是收益——**每个缺口都要有人或模型去处理**，',
            '产出拿不出抓手的候选只是把负担往后推。',
            '',
            '**必须先收窄**：给「有 gap 无候选」设上界（`gap_count > 3` 的一对、',
            '以及四个 outline-writer 对），收窄后重测两轴。']
    else:
        lines += ['**两轴都不成立：这条线到此为止。**',
                  '守卫轴既没降低退化，也没保住可核验候选——不改产品代码。']

    out = '\n'.join(lines)
    dest = ROOT / 'app' / 'fusion' / 'evaluations' / 'degenerate-share-probe.txt'
    dest.write_text(out, encoding='utf-8')
    print(out)
    print('\n留档 → %s' % dest.name)
    print('生产代码磁盘未改；词表只在进程内替换并已还原。')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
