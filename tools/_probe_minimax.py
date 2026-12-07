"""探测 MiniMax 通道：哪些模型 ID 可用、OpenAI 兼容端点是否通。

    python tools/_probe_minimax.py

只报状态与长度，绝不打印 key 或正文内容。
"""
import json
import os
import urllib.error
import urllib.request
from pathlib import Path

KEY = (Path(os.environ['LOCALAPPDATA']) / 'flashpoint' / 'api-key-minimax').read_text(
    encoding='utf-8-sig').strip()

ENDPOINTS = [
    'https://api.minimaxi.com/v1/chat/completions',
    'https://api.minimax.chat/v1/chat/completions',
]
MODELS = [
    'MiniMax-M3.1-Flash',
    'MiniMax-M3-Flash',
    'abab6.5s-chat',
    'MiniMax-M2.7',
    'MiniMax-M3',
]


def probe(endpoint, model, timeout=90):
    body = json.dumps({
        'model': model,
        'messages': [{'role': 'user', 'content': '回复两个字：可用'}],
        'max_tokens': 64,
        'temperature': 0,
    }).encode('utf-8')
    req = urllib.request.Request(endpoint, data=body, method='POST', headers={
        'Content-Type': 'application/json',
        'Authorization': 'Bearer ' + KEY,
    })
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            d = json.loads(r.read().decode('utf-8', 'replace'))
            ch = (d.get('choices') or [{}])[0]
            msg = ((ch.get('message') or {}).get('content')) or ''
            reason = ch.get('finish_reason')
            usage = d.get('usage') or {}
            return ('OK', len(msg), msg[:30].replace('\n', ' '),
                    'finish=%s' % reason, 'tok=%s' % (usage.get('completion_tokens'),))
    except urllib.error.HTTPError as e:
        raw = e.read().decode('utf-8', 'replace')[:180]
        return ('HTTP_%s' % e.code, 0, raw, '', '')
    except Exception as e:
        return (type(e).__name__, 0, str(e)[:150], '', '')


if __name__ == '__main__':
    for ep in ENDPOINTS:
        print('=== 端点 %s' % ep)
        for m in MODELS:
            st, ln, info, fr, tk = probe(ep, m)
            print('  %-22s %-12s len=%-5d %s %s' % (m, st, ln, fr, tk))
            if st == 'OK':
                print('       → %s' % info)
            elif st.startswith('HTTP_'):
                print('       → %s' % info)
        print()
