"""`Duplicate JSON key` 到底能不能修？——查清「两个值是否逐字节相同」。

    python tools/dup-key-audit.py [--stem deep-cb]

## 这个问题决定修不修

`ab-count-brief.txt`：B 臂 **4/16 次**卡在
「JSON repaired but rejected by strict checks: **Duplicate JSON key**」。

同一个键写了两遍。这有两种截然不同的性质：

- **两个值逐字节相同** → 删掉一个是**零内容变化**。
  和剥围栏、删尾随逗号属同一类，**可以进 `json_repair`**。
- **两个值不同** → 选哪一个都是**猜**，必须继续拒收。
  这不是「重复键」问题，是「模型在失步后重新同步、把同一处写了两种说法」——
  和机制定案里的内容缺失是同一个病，只是长得不一样。

**所以不能只统计「出现了多少次重复键」，必须统计「值相同 vs 值不同」。**

## 判据（写死）

1. **不修 `json.loads` 本身看不见的东西。** Python 的 `json.loads` 默认
   **静默接受**重复键（后者覆盖前者），所以必须自己扫 token 找重复。
   `object_pairs_hook` 可以拿到全部键值对——这是唯一可靠的路。
2. **区分嵌套层级**：同一个键名在不同对象里重复是正常现象，
   只有**同一个对象内**的重复键才是缺陷。
3. **值相同与否按「原始 JSON 文本的规范化后」比**，
   不能直接比 Python 对象（`1` 与 `1.0`、`true` 与 `true` 的表示差异）。
4. 样本不足或没抓到相关样本时，**明说「无法判定」**，不外推。
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')
ROOT = Path(__file__).resolve().parents[1]
EVAL = ROOT / 'app' / 'fusion' / 'evaluations'


def find_dups(pairs):
    """`object_pairs_hook`：找出**同一个对象内**的重复键。

    返回 [(键, [值1, 值2, …])]，只报出现 ≥2 次的。
    """
    seen = Counter(k for k, _ in pairs)
    out = []
    for key in seen:
        if seen[key] >= 2:
            vals = [v for k, v in pairs if k == key]
            out.append((key, vals))
    return out


def canon(v):
    """值的规范表示——用来判「是否逐字节等价」。

    `1` 与 `1.0` 在 JSON 语义上等价但文本不同；我们按**语义等价**判，
    因为 json_repair 的先例（尾随逗号、缺逗号）都是按语义等价修的。
    """
    return json.dumps(v, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':'))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--stem', default='deep-cb')
    ap.add_argument('--extra-glob', default=None,
                    help='额外的全文 glob（不带 .full 前缀），用于把历史样本一起算进来')
    args = ap.parse_args()

    files = sorted(EVAL.glob(args.stem + '-r*.full.txt'))
    if not files:
        print('找不到 %s-r*.full.txt —— 先跑 capture-deep.py' % args.stem)
        return 1

    total_dup = 0
    same_value = 0
    diff_value = 0
    per_file = []
    key_hist = Counter()

    for p in files:
        text = p.read_text(encoding='utf-8')
        found = []
        # ⚠️ hook **必须返回 dict**，否则 json.loads 拿到 list 会炸。
        # 第一版顺手调了一次 `object_pairs_hook=find_dups`（它返回 list），
        # 于是整份文本解析失败，统计恒为 0——又一个「工具静默归零」。
        # 收集与判定必须分两趟：hook 负责收，结果事后算。
        collected = []
        try:
            json.loads(text,
                       object_pairs_hook=lambda pr: collected.append(pr) or dict(pr))
        except ValueError:
            per_file.append((p.name, -1, 0, 0))   # -1 = 这份本身坏掉，不参与统计
            continue
        for pairs in collected:
            for key, vals in find_dups(pairs):
                found.append((key, vals))
        if not found:
            per_file.append((p.name, 0, 0, 0))
            continue
        for key, vals in found:
            total_dup += 1
            key_hist[key] += 1
            first = canon(vals[0])
            if all(canon(v) == first for v in vals):
                same_value += 1
            else:
                diff_value += 1
        per_file.append((p.name, len(found),
                         sum(1 for _k, vs in found
                             if all(canon(x) == canon(vs[0]) for x in vs)),
                         sum(1 for _k, vs in found
                             if not all(canon(x) == canon(vs[0]) for x in vs))))

    lines = ['=' * 88,
             'Duplicate JSON key 审计 —— 决定它能不能进 json_repair',
             '数据源：%s-r*.full.txt（%d 份）' % (args.stem, len(files)),
             '=' * 88, '']
    lines.append('逐份：%s' % ('（无重复键' if not per_file else ''))
    for name, d, s, df in per_file:
        lines.append('  %-30s 重复 %d 处（值相同 %d / 值不同 %d）'
                     % (name[-30:], d, s, df))
    lines += ['',
              '重复键总处数：%d' % total_dup,
              '  其中**值逐字节等价**：%d' % same_value,
              '  其中**值不同**（选哪个都是猜）：%d' % diff_value,
              '']
    if key_hist:
        lines.append('重复最多的键：%s'
                     % '、'.join('%s(%d)' % kv for kv in key_hist.most_common(8)))
        lines.append('')

    lines.append('=' * 88)
    lines.append('判定')
    lines.append('=' * 88)
    if total_dup == 0:
        lines += ['**这批样本里一处重复键都没有。**',
                  '不能据此说「重复键不是问题」——只能说**本批没采到**。',
                  '需要更大样本，或换更可能触发它的配置。']
    elif diff_value > same_value:
        lines += ['**值不同的占多数 → 不可修。**',
                  '这不是「重复键」问题，是「失步后重新同步、把同一处写了两种说法」，',
                  '和机制定案里的内容缺失是同一个病。**修它就是猜。**',
                  '正确处置：继续拒收，把它当成内容缺失的另一个表现。']
    elif same_value > 0:
        lines += ['**值相同的有 %d 处 → 这是零语义可修的**，' % same_value,
                  '和剥围栏、删尾随逗号同一类：删掉重复的那一份，内容一个字节都不变。',
                  '⚠️ 但**必须写死条件**：只在两个值**逐字节等价**时删；',
                  '任何一个值不同就继续拒收，且**不许静默取后者**。',
                  '**值不同的 %d 处仍然必须拒收。**' % diff_value]
    else:
        lines += ['全部重复键的值都不同 → 不可修，当成内容缺失处理。']

    out = '\n'.join(lines)
    dest = EVAL / (args.stem + '-dupkey.txt')
    dest.write_text(out, encoding='utf-8')
    print(out)
    print('\n留档 → %s' % dest.name)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
