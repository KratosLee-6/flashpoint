"""工作区里哪些是**证据**、哪些是**废数据**——量出来，不凭印象。

    python tools/audit-workspace.py

## 为什么要有这个工具

本项目踩过好几次「证据」和「垃圾」混在一起的坑：

- `capture-defects.py` 用 `CTX = 260` 只存切片，结果形态分类整个作废。
- 用占位密钥跑一次采样，把 n=8 的真实留档覆盖成了 1 轮占位数据。
- 各种 `--out` 写出的中间产物散在 `evaluations/` 里，没人说得清哪些还有效。

所以「能不能删」不能靠印象。**先分类，再决定。**

## 判据

| 类别 | 判据 | 处置 |
|---|---|---|
| **raw 证据** | 模型真实原话，含版本戳 | **永不删** |
| **derived 派生指标** | 由算法算出来的，随算法变 | 留，但必须带戳 |
| **采样产物** | 本轮实验存下来的模型输出 | 看有没有对应的索引 JSON |
| **孤儿** | 没有任何索引引用、也不带版本戳 | **候选删除** |
| **探针残留** | 冒烟测试/守卫自检留下的一次性文件 | 候选删除 |

## 本脚本只报告，不删

删除是不可逆的，必须由机主逐条过。本脚本给的是**清单和依据**。
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')
ROOT = Path(__file__).resolve().parents[1]
EVAL = ROOT / 'app' / 'fusion' / 'evaluations'

STAMP = re.compile(r'(git_commit|algorithm_fingerprint|provenance|generated_at)')
#: 像文件名的串（索引里存的大多是裸文件名）
FILENAMEISH = re.compile(r'^[\w.\\-]+\.(txt|json|md)$')
#: **只有我们自己的工具产出的文件才算「留档引用」**——判据是命名约定，不是扩展名。
#:
#: 第一版用「像文件名」就收，于是断链表里绝大多数是：
#:   · `SKILL.md` —— **模型引用输入包里的文件**（每个 Skill 包都有它）
#:   · `evidence_class.md` / `protocol_spec.md` —— **模型声称要产出的产物路径**
#:     （出现在 `.artifacts[N].path` 键下）
#: 两者都**不是**对留档的引用。**证据一份没丢，是扫描器误报。**
#: 这是本项目第五次「自己的扫描器给出错误负面结论」。
OUR_ARTIFACT = re.compile(
    r'^[\w.-]+-r\d+(\.full)?\.txt$'          # xxx-r01.txt / xxx-r01.full.txt
    r'|^[\w.-]+-ok\d+\.full\.txt$'           # xxx-ok01.full.txt
    r'|^[\w.-]+-review\.txt$')
#: ⚠️ **不要**加「`^[\w.-]+\.json$`」这一支。
#: 加了之后，`evidence_schema.json`、`packet-sandbox-pair.json` 这类
#: **模型声称要产出的产物名**（出现在 `.artifacts[N].path` /
#: `.artifact_names.inferred[N].to` 键下）又会被算成「留档引用」，
#: 于是凭空多出 14 条断链。**索引之间不会用裸文件名互相引用**，
#: 留档产物一律带 `-rNN` / `-okNN` / `.full` 这类约定。



def has_stamp(text):
    return bool(STAMP.search(text))


def collect_referenced(index_files):
    """**真的**去索引里找引用，而不是只看文件头有没有版本戳。

    第一版只查了「文件前 4000 字里有没有 git_commit / provenance」，
    于是把 `fulltext-n16-r02.full.txt` 这类**被 `fulltext-n16.json` 的
    `full_file` 指着**的模型原话判成了孤儿候选（125 个 / 2.2MB）。
    **一个自己造坏的分类会把整份审计带偏** —— 与本项目记录的
    「自己的工具给出错误负面结论」同一类。
    """
    refs = set()
    for p in index_files:
        try:
            obj = json.loads(p.read_text(encoding='utf-8'))
        except (json.JSONDecodeError, OSError, UnicodeDecodeError):
            continue

        def walk(node):
            if isinstance(node, dict):
                for v in node.values():
                    walk(v)
            elif isinstance(node, list):
                for v in node:
                    walk(v)
            elif isinstance(node, str):
                # ⚠️ **不要**用「含路径分隔符」来过滤。第一版写了
                # `if base != node: refs.add(base)`，而索引里的
                # `full_file` 存的是**裸文件名**（`fulltext-n16-r01.full.txt`），
                # 于是 125 个被引用的原话全被判成孤儿，识别率只剩 1 个。
                # 改成按「像文件名」判断。
                base = Path(node).name
                if FILENAMEISH.match(base) and OUR_ARTIFACT.match(base):
                    refs.add(base)
        walk(obj)
    return refs


def scan_source_refs(names):
    """在源码里找这些文件名——**字面量**与**动态拼接**两种都要查。

    ## 为什么不能只做字面量 grep

    本项目的采样工具普遍是这么写的：
        path = EVAL / ('%s-%s-r%02d.txt' % (args.stem, arm, n))
    `seg-retry-r01-cand-A.txt` 这个名字**在源码里根本没有字面量**，
    只字面量 grep 会把它判成「无引用 → 可删」，
    **而它其实正是一次真实采样的原话**。

    所以对每个文件同时查：
      · 字面量：文件名整串出现在某个源文件里
      · 前缀：文件名的 stem 前缀（`-rNN` 之前的部分）出现在源码里
        且源码里有能生成它的格式串 → 判为「动态引用」

    ## 动态引用的是**最不能删**的一类

    删了它，下一次同 stem 的采样会重新生成同名文件——
    但**这次的真实原话就没了**，而脚本会以为它还在。
    """
    src_dirs = [ROOT / 'tools', ROOT / 'app', ROOT / '05_建设规划']
    sources = []
    for d in src_dirs:
        if not d.is_dir():
            continue
        for p in d.rglob('*'):
            # ⚠️ **只扫代码，不扫 .md。** 第一版把 .md 也扫进去，
            # 于是 EVIDENCE-INDEX.md 里**提到过**的文件名一律被判成
            # 「源码里有字面量引用」——文档提到 ≠ 代码依赖，那 56 个大半是这么来的。
            if p.is_file() and p.suffix in ('.py', '.js', '.cjs', '.mjs', '.ps1'):
                try:
                    sources.append((p, p.read_text(encoding='utf-8',
                                                   errors='replace')))
                except OSError:
                    continue

    literal, dynamic = set(), {}
    tags = {'cand', 'prof', 'retry', 'rev', 'ok', 'review'}
    for name in names:
        head = re.split(r'-r\d+', name)[0]          # 去掉轮次
        head = head.rsplit('.', 1)[0]
        # **按标签切**，直到碰上轮次/段标签/单字符段为止。
        # 第三版用「整个 stem 去后缀」去匹配，得到的 `seg-retry-retry-B`
        # 在源码里根本不存在，于是 24 份**真实模型原话**被判成「没人引用、可删」。
        # 这比分类不准更糟——**会让机主去删证据**。
        toks = []
        for t in head.split('-'):
            if t in tags or len(t) <= 1:
                break
            toks.append(t)
        stem = '-'.join(toks)
        for p, text in sources:
            if name in text:
                literal.add(name)
                break
        if name in literal or not stem:
            continue
        for p, text in sources:
            if stem in text:
                dynamic.setdefault(name, []).append(p.name)
                break
    return literal, dynamic


def main() -> int:
    files = sorted(p for p in EVAL.iterdir() if p.is_file())
    index_files = [p for p in files if p.suffix == '.json']
    refs = collect_referenced(index_files)
    present = {p.name for p in files}

    indexed, referenced, probes, orphans, code = [], [], [], [], []
    total = 0

    for p in files:
        total += p.stat().st_size
        try:
            head = p.read_text(encoding='utf-8')[:4000]
        except (UnicodeDecodeError, OSError):
            head = ''
        rec = {'file': p.name, 'bytes': p.stat().st_size, 'stamp': has_stamp(head)}
        if p.suffix in ('.py', '.js', '.cjs', '.mjs', '.ps1'):
            # **脚本不是数据。** 它们放在 evaluations/ 下只是历史习惯，
            # 放进「孤儿候选」会让清理建议去删工具代码。
            rec['kind'] = '脚本（非数据，不进清理清单）'
            code.append(rec)
        elif re.match(r'^(probe|guard-probe|.*-smoke|e1-vendor-smoke)', p.name):
            rec['kind'] = '探针残留'
            probes.append(rec)
        elif p.suffix == '.json':
            rec['kind'] = '索引'
            indexed.append(rec)
        elif p.name in refs:
            rec['kind'] = '被索引引用的原话'
            referenced.append(rec)
        else:
            rec['kind'] = '孤儿候选'
            orphans.append(rec)

    # 源码引用扫描（字面量 + 动态拼接）
    orphan_names = {r['file'] for r in orphans}
    lit, dyn = scan_source_refs(orphan_names)
    by_code = [r for r in orphans if r['file'] in lit]
    by_dyn = [r for r in orphans if r['file'] in dyn and r['file'] not in lit]
    truly_free = [r for r in orphans
                  if r['file'] not in lit and r['file'] not in dyn]

    # 谁引用了谁（只为报告，不删）
    referrers = {}
    for name in refs & present:
        for q in index_files:
            try:
                if name in q.read_text(encoding='utf-8'):
                    referrers.setdefault(name, []).append(q.name)
            except (OSError, UnicodeDecodeError):
                pass

    dangling = sorted(n for n in refs
                      if n.endswith(('.txt', '.json')) and n not in present)

    lines = ['=' * 88,
             '工作区留档审计（只报告，不删）',
             '目录：app/fusion/evaluations/',
             '=' * 88, '',
             '合计 %d 个文件 / %.1f MB' % (len(files), total / 1048576),
             '索引引用到的文件名 %d 个，其中**指向不存在文件**的 %d 个'
             % (len(refs & present), len(dangling)), '']

    for title, group in (('索引 JSON（保留）', indexed),
                         ('被索引引用的模型原话（保留，这是证据）', referenced),
                         ('探针残留（候选清理）', probes),
                         ('脚本：不是数据（不在清理清单里）', code),
                         ('孤儿·源码里有字面量引用（保留）', by_code),
                         ('孤儿·源码按格式串动态生成（**最不能删**）', by_dyn),
                         ('孤儿·真的没人引用（候选删除）', truly_free)):
        lines.append('─' * 88)
        lines.append('%s —— %d 个，%.1f MB'
                     % (title, len(group), sum(r['bytes'] for r in group) / 1048576))
        lines.append('─' * 88)
        if not group:
            lines.append('  （无）')
            continue
        for r in sorted(group, key=lambda x: -x['bytes'])[:30]:
            extra = ''
            if r['file'] in referrers:
                extra = '  ← ' + '、'.join(referrers[r['file']][:2])
            lines.append('  %-42s %8.1f KB%s'
                         % (r['file'][:42], r['bytes'] / 1024, extra))
        if len(group) > 30:
            lines.append('  …… 还有 %d 个' % (len(group) - 30))
        lines.append('')

    if dangling:
        lines.append('⚠️ **索引指向不存在的文件**（%d 个，索引已失效）：' % len(dangling))
        for n in dangling[:20]:
            lines.append('  · %s' % n)
        lines.append('  → 这些索引的原始证据丢了/被清掉了，**索引本身不能再当证据用**。')
        lines.append('')

    lines += [
        '**处置建议（需要你逐条点头，我不会自己删）**：',
        '  · 索引 JSON：保留。它是「这批原话是在什么条件下产生的」的说明书。',
        '  · 被索引引用的模型原话：**一律保留**。删了索引就指向空气。',
        '  · 孤儿·源码字面量引用：保留。删了脚本就找不到它。',
        '  · 孤儿·源码动态生成：**最不能删**。下一次同 stem 的采样会重新生成同名文件，',
        '    但这次的真实原话就没了，而脚本会以为它还在——**静默的证据丢失**。',
        '  · 探针残留（`probe-*` / `*-smoke*` / `e1-vendor-smoke*`）：',
        '    守卫自检的一次性产物，逻辑已固化在 tools/ 里，删了不丢能力。',
        '  · 真的没人引用的：可删，合计 %.1f KB。' % (
            sum(r['bytes'] for r in truly_free) / 1024),
        '',
        '⚠️ 本脚本**不会**删除任何东西。删除是不可逆的。',
    ]
    out = '\n'.join(lines)
    dest = EVAL / 'workspace-audit.txt'
    dest.write_text(out, encoding='utf-8')
    print(out)
    print('\n留档 → %s' % dest.name)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
