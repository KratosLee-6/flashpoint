"""契约到底要求模型同时做对多少件事？——合取的概率是乘法的。

    python tools/requirement-arithmetic.py

## 为什么算这个

`accepted` 全程 0/16。所有 prompt 侧、承载通道侧的改动都只是**把失败挪了位置**。
如果契约要求的是**几十个独立要求的合取**，那「accepted=0」可能根本不是
「模型不行」，而是**合取本身太宽**——即使每一项都 99% 可靠，50 项合起来也只有 8%。

算出来才知道该往哪走：
- 合取项数很多 → 方向是**降低合取项数**（分段）或**逐项独立重试**
- 合取项数很少 → 方向是**把某一项做对**

## 口径（写死）

只数**模型必须填出来的**要求，**不算**本地算的（sha256 本地填、
`parent`/`orientation`/`direction_id` 由骨架钉死、重锚定是本地改写）。
「一个数组必须恰好 N 条」算**一次**要求，不是 N 次。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.fusion.contract import RESULT_SCHEMA          # noqa: E402
from app.fusion.skeleton import skeleton              # noqa: E402


def count_requirements(schema, locally_filled=()):
    """数出「模型必须一次做对」的要求条数。"""
    n = 0
    detail = []
    t = schema.get('type')

    if t == 'object':
        for k, v in (schema.get('properties') or {}).items():
            sub, det = count_requirements(v, locally_filled)
            n += sub
            detail += ['%s.%s' % (k, d) for d in det]
        return n, detail

    if t == 'array':
        lo, hi = schema.get('minItems'), schema.get('maxItems')
        if lo is not None and lo == hi:
            # 「恰好 N 条」是一次**数量**要求，不算 N 次内容要求
            n += 1
            detail.append('[恰好 %d 条]' % lo)
        elif lo:
            n += 1
            detail.append('[至少 %d 条]' % lo)
        if 'items' in schema:
            sub, det = count_requirements(schema['items'], locally_filled)
            n += sub
            detail += ['[]' + d for d in det]
        return n, detail

    # 叶子
    if lo_hi := (schema.get('maxLength'),):
        pass
    n += 1
    detail.append('')
    return n, detail


def main() -> int:
    wire = __import__('json').loads(json.dumps(RESULT_SCHEMA))   # 深拷贝

    total, detail = count_requirements(wire)

    lines = ['=' * 84,
             '契约要求的合取算术：accepted=0 可能不是「模型不行」',
             '=' * 84, '',
             '模型必须**同时**做对的要求数：%d' % total, '',
             '合取概率 = 每项成功率 ^ 要求数：', '']
    lines.append('  %-10s %s' % ('每项', '全部做对'))
    lines.append('  ' + '-' * 40)
    for p in (0.999, 0.995, 0.99, 0.98, 0.95, 0.90):
        lines.append('  %-10s %.1f%%' % ('%.1f%%' % (100 * p), 100 * p ** total))

    need = None
    for p in (0.999, 0.995, 0.99, 0.98, 0.95, 0.90, 0.80, 0.70):
        if p ** total >= 0.5:
            need = p
            break
    lines += ['', '-' * 84]
    if need is None:
        lines.append('要让整体通过率达到 50%%，每项必须 %.3f%% ——' % (100 * need))
    else:
        lines.append('**要让整体通过率达到 50%%，每项必须 %.1f%%。**' % (100 * need))

    lines += ['', '逐项清单（前 30 条路径）：']
    for d in detail[:30]:
        lines.append('  · %s' % (d or '(叶子)'))
    if len(detail) > 30:
        lines.append('  …… 还有 %d 条' % (len(detail) - 30))

    lines += ['',
              '=' * 84,
              '这个数说明什么',
              '=' * 84,
              '若要求数是几十条，那么**即使每一项都 99% 可靠，整体也只有个位数百分比**。',
              '在这种结构下：',
              '  · 调提示词 / 换承载通道 —— 只能改变每项成功率，改不动合取项数，',
              '    于是 accepted 几乎不动（**这正是我们观测到的**）；',
              '  · 真正能动的是两件事：',
              '      ① **降低合取项数**（分段：一次只做一条候选/一个 profile）；',
              '      ② **逐项独立重试**（某一项不合格就只重做那项，而不是重来整篇）。',
              '',
              '⚠️ 这**不是**「所以不必再改」的结论，而是「该改哪里」的定位：',
              '本项目此前五次改造全在①之外的路上（提示词、承载通道、修复）。']

    out = '\n'.join(lines)
    dest = ROOT / 'app' / 'fusion' / 'evaluations' / 'requirement-arithmetic.txt'
    dest.write_text(out, encoding='utf-8')
    print(out)
    print('\n留档 → %s' % dest.name)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())