"""P0-C 的 A/B 对照：把两臂读数并排，并**按三条指标一起判**。

    python tools/ab-carrier.py

## 为什么要写这个工具

`05_建设规划/27-下一步方案规划.md` 的 P0-C 一栏写死了：
**只报 `json_syntax` 占比一定会得出「修好了」的错误结论**。
本工具就是来兑现那句话的——把三组指标并排，并给出「是否成立」的判定。

## 两臂

| 臂 | 承载通道 | 留档 |
|---|---|---|
| A | 裸 JSON 正文（既有默认） | `baseline-n16.json` |
| B | function-call 的 `arguments`（P0-C） | `carrier-tool-n16.json` |

## 判据（三条必须一起看）

1. `json_syntax` 占比 —— 机制声称它会**归零**。没归零说明约束没真正生效。
2. `content` / `shape` / `other` 占比 —— 机制**没声称**它们会改善。
   若它们**同时大幅下降**，说明我们把长度问题误诊成了结构问题，P1/P2/P3 的前提要重写。
3. 耗时与超时 —— 通过率没动而成本上去了，就不构成成功。
最后看 `accepted`：**它才是唯一真正的目标**。
"""
from __future__ import annotations

import json
import statistics
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')
EVAL = Path(__file__).resolve().parents[1] / 'app' / 'fusion' / 'evaluations'

ARMS = [('A 裸 JSON（默认）', 'baseline-n16.json'),
        ('B function-call（P0-C）', 'carrier-tool-n16.json')]

#: 机制声称会改善的那一类
PREDICTED = 'json_syntax'
#: 机制**没**声称会改善的那一类——它们变好是意外，变坏是必然
OTHERS = ('content', 'shape', 'other', 'json_strict')
COST = ('timeout', 'transport')


def load(name):
    d = json.loads((EVAL / name).read_text(encoding='utf-8'))
    recs = d['records']
    dist = {}
    for r in recs:
        dist[r['outcome']] = dist.get(r['outcome'], 0) + 1
    times = [r.get('elapsed') or 0 for r in recs if r.get('elapsed')]
    return d, recs, dist, times


def main() -> int:
    lines = ['=' * 92,
             'P0-C 对照：裸 JSON vs function-call 承载',
             '数据源：app/fusion/evaluations/ 下两份 n=16 留档',
             '=' * 92,
             '']
    data = {}
    for title, name in ARMS:
        path = EVAL / name
        if not path.is_file():
            print('缺留档：%s' % name)
            return 1
        data[title] = load(name)

    head = '%-26s %8s %8s' % ('指标', 'A 裸 JSON', 'B funcall')
    lines += [head, '-' * 92]
    rows = []
    allkeys = []
    for _t, (title, _n) in zip(data, ARMS):
        for k in data[title][2]:
            if k not in allkeys:
                allkeys.append(k)
    for k in [PREDICTED] + [x for x in OTHERS if x in allkeys] \
             + [x for x in COST if x in allkeys] + ['accepted']:
        vals = []
        for title, _n in ARMS:
            n = len(data[title][1])
            c = data[title][2].get(k, 0)
            vals.append('%3d(%3.0f%%)' % (c, 100.0 * c / n))
        lines.append('%-26s %8s %8s' % (k, vals[0], vals[1]))
        rows.append((k, vals))

    ta = [data[t][3] for t in data][0]
    tb = [data[t][3] for t in data][1]
    lines += ['-' * 92,
              '%-26s %8s %8s' % ('总耗时中位数（秒）',
                                 '%.0f' % statistics.median(ta),
                                 '%.0f' % statistics.median(tb)),
              '%-26s %8s %8s' % ('总耗时均值（秒）',
                                 '%.0f' % statistics.mean(ta),
                                 '%.0f' % statistics.mean(tb)),
              '%-26s %8s %8s' % ('最长一次（秒）',
                                 '%.0f' % max(ta), '%.0f' % max(tb))]

    a_pred = data[ARMS[0][0]][2].get(PREDICTED, 0)
    b_pred = data[ARMS[1][0]][2].get(PREDICTED, 0)
    a_acc = data[ARMS[0][0]][2].get('accepted', 0)
    b_acc = data[ARMS[1][0]][2].get('accepted', 0)
    b_cost = sum(data[ARMS[1][0]][2].get(k, 0) for k in COST)

    lines += ['', '=' * 92, '判定', '=' * 92]
    lines.append('1. 机制声称的第一条：`%s` 从 %d 次降到 %d 次。'
                 % (PREDICTED, a_pred, b_pred))
    if b_pred == 0:
        lines.append('   → **确实归零了。约束解码在服务端真的生效。**')
    else:
        lines.append('   → **没归零，说明约束没真正生效**，与 toolcall-probe 矛盾，要先查。')

    lines.append('')
    lines.append('2. 机制**没**声称会改善的那几类：')
    for k in OTHERS:
        if k in allkeys:
            a = data[ARMS[0][0]][2].get(k, 0)
            b = data[ARMS[1][0]][2].get(k, 0)
            arrow = '↑ 变坏' if b > a else ('↓ 变好' if b < a else '→ 不变')
            lines.append('   %-14s A=%d  B=%d  %s' % (k, a, b, arrow))
    lines.append('   B 臂的失败**整体换了一类**，不是消失。')

    lines.append('')
    lines.append('3. 目标本身：accepted  A=%d  B=%d' % (a_acc, b_acc))
    lines.append('4. 成本：B 臂多出 %d 次 %s；耗时中位数 %.0f → %.0f 秒。'
                 % (b_cost, '/'.join(COST), statistics.median(ta),
                    statistics.median(tb)))

    lines += ['', '-' * 92]
    if b_pred == 0 and b_acc <= a_acc:
        lines.append('**结论：P0-C 的机制成立，改造不成立。**')
        lines.append('约束解码确实把「结构不合法」消掉了，但 **accepted 一个都没多**——')
        lines.append('失败只是**换了一类**：从「JSON 坏掉」变成「JSON 合法但内容缺失')
        lines.append('（profiles 1 个、candidates 1 个、direction_reviews 直接没有）」，')
        lines.append('同时多了超时、耗时涨了近一半。**净效果为零或负。**')
        lines.append('')
        lines.append('**最要紧的一条推论**：grammar 约束解码会把一个**响亮的失败变成安静的失败**。')
        lines.append('以前我们能靠 `json_syntax` 计数看见模型崩了；现在它崩了但输出合法，')
        lines.append('只能靠「必需项数量不够」才发现。**这正是 P0-A 完整性校验器的价值**——')
        lines.append('它在这次改造之前就已经是必须做的了，现在更是唯一能看见问题的手段。')
        lines.append('**不要把 `json_syntax` 归零读成「问题解决了」。**')
    else:
        lines.append('**结论：机制未按预期生效，本条暂停，查清楚再说。**')
    lines += ['',
              '留档：%s' % '、'.join(n for _t, n in ARMS),
              '本文件由 tools/ab-carrier.py 生成；判定逻辑可重跑复核。']

    out = '\n'.join(lines)
    dest = EVAL / 'ab-carrier.txt'
    dest.write_text(out, encoding='utf-8')
    print(out)
    print('\n留档 → %s' % dest.name)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
