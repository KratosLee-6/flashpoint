"""把 tools/ 下所有读密钥的地方统一改成走 `_key.load_key()`。

    python tools/_migrate-key.py

## 为什么要改

机主的 key 在**用户级环境变量**里，但实测子进程读不到（见 tools/_key.py 顶部实测）。
统一走 `load_key()` 之后，环境变量仍然优先，文件作为第二条路兜底。

**只改读法，不改任何别的行为**：仍然不打印 key、仍然不在命令行传 key。
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')
TOOLS = Path(__file__).resolve().parent

#: (原样, 替换成)
PAIRS = [
    ("key = os.environ.get('FLASHPOINT_API_KEY', '')", "key = load_key()"),
    ("KEY = os.environ['FLASHPOINT_API_KEY']", "KEY = load_key()"),
    ("API_KEY = os.environ.get('FLASHPOINT_API_KEY', '')", "API_KEY = load_key()"),
    ("key = os.environ['FLASHPOINT_API_KEY']", "key = load_key()"),
    # 行内用法：只替换取值那一段，调用点形状不变
    ("os.environ['FLASHPOINT_API_KEY']", "load_key()"),
]

#: 有些工具不 import pathlib；给它们一条插入锚点
ALT_IMPORT = re.compile(r"^import os$", re.M)

IMPORT_AFTER = re.compile(
    r"^(?:import os|import sys|from pathlib import Path)", re.M)


def needs(path: Path) -> bool:
    t = path.read_text(encoding='utf-8')
    return any(a in t for a, _ in PAIRS)


def patch(path: Path) -> bool:
    t = orig = path.read_text(encoding='utf-8')
    for a, b in PAIRS:
        t = t.replace(a, b)
    if t == orig:
        return False
    # 在 "from pathlib import Path" 之后插入同目录导入；没有就退到 "import os"
    if 'from _key import load_key' not in t:
        anchor = re.search(r'^from pathlib import Path$', t, re.M)
        tail = "\nsys.path.insert(0, str(Path(__file__).resolve().parent))  # 同目录的 _key"
        if anchor:
            t = t[:anchor.end()] + tail + "\nfrom _key import load_key" + t[anchor.end():]
        else:
            alt = ALT_IMPORT.search(t)
            if not alt:
                print('  !! %s：找不到导入锚点，跳过' % path.name)
                return False
            if 'from pathlib import Path' not in t:
                t = t[:alt.end()] + "\nfrom pathlib import Path" + t[alt.end():]
            t = t[:alt.end()] + tail + "\nfrom _key import load_key" + t[alt.end():]
    path.write_text(t, encoding='utf-8')
    return True


def main() -> int:
    changed = []
    for p in sorted(TOOLS.glob('*.py*')):
        if p.name.startswith('_migrate-key') or not needs(p):
            continue
        if patch(p):
            changed.append(p.name)
    print('已改 %d 个工具：%s' % (len(changed), ', '.join(changed) or '（无）'))
    if not changed:
        return 0
    # 每个改过的都得能编译——不静默放过
    bad = []
    for name in changed:
        r = subprocess.run([sys.executable, '-m', 'py_compile', str(TOOLS / name)],
                           capture_output=True, text=True)
        if r.returncode != 0:
            bad.append((name, r.stderr.strip().splitlines()[-1:]))
    if bad:
        print('编译失败：')
        for name, err in bad:
            print('  %s  %s' % (name, err))
        return 1
    print('全部通过语法编译')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
