"""契约到底要求模型写多少字？——**上限**与**预算**是两回事。

    python tools/output-budget.py

## 为什么要有这个工具

六处断裂全部落在自由散文上（mechanism / expected_loss / success_criterion /
keep / quote）。在讨论「怎么让模型少写」之前，得先回答：
**是契约逼它写这么多，还是它自己想写这么多？**

初步答案：**是它自己想写这么多。** 契约里每一处长度约束都是 `maxLength`
（上限），没有任何一处表达「**目标长度**」。模型在上限内自由发挥，
于是产出 24537～42748 字符。

## 本工具只做统计，不改契约

- 槽位数：模型必须逐个产出的叶子节点
- 自由文本槽：没有 maxLength 的字符串（模型想写多长写多长）
- 上限合计：全部 maxLength 加总（这是**理论天花板**，不是预期值）

**上限合计是个荒谬的数字，这不是 bug。** 它说明 `maxLength: 6000`
起的作用是「拦住离谱输出」，而不是「控制文档规模」。
"""
from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.fusion.contract import RESULT_SCHEMA   # noqa: E402


class Walk:
    def __init__(self):
        self.slots = 0            # 叶子槽总数
        self.free = []            # 没有长度上限的字符串槽
        self.capped = Counter()   # maxLength -> 出现次数
        self.cap_sum = 0
        self.arrays = []

    def run(self, schema, path='(root)'):
        t = schema.get('type')
        if t == 'object':
            for k, v in (schema.get('properties') or {}).items():
                self.run(v, (path + '.' + k).strip('.'))
            return
        if t == 'array':
            lo, hi = schema.get('minItems'), schema.get('maxItems')
            self.arrays.append((path, lo, hi))
            self.per_item = getattr(self, 'per_item', {})
            before = self.slots
            if 'items' in schema:
                self.run(schema['items'], path + '[]')
            # 数组槽位数随元素数放大：按 maxItems 记上限，按 minItems 记下限
            self.per_item[path] = (self.slots - before, hi)
            return
        # 叶子
        self.slots += 1
        if t != 'string':
            return
        ml = schema.get('maxLength')
        if ml is None:
            self.free.append(path)
        else:
            self.capped[ml] += 1
            self.cap_sum += ml


def main() -> int:
    w = Walk()
    w.run(RESULT_SCHEMA)

    lines = ['=' * 92,
             '契约要求的输出规模（统计，非估算）',
             '=' * 92,
             '数据源：app/fusion/contract.py 的 RESULT_SCHEMA',
             '',
             '固定数量的数组（契约钉死的）：']
    for path, lo, hi in w.arrays:
        if lo == hi:
            lines.append('  %-52s 恰好 %d' % (path, lo))
    lines += ['',
              '可伸缩的数组（minItems..maxItems）：']
    for path, lo, hi in w.arrays:
        if lo != hi:
            lines.append('  %-52s %s..%s' % (path, lo, hi))
    lines += ['',
              '-' * 92,
              '叶子槽总数（按 schema 结构，不含数组放大）：%d' % w.slots,
              '其中**没有** maxLength 的字符串槽：%d' % len(w.free),
              '其中有 maxLength 的字符串槽：%d' % sum(w.capped.values()),
              '',
              'maxLength 分布：']
    for ml, n in sorted(w.capped.items()):
        lines.append('  maxLength=%-6d 出现 %3d 次' % (ml, n))
    lines += ['',
              '全部 maxLength 加总（理论天花板）：%d 字符' % w.cap_sum,
              '',
              '-' * 92,
              '没有 maxLength 的槽（清单）：']
    for p in w.free:
        lines.append('  %s' % p)
    lines += ['',
              '=' * 92,
              '结论（措辞已按数据更正过一次）',
              '=' * 92,
              '1. **那 %d 个「无 maxLength」槽不是问题。** 它们是 parent / orientation /'
              % len(w.free),
              '   kind / disposition 这类**枚举式短字段**，本来就写不长。',
              '   第一次表述把它们叫「自由文本槽」并暗示断裂落在这里，是错的。',
              '',
              '2. **真正的事实：%d 个字段各自允许写到 6000 字符。**' % w.capped[6000],
              '   断裂的 mechanism / expected_loss / success_criterion / keep **全都在这 %d 个里**。'
              % w.capped[6000],
              '',
              '3. **契约里没有任何一处表达「目标长度」。** 长度约束全是 maxLength（上限），',
              '   作用是「拦住离谱输出」，不是「控制文档规模」。模型在上限内自由发挥，',
              '   于是产出 24537～42748 字符。',
              '',
              '4. 所以控制输出规模**不需要改 schema 语义**，只需要给长度一个目标区间。',
              '   是否值得改、能降多少失败率——**尚未测量，不要先改默认路径**。']

    out = '\n'.join(lines)
    dest = Path(__file__).resolve().parents[1] / 'app' / 'fusion' / 'evaluations' / 'output-budget.txt'
    dest.write_text(out, encoding='utf-8')
    print(out)
    print('\n留档 → %s' % dest.name)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
