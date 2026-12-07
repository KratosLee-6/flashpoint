"""测 MiniMax-M3.1-Flash 的三种 thinking 配置：哪种快、哪种能拿到完整正文。

不打印 key，不打印正文内容，只报长度和耗时。
"""
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

KEY = (Path(os.environ['LOCALAPPDATA']) / 'flashpoint' / 'api-key-minimax').read_text(
    encoding='utf-8-sig').strip()
EP = 'https://api.minimaxi.com/v1/chat/completions'


def probe(label, payload, timeout=180):
    body = json.dumps(payload).encode()
    req = urllib.request.Request(EP, data=body, method='POST', headers={
        'Content-Type': 'application/json', 'Authorization': 'Bearer ' + KEY})
    st = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            d = json.loads(r.read().decode('utf-8', 'replace'))
            ch = (d.get('choices') or [{}])[0]
            msg = ((ch.get('message') or {}).get('content')) or ''
            rc = (ch.get('message') or {}).get('reasoning_content') or ''
            u = d.get('usage') or {}
            print('%-20s OK %6.1fs content=%-5d reason=%-5d finish=%-8s tok=%s'
                  % (label, time.time() - st, len(msg), len(rc),
                     ch.get('finish_reason'), u.get('completion_tokens')), flush=True)
            return True
    except urllib.error.HTTPError as e:
        print('%-20s HTTP%d %s' % (label, e.code,
              e.read().decode('utf-8', 'replace')[:200]), flush=True)
    except Exception as e:
        print('%-20s %s %s' % (label, type(e).__name__, str(e)[:140]), flush=True)
    return False


BASE = {'model': 'MiniMax-M3.1-Flash',
        'messages': [{'role': 'user', 'content': '只回一个 JSON：{"ok":true}'}],
        'max_tokens': 512, 'temperature': 0}

probe('默认', dict(BASE))
probe('thinking=disabled', dict(BASE, thinking={'type': 'disabled'}))
probe('reasoning_split', dict(BASE, reasoning_split=True))
probe('max_tokens=16384', dict(BASE, max_tokens=16384))
