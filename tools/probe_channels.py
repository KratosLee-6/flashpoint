"""探测各模型通道是否可用（只报状态与长度，绝不打印 key）。

用法：python tools/probe_channels.py
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from _key import load_key  # noqa: E402

DS_KEY = os.environ.get('DEEPSEEK_API_KEY', '').strip()
if not DS_KEY:
    # 从 hermes .env 兜底读
    envf = Path(os.environ.get('LOCALAPPDATA', '')) / 'hermes' / '.env'
    try:
        for line in envf.read_text(encoding='utf-8', errors='replace').splitlines():
            if line.startswith('DEEPSEEK_API_KEY='):
                DS_KEY = line.split('=', 1)[1].strip().strip('"').strip("'")
                break
    except OSError:
        pass

CHANNELS = [
    ('deepseek-chat', 'https://api.deepseek.com/chat/completions', DS_KEY),
    ('deepseek-v4-pro', 'https://api.deepseek.com/chat/completions', DS_KEY),
    ('glm-4.5-air', 'https://open.bigmodel.cn/api/paas/v4/chat/completions', load_key()),
]


def probe(name, url, key):
    if not key:
        return (name, 'NO_KEY', 0, 0)
    body = json.dumps({
        'model': name,
        'messages': [{'role': 'user', 'content': '回复两个字：可用'}],
        'max_tokens': 64,
        'temperature': 0,
    }).encode('utf-8')
    req = urllib.request.Request(url, data=body, method='POST', headers={
        'Content-Type': 'application/json',
        'Authorization': 'Bearer ' + key,
    })
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            d = json.loads(r.read().decode('utf-8', errors='replace'))
            ch = d.get('choices') or [{}]
            msg = (ch[0].get('message') or {}).get('content') or ''
            return (name, 'OK', len(msg), msg[:40].replace('\n', ' '))
    except urllib.error.HTTPError as e:
        detail = e.read().decode('utf-8', errors='replace')[:120]
        return (name, f'HTTP_{e.code}', 0, detail)
    except Exception as e:
        return (name, type(e).__name__, 0, str(e)[:120])


if __name__ == '__main__':
    for name, url, key in CHANNELS:
        n, st, ln, info = probe(name, url, key)
        print(f'{n:20s} {st:14s} len={ln:5d}  {info}')
