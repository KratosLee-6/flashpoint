"""真机制：模型**提前闭合了外层容器，然后继续按「还在里面」的写法往下写**。

    python tools/premature-close.py

## 这个发现怎么来的

`fulltext-n16` 抓到 16 份失败全文，`classify` 判成
13 个 `incomplete_mid_document`、2 个 `trailing_junk`、1 个 `incomplete_at_tail`。
「中段失步、后面还有 5k～35k 字符」这个说法一直说不通——那后面到底是什么？

对两份 `trailing_junk` 打印「合法 JSON 前缀 + 尾巴」之后看到了：
前缀结束处紧接着是 `,"direction_id":"c1","disposition":"blocked",…`
——**是同一个对象的续写**。而且那个"合法前缀"的顶层键里，
数组元素的字段（`orientation`/`disposition`/`direction_id`）和容器键（`candidates`）
混在了一起。**容器被提前闭合了。**

于是 `from_end` 量的根本不是「重新同步的内容」，而是**续写残片的长度**。
之前那套「中段失步 vs 停在尾部」的说法因此需要改写。

## 本脚本验的是一件可证伪的事

对每一份失败全文：
1. 用 `raw_decode` 找到**最长的合法 JSON 前缀**；
2. 看剩下的尾巴**是不是一个续写残片**——判据：去空白后首字符属于
   `, { [` 或引号，且能被 `json.loads` 解析成某个对象的延续；
3. 看这个前缀里的顶层键**有没有把数组元素字段写到了顶层**（闭合过早的直接指纹）。

三条都成立 = 机制成立。**任一条大面积不成立，就推翻这个说法。**
"""
from __future__ import annotations

import json
import re
import sys
from collections import Counter
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')
EVAL = Path(__file__).resolve().parents[1] / 'app' / 'fusion' / 'evaluations'
STEM = sys.argv[1] if len(sys.argv) > 1 else 'fulltext-n16'

#: 顶层**容器键**——契约要求它们是数组
CONTAINER_KEYS = ('profiles', 'candidates', 'direction_reviews')
#: 顶层**元素字段**——它们只该出现在数组元素里
ELEMENT_FIELDS = ('orientation', 'direction_id', 'disposition', 'title',
                  'problem', 'expected_outcome', 'contribution_a',
                  'contribution_b', 'new_mechanism', 'workflow', 'artifacts',
                  'ablation_checks', 'blockers', 'rationale', 'evaluation',
                  'gaps_to_fill', 'decision', 'reason')


def longest_prefix(text: str):
    """最长的合法 JSON 前缀。返回 (对象, 结束位置)。"""
    s = text.lstrip()
    try:
        obj, end = json.JSONDecoder().raw_decode(s)
        return obj, end
    except ValueError:
        return None, 0


def looks_like_continuation(tail: str) -> bool:
    """尾巴是不是「容器闭合后又开始的续写残片」。

    ⚠️ **只判首字符形态，不要求残片自身能解析。**
    第一版要求「补个开口后能 `json.loads`」——**那个判据是死的**：
    残片本来就是截断的（`...,"evaluation":[{` 这种），永远解析不了，
    于是函数恒返回 False，「机制不成立」的结论是判据自己造出来的。

    正确判据：去空白后首字符是 `,` `{` `[` 或引号——
    即**结构上像是同一个对象/数组的延续**，而不是新起一句话。
    纯自然语言续写（中文散文）首字符不是这些，不算。
    """
    t = tail.lstrip()
    if not t:
        return False
    return t[0] in ',{["'


def main() -> int:
    files = sorted(EVAL.glob(STEM + '-r*.full.txt'))
    if not files:
        print('找不到 %s-r*.full.txt —— 先跑 capture-defects.py --prefix %s'
              % (STEM, STEM))
        return 1

    rows = []
    for p in files:
        text = p.read_text(encoding='utf-8')
        obj, end = longest_prefix(text)
        if obj is None or not isinstance(obj, dict):
            rows.append((p.name, None, len(text), 0, False, False, ()))
            continue
        tail = text.lstrip()[end:]
        top = set(obj)
        leaked = sorted(top & set(ELEMENT_FIELDS))     # 元素字段漏到顶层 = 提前闭合
        cont = looks_like_continuation(tail)
        rows.append((p.name, sorted(top), len(text), end, cont, bool(leaked),
                     tuple(leaked)))

    lines = ['=' * 100,
             '真机制核验：外层容器是否被提前闭合',
             '数据源：evaluations/%s-r*.full.txt（%d 份，全是失败样本）' % (STEM, len(rows)),
             '=' * 100, '']
    lines.append('%-30s %-8s %-9s %-9s %-11s %s'
                 % ('样本', '全文', '合法前缀', '残片长度', '尾巴像续写', '元素字段漏到顶层'))
    lines.append('-' * 100)
    for name, top, total, end, cont, leaked, fields in rows:
        if top is None:
            lines.append('%-30s %-8d %-9s %-9s %-11s %s'
                         % (name[-30:], total, '无', '-', '-', '-'))
            continue
        lines.append('%-30s %-8d %-9d %-9d %-11s %s'
                     % (name[-30:], total, end, total - end,
                        '是' if cont else '否',
                        '、'.join(fields) if fields else '（无）'))
    lines.append('')

    with_prefix = [r for r in rows if r[1] is not None]
    n_cont = sum(1 for r in with_prefix if r[4])
    n_leak = sum(1 for r in with_prefix if r[5])
    n_both = sum(1 for r in with_prefix if r[4] and r[5])

    lines += ['-' * 100,
              '**有合法前缀**（= 文档提前闭合过，后面还有续写）：%d / %d'
              % (len(with_prefix), len(rows)),
              '**没有合法前缀**（= 文档本身就没写完）：%d / %d'
              % (len(rows) - len(with_prefix), len(rows)),
              '',
              '在「有合法前缀」的那 %d 份里：' % len(with_prefix),
              '  尾巴像「续写残片」：%d' % n_cont,
              '  元素字段漏到顶层（提前闭合的指纹）：%d' % n_leak,
              '  两者同时成立：%d' % n_both,
              '', '=' * 100, '判定', '=' * 100]

    n_total = len(rows)
    if n_both == len(with_prefix) and n_both >= 4:
        lines += ['**「提前闭合 + 续写」是唯一机制。**']
    elif 0 < n_both < 0.7 * n_total:
        lines += [
            '**这是两种形状，不是一种机制。** 我先前说的「统一机制」是错的，',
            '而且那个说法来自**对两份样本的目测**——n=2 不足以定性。',
            '',
            '  · %d/%d 份**文档本身没写完**（连一个完整前缀都没有）。' % (n_total - n_both, n_total),
            '    这与 `mechanism-final.txt` 里「停在尾部 / 中段失步」的观察一致。',
            '  · %d/%d 份**提前闭合了外层容器，然后继续按「还在里面」的写法往下写**：' % (n_both, n_total),
            '    指纹是「存在合法前缀」+「元素字段漏到顶层」+「尾巴是续写残片」三条同时成立。',
            '',
            '所以正确说法是：**提前闭合只占一小部分，不能当统一机制用。**',
            '本文件只判这两种形状的分布，不解释「为什么没写完」——那仍然未知。',
        ]
    else:
        lines += ['**证据不足。** 既有合法前缀的样本太少，',
                  '下不了「这是哪种形状」的结论。']

    out = '\n'.join(lines)
    dest = EVAL / (STEM + '-premature-close.txt')
    dest.write_text(out, encoding='utf-8')
    print(out)
    print('\n留档 → %s' % dest.name)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
