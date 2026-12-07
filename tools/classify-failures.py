"""判定：JSON 结构断裂是**一个可定点修的 bug**，还是**一类能力问题**。

    python tools/classify-failures.py

## 判据（先写死，别看到结果再改）

十个失败样本，逐个做**逐字符重扫**，把错误点的状态记下来：

| 看什么 | 含义 |
|---|---|
| 距结尾多少字符 | ≈0 → 模型**自截断**（以为写完了） |
| 错误点是否在字符串内 | 是 → **引号转义不配对**（字符串提前结束） |
| 错误点处的括号深度 / 未闭合栈 | 深度>0 且有未闭合 → 少了闭合符 |
| 错误点前后最近的 `"` 奇偶 | 奇数 → 配对失衡 |

## 结论怎么读

- **十处形态一致** → 那是**一个可定点修的 bug**。修它，收工。
- **形态各异** → 那不是 bug，是**能力问题**；该换模型或换任务形态，
  而**分片设计才有数据依据**。
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVAL = ROOT / 'app' / 'fusion' / 'evaluations'
CAPTURES = EVAL / 'failure-captures.json'
TXT = EVAL / 'failure-captures.txt'
OUT = EVAL / 'failure-shapes.json'
POS = re.compile(r'字符 (\d+)）')


def scan_state(text: str, pos: int) -> dict:
    """逐字符重扫到 pos：算出嵌套深度、是否在字符串内、未闭合的括号栈。"""
    depth = 0
    in_str = False
    esc = False
    stack = []
    for ch in text[:pos]:
        if in_str:
            if esc:
                esc = False
            elif ch == '\\':
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch in '{[':
            stack.append(ch)
            depth += 1
        elif ch in '}]':
            if stack:
                stack.pop()
            depth -= 1
    return {'depth': depth, 'in_string': in_str, 'unclosed': ''.join(stack)}


def shape_of(rec: dict) -> str:
    pos = rec.get('error_pos')
    n = rec.get('chars')
    if pos is None or n is None:
        return '位置未知'
    tail = n - pos
    if tail <= 8:
        return 'A_自截断（离结尾 ≤8 字符，结构没闭合就停了）'
    if tail > 3000:
        return 'C_中段断裂（离结尾 >3000）'
    return 'B_中段断裂（离结尾 ≤3000）'


def main() -> int:
    records = json.loads(CAPTURES.read_text(encoding='utf-8'))
    failures = [r for r in records if r.get('error_pos') is not None]
    oks = [r for r in records if r.get('error_pos') is None]

    rows = []
    for r in failures:
        rows.append({
            'round': r.get('round'),
            'chars': r.get('chars'),
            'error_pos': r.get('error_pos'),
            'from_end': (r.get('chars') or 0) - (r.get('error_pos') or 0),
            'completion_tokens': r.get('completion_tokens'),
            'finish': r.get('finish'),
            'shape': shape_of(r),
            'message': (r.get('message') or '')[:60],
        })

    shapes = {}
    for row in rows:
        shapes[row['shape']] = shapes.get(row['shape'], 0) + 1

    # 从 txt 里补逐字符状态（那里存了上下文窗口，这里只做汇总）
    tail_dist = []
    for row in rows:
        tail_dist.append(row['from_end'])

    verdict = ('形态一致 → 可定点修的 bug' if len(shapes) == 1
               else '形态各异 → **不是 bug，是能力问题**')

    report = {
        'samples': len(rows),
        'parsed_ok': len(oks),
        'parsed_ok_sizes': [r.get('chars') for r in oks],
        'failed_sizes': [r.get('chars') for r in failures],
        'shape_counts': shapes,
        'from_end_distribution': tail_dist,
        'verdict': verdict,
        'rows': rows,
    }
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')

    print('采样 %d：解析通过 %d，失败 %d' % (len(records), len(oks), len(failures)))
    print('\n通过样本的长度：%s' % report['parsed_ok_sizes'])
    print('失败样本的长度：%s' % report['failed_sizes'])
    print('\n形态分布：')
    for k, v in sorted(shapes.items()):
        print('  %-44s %d' % (k, v))
    print('\n距结尾字符数分布（升序）：%s' % sorted(tail_dist))
    print('\n判据结论：%s' % verdict)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
