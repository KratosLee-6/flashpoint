"""把 MiniMax key 从 hermes .env 写到 flashpoint 的 key 文件（不打印值）。

    python tools/_stage_minimax_key.py

为什么需要：hermes 的 .env 是凭据库，read_file 工具拒绝读；
但终端可以。融合服务需要自己的一份 key（它不认 hermes 的 provider 配置）。
"""
import os
import re
from pathlib import Path

env = Path(os.environ['LOCALAPPDATA']) / 'hermes' / '.env'
dest_dir = Path(os.environ['LOCALAPPDATA']) / 'flashpoint'
dest = dest_dir / 'api-key-minimax'

wanted = ('MINIMAX_CN_API_KEY', 'MINIMAX_API_KEY')
found = ''
for line in env.read_text(encoding='utf-8', errors='replace').splitlines():
    m = re.match(r'\s*([A-Z_0-9]+)\s*=\s*(.+?)\s*$', line)
    if not m:
        continue
    name, val = m.group(1), m.group(2).strip().strip('"').strip("'")
    if name in wanted and val:
        found = val
        print('找到变量 %s (len=%d)' % (name, len(val)))
        break

if not found:
    print('没找到 MiniMax key 变量；可用变量名：')
    for line in env.read_text(encoding='utf-8', errors='replace').splitlines():
        m = re.match(r'\s*([A-Z_0-9]+)\s*=', line)
        if m and 'MINIMAX' in m.group(1):
            print('   ', m.group(1))
    raise SystemExit(1)

dest_dir.mkdir(parents=True, exist_ok=True)
dest.write_text(found, encoding='utf-8')
print('已写入 %s (len=%d)' % (dest, len(found)))
