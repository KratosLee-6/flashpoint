"""count_brief 的 A/B 对照：n=16 vs n=16，**三轴一起判**。

    python tools/ab-count-brief.py

## 判据（写死，不许事后改）

- **轴 1 主目标**：`accepted` 从 0 变非 0 才叫改进。
  **只看 `json_syntax` 下降就是零改进**——那只是失败换了个位置。
- **轴 2 深度**：摸到契约层（json_strict + shape + content）的比例。
- **轴 3 成本**：耗时中位数。涨了要一起报，不许只报好的。

## 为什么要有这个工具

`e2e-sample.py` 只负责把两臂读数落盘，**不做判定**。
本工具负责判定，且把「只看一轴就会误判」这件事写进代码注释——
本项目已经栽过三次：P0-C（语法归零而 accepted 不动）、
守卫轴（退化降 24.5pp 而 usable 掉 18）、
按段重试（accepted 不动而成本翻倍）。
"""
from __future__ import annotations

import json
import statistics
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')
EVAL = Path(__file__).resolve().parents[1] / 'app' / 'fusion' / 'evaluations'

ARMS = [('A 基线（count_brief=off）', 'baseline-n16.json'),
        ('B 对照（count_brief=on）', 'countbrief-n16.json')]
REACHED = ('json_strict', 'shape', 'content')      # 摸到契约层


def main() -> int:
    arms = {}
    for title, name in ARMS:
        p = EVAL / name
        if not p.is_file():
            print('缺留档：%s —— 本次不出结论。' % name)
            return 1
        d = json.loads(p.read_text(encoding='utf-8'))
        recs = d['records']
        dist = {}
        for r in recs:
            dist[r['outcome']] = dist.get(r['outcome'], 0) + 1
        times = [r.get('elapsed') or 0 for r in recs]
        arms[title] = {'n': len(recs), 'dist': dist, 'times': times,
                       'recs': recs}

    keys = []
    for a in arms.values():
        for k in a['dist']:
            if k not in keys:
                keys.append(k)
    for k in ('accepted',):
        if k not in keys:
            keys.append(k)

    lines = ['=' * 92,
             'count_brief A/B 对照（n=16 vs n=16，唯一变量 = 多一段人话数量边界）',
             '=' * 92, '',
             '%-18s %10s %10s' % ('指标', 'A 基线', 'B 对照'),
             '-' * 92]
    for k in keys:
        row = '%-18s' % k
        for a in arms.values():
            c = a['dist'].get(k, 0)
            row += ' %5d(%3.0f%%)' % (c, 100.0 * c / a['n'])
        lines.append(row)

    lines.append('-' * 92)
    reached = {}
    for title, a in arms.items():
        r = sum(a['dist'].get(k, 0) for k in REACHED)
        reached[title] = (r, 100.0 * r / a['n'])
    lines.append('%-18s %10s %10s'
                 % ('摸到契约层',
                    '%d(%.0f%%)' % reached[list(arms)[0]],
                    '%d(%.0f%%)' % reached[list(arms)[1]]))
    lines.append('%-18s %10.0f %10.0f'
                 % ('耗时中位数(秒)',
                    statistics.median(arms[list(arms)[0]]['times']),
                    statistics.median(arms[list(arms)[1]]['times'])))
    lines.append('-' * 92)

    a_acc = arms[list(arms)[0]]['dist'].get('accepted', 0)
    b_acc = arms[list(arms)[1]]['dist'].get('accepted', 0)
    a_sy = arms[list(arms)[0]]['dist'].get('json_syntax', 0)
    b_sy = arms[list(arms)[1]]['dist'].get('json_syntax', 0)

    lines += ['', '=' * 92, '三轴判定', '=' * 92]
    lines.append('轴1 主目标 accepted：%d → %d  %s'
                 % (a_acc, b_acc, '**成立**' if b_acc > a_acc else '**不成立**'))
    lines.append('轴2 摸到契约层：%.0f%% → %.0f%%  （诊断，不构成改进）'
                 % (reached[list(arms)[0]][1], reached[list(arms)[1]][1]))
    lines.append('轴3 耗时中位数：%.0fs → %.0fs'
                 % (statistics.median(arms[list(arms)[0]]['times']),
                    statistics.median(arms[list(arms)[1]]['times'])))
    lines.append('')
    lines.append('参考：json_syntax %d → %d。**它下降本身不是改进**——'
                 % (a_sy, b_sy))
    lines.append('本项目已栽过三次同形的坑（P0-C / 守卫轴 / 按段重试），')
    lines.append('每次都是「一个漂亮的指标盖住了另一个变差的指标」。')

    if b_acc > a_acc:
        lines += ['', '**结论：改进成立。** accepted 真的上去了。']
    else:
        lines += ['', '**结论：改进不成立——accepted 仍是 0。**',
                  '失败只是**从 JSON 解析之前移到了契约校验之内**：',
                  '  json_syntax %d→%d，摸到契约层 %.0f%%→%.0f%%。' % (
                      a_sy, b_sy, reached[list(arms)[0]][1],
                      reached[list(arms)[1]][1]),
                  '这是**定位精度提高了，不是通过率提高了**。',
                  'count_brief 保持关闭（默认已是关闭）——它作为诊断手段有价值，',
                  '作为改造不成立。']

    # 新失败形状
    lines += ['', '=' * 92, 'B 臂新出现的失败形状（逐条）', '=' * 92]
    seen = {}
    for r in arms[list(arms)[1]]['recs']:
        if r['outcome'] == 'accepted':
            continue
        key = (r['outcome'], (r.get('detail') or '')[:58])
        seen[key] = seen.get(key, 0) + 1
    for (outcome, detail), n in sorted(seen.items(), key=lambda x: -x[1]):
        lines.append('  %2d × %-12s %s' % (n, outcome, detail))

    out = '\n'.join(lines)
    dest = EVAL / 'ab-count-brief.txt'
    dest.write_text(out, encoding='utf-8')
    print(out)
    print('\n留档 → %s' % dest.name)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
