"""15 个断链索引：它们指向的文件是真的没了，还是改名了？

    python tools/audit-dangling.py

## 为什么这条要紧

`workspace-audit.txt` 查出**索引引用了 15 个不存在的文件**。
索引是「这批原话是在什么条件下产生的」的说明书——
**说明书的附件丢了，说明书就不能再当证据用。**

而区分「证据真丢了」和「只是改名/挪窝」很重要：
- 真丢了 → 那些实验**不可复现也不可核对**，要按作废处理
- 改名了 → 补一行映射就救回来了

## 本脚本只报告，不改也不删

删和改都不可逆，先看清单。
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')
ROOT = Path(__file__).resolve().parents[1]
EVAL = ROOT / 'app' / 'fusion' / 'evaluations'
REPO = ROOT

FILENAMEISH = re.compile(r'^[\w.\\-]+\.(txt|json|md)$')


def collect_refs(index_files):
    """(引用它的索引文件, 被引用的名字, 出现次数, 键路径)"""
    out = []
    for p in index_files:
        try:
            obj = json.loads(p.read_text(encoding='utf-8'))
        except (json.JSONDecodeError, OSError, UnicodeDecodeError):
            continue
        hits = []

        def walk(node, path):
            if isinstance(node, dict):
                for k, v in node.items():
                    walk(v, path + '.' + str(k))
            elif isinstance(node, list):
                for i, v in enumerate(node):
                    walk(v, '%s[%d]' % (path, i))
            elif isinstance(node, str):
                b = Path(node).name
                if FILENAMEISH.match(b) and b not in (p.name,):
                    hits.append((b, path))
        walk(obj, '')
        for name, path in hits:
            out.append((p.name, name, path))
    return out


def main() -> int:
    present = {p.name for p in EVAL.iterdir() if p.is_file()}
    # 全仓库同名文件（可能是挪到别的目录了）
    repo_files = {p.name: p for p in REPO.rglob('*')
                  if p.is_file() and '.git' not in p.parts}

    index_files = [p for p in EVAL.glob('*.json')]
    refs = collect_refs(index_files)

    # 排除自引用与「指向索引自己」的正常情形
    dangling = []
    for src, name, path in refs:
        if name in present or name == src:
            continue
        dangling.append((src, name, path))

    lines = ['=' * 92,
             '断链索引审计：索引引用了不存在的文件',
             '=' * 92, '',
             '断链条目 %d 处，涉及 %d 个索引'
             % (len(dangling), len({d[0] for d in dangling})), '']
    if not dangling:
        lines.append('**没有断链。**')
    else:
        lines.append('%-38s %-34s %s' % ('引用它的索引', '缺失的文件名', '在索引里的键路径'))
        lines.append('-' * 92)
        for src, name, path in sorted(dangling):
            mark = ''
            if name in repo_files:
                mark = '  ← 仓库别处有同名（挪窝了）'
            elif not name.endswith(('.txt', '.json', '.md')):
                mark = '  ← 疑似误报（不是文件名）'
            lines.append('%-38s %-34s %s%s'
                         % (src[:38], name[:34], path, mark))
    lines += ['', '=' * 92,
              '**处置建议（要你点头，我不自己动）**', '',
              '  · 标「挪窝了」的：补一行「旧名 → 新名」映射就能救回来，**不用作废**。',
              '  · 标「疑似误报」的：是我的引用扫描把普通字符串当成了文件名，',
              '    **该修的是扫描器，不是索引**。',
              '  · 其余（真找不到同名文件）：那些实验的原始证据已经不在了，',
              '    索引只能标作废，**不能继续当证据引用**。', '']
    n_moved = sum(1 for _s, n, _p in dangling if n in repo_files)
    lines.append('小结：挪窝 %d 条，疑似误报 %d 条，真缺失 %d 条'
                 % (n_moved, len(dangling) - n_moved
                    - sum(1 for _s, n, _p in dangling if not n.endswith(('.txt', '.json', '.md'))),
                    len(dangling) - n_moved))
    out = '\n'.join(lines)
    dest = EVAL / 'dangling-indexes.txt'
    dest.write_text(out, encoding='utf-8')
    print(out)
    print('\n留档 → %s' % dest.name)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
