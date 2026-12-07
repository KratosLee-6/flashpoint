"""证据留档的有效性审计：哪些还能用、哪些已被取代、哪些**根本不知道自己过期了**。

    python tools/audit-evidence.py

## 为什么必须做这件事

2026-10-04 一天之内算法改了六轮：frontmatter 剔除、词表白名单、退化路径回落判据、
骨架接线、JSON 容错、归位记账键摘除。**而 `app/fusion/evaluations/` 里的 50 份留档
没有一份记录自己是哪一版代码产出的。**

后果很具体：下一个读 CHANGELOG 或留档的人（或 agent）会**把旧数字当新结论引用**——
而这正是本项目反复吃亏的形态（「引用历史记录而不当场实测」）。

## 审计分三档

| 档 | 含义 | 该怎么办 |
|---|---|---|
| **raw** | 记的是**模型原话**（原始响应/结果对象） | **不过期**——那是当时模型真的写的东西，是证据 |
| **derived** | 记的是**对算法输出算出来的指标** | 随算法变，**必须标取代关系** |
| **unknown** | 分不清 | **最危险**：先归档再谈 |

⚠️ **不删任何一份。** 本项目最忌讳「只留成功那次」；删证据比留过期证据危险得多。
处理方式是**标注取代关系**，让读者知道该信哪一份。
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVAL = ROOT / 'app' / 'fusion' / 'evaluations'

#: 今天改动的算法组件——凡是对这些组件做过度量的派生指标，都受影响。
CHANGED_TODAY = {
    'capability.frontmatter_span': 'YAML frontmatter 不再进入能力层（实测 54.1% 候选受影响）',
    'capability.ENVIRONMENT_LEXICON': '强场景词改用白名单词表（主路径产出 1 → 14）',
    'collide.assemble 回落判据': '「产出了」改为「拿到抓手了」才顶掉退化路径',
    'engine.unfence': '剥掉包住整个响应的 markdown 围栏',
    'json_repair': '只修尾随逗号与对象成员间缺逗号',
    'contract.no_unescaped_quotes': '新增一条提示词不变量（后被 n=8 证明无效）',
    'evidence_reanchor.strip_relocation_marks': '摘掉归位记账键（此前它在拒绝我们自己的结果）',
    'engine.skeleton 接线': '提示词附带本地空骨架 + assemble 覆盖结构位',
}

#: 保留原始模型产物的字段——**只要文件里有这些，它就含 raw 证据**。
RAW_MARKERS = ('first_result', 'returned', 'raw', 'response', 'validated', 'text')

VERSION_STAMP = re.compile(r'(git|commit|sha|code_version|algorithm_version|built_at)', re.I)


def classify(path: Path) -> dict:
    raw_hits, has_stamp = [], False
    size = path.stat().st_size
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except Exception:
        return {'kind': 'unreadable', 'bytes': size}
    blob = path.read_text(encoding='utf-8')[:4000]
    has_stamp = bool(VERSION_STAMP.search(blob))
    if isinstance(data, dict):
        for key in data:
            if key in RAW_MARKERS:
                raw_hits.append(key)
        # fill-live 的结构：stage / attempts / first_result
        if 'first_result' in data:
            raw_hits.append('first_result')
    return {'kind': 'raw' if raw_hits else 'derived',
            'bytes': size, 'raw_fields': raw_hits, 'has_version_stamp': has_stamp}


def main() -> int:
    rows = []
    for path in sorted(EVAL.glob('*.json')):
        info = classify(path)
        rows.append((path.name, info))

    lines = []
    lines.append('留档审计：app/fusion/evaluations/*.json 共 %d 份' % len(rows))
    lines.append('')
    lines.append('%-42s %-9s %9s %-6s %s'
                 % ('文件', '类别', '字节', '有版本', '含 raw 字段'))
    lines.append('-' * 110)
    for name, info in rows:
        lines.append('%-42s %-9s %9d %-6s %s'
                     % (name[:42], info['kind'], info['bytes'],
                        '是' if info.get('has_version_stamp') else '否',
                        ','.join(info.get('raw_fields') or []) or '-'))

    raw = [n for n, i in rows if i['kind'] == 'raw']
    derived = [n for n, i in rows if i['kind'] == 'derived']
    unstamped = [n for n, i in rows if not i.get('has_version_stamp')]

    lines.append('')
    lines.append('含模型原话的 raw 证据（**不过期**）：%d 份' % len(raw))
    lines.append('  → %s' % '、'.join(raw) if raw else '  （无）')
    lines.append('')
    lines.append('派生指标（**随算法变，必须标取代关系**）：%d 份' % len(derived))
    lines.append('  → %s' % '、'.join(derived) if derived else '  （无）')
    lines.append('')
    lines.append('**没有记录代码版本的留档：%d / %d 份**' % (len(unstamped), len(rows)))
    lines.append('  这是最要紧的一条：算法一天改了六轮，留档却不知道自己量的是哪一版。')
    lines.append('')
    lines.append('今天被改动的组件（凡是度量过它们的派生指标都受影响）：')
    for k, v in CHANGED_TODAY.items():
        lines.append('  · %-42s %s' % (k, v))

    (ROOT / 'app' / 'fusion' / 'evaluations' / 'EVIDENCE-AUDIT.txt').write_text(
        '\n'.join(lines), encoding='utf-8')
    print('\n'.join(lines[:8]))
    print('…')
    print('完整审计 → evaluations/EVIDENCE-AUDIT.txt')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
