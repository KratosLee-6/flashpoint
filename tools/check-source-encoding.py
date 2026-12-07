#!/usr/bin/env python3
"""源码与文档里不得有 U+FFFD——它是**内容已经损坏**的信号，不是排版问题。

    python tools/check-source-encoding.py

## 为什么需要它（2026-10-02 当场抓到 14 个文件）

我在这台 Windows 上一直用 PowerShell 写文件。它写 UTF-8 的行为不可靠：
`Out-File` / `Set-Content -Encoding UTF8` 在 5.1 上会写 BOM，
而某些重定向路径会把非 GBK 字符**直接替换成 U+FFFD 还不报错**。
结果是仓库里 14 个文件带着坏字入库，**其中包括给用户看的厂商目录文案**。

## 为什么这个坑特别阴

1. **不报错。** 文件照样是合法 UTF-8，Python / Node 读得进去，测试全绿。
2. **坏掉的常常正是解释性文字**——注释、断言消息、文档句子。
   逻辑一行没动，所以「测试通过」和「代码是对的」两件事都成立。
3. **用户看得见。** `providers.py` 的厂商目录 note 是直接渲染到界面上的，
   坏字就摆在人家面前。

## 守卫做什么

扫源码与文档，任何一行含 `U+FFFD` 就退出码非零并指出 `文件:行号`。

**唯一豁免：`app/.fusion-runs/`**——那是**模型原始产出的留档**。
2026-09-25 那批里模型自己的输出就是退化的（`$限$`、`树!树!树`），
改它等于篡改实验证据。所以那里**保持原样、且不算通过也不算失败**：
证据要如实留着，坏字是证据的一部分。
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

#: 只扫「我们自己写」的东西。别人的产物、构建产物、依赖一律不看。
SUFFIXES = {'.py', '.js', '.cjs', '.mjs', '.ts', '.md', '.html', '.json', '.txt'}
SKIP_DIRS = {'.git', 'node_modules', '.venv', 'venv', 'target', '__pycache__',
             'dist', 'build', '.pytest_cache'}

#: 模型原始产出的留档。这些文件记录的是**当时模型真的写了什么**，
#: 里面出现坏字/退化文本是证据，不是我们的 bug——改它就是篡改证据。
EXEMPT_PREFIXES = ('app/.fusion-runs/',)


def scan() -> list[tuple[str, int]]:
    bad: list[tuple[str, int]] = []
    for path in sorted(ROOT.rglob('*')):
        if not path.is_file() or path.suffix.lower() not in SUFFIXES:
            continue
        rel = path.relative_to(ROOT).as_posix()
        if any(part in SKIP_DIRS for part in path.relative_to(ROOT).parts):
            continue
        if rel.startswith(EXEMPT_PREFIXES):
            continue
        try:
            text = path.read_text(encoding='utf-8')
        except (UnicodeDecodeError, OSError):
            # 根本不是合法 UTF-8——比出现 U+FFFD 更糟，一并报出来。
            bad.append((rel, 0))
            continue
        for lineno, line in enumerate(text.splitlines(), 1):
            if '\ufffd' in line:
                bad.append((rel, lineno))
    return bad


def main() -> int:
    bad = scan()
    if not bad:
        print('✅ 源码与文档里没有 U+FFFD。')
        print(f'   （已豁免 {"/".join(EXEMPT_PREFIXES)}：模型原始产出，按证据保留原样。）')
        return 0

    print(f'❌ {len(bad)} 行含 U+FFFD——内容已经损坏，不是排版问题：')
    for rel, lineno in bad:
        where = f'{rel}:{lineno}' if lineno else f'{rel}（整份文件不是合法 UTF-8）'
        print(f'   · {where}')
    print()
    print('   典型成因：PowerShell 的 `Out-File` / `Set-Content -Encoding UTF8`')
    print('   在 5.1 上写 BOM，某些重定向路径还会把非 GBK 字符静默替换成 U+FFFD。')
    print('   写文件请用 `write` 工具或 `[System.IO.File]::WriteAllText` + `UTF8Encoding($false)`。')
    print()
    print('   `app/.fusion-runs/` 下的模型原始产出**不要改**——那是实验证据。')
    return 1


if __name__ == '__main__':
    raise SystemExit(main())
