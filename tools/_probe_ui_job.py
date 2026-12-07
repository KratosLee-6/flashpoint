"""取 UI 那个失败 job 的真实 error。

job id 存在浏览器 localStorage（rememberJob），所以用 playwright 打开页面读出来，
再问服务端 job 路由拿 error 原文。
"""
import json
import os
import sys
import urllib.request
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')
from playwright.sync_api import sync_playwright

port = int(sys.argv[1]) if len(sys.argv) > 1 else 4185
base = 'http://127.0.0.1:%d' % port
tok = json.load(urllib.request.urlopen(base + '/api/session', timeout=20))['token']


def post(route, body, timeout=60):
    req = urllib.request.Request(
        base + '/api/' + route,
        data=json.dumps(body, ensure_ascii=False).encode('utf-8'),
        method='POST',
        headers={'Content-Type': 'application/json', 'X-Spark-Token': tok})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode('utf-8'))
    except Exception as e:
        return {'err': str(e)[:300]}


with sync_playwright() as pw:
    br = pw.chromium.launch(headless=True, args=['--disable-gpu', '--no-sandbox'])
    pg = br.new_context().new_page()
    pg.goto(base + '/app/', wait_until='domcontentloaded', timeout=60000)
    pg.wait_for_timeout(2500)
    keys = pg.evaluate("""() => Object.keys(localStorage)""")
    print('localStorage keys =', keys, flush=True)
    job = pg.evaluate("""() => {
        for (const k of Object.keys(localStorage)) {
            const v = localStorage.getItem(k) || '';
            if (/^[0-9a-f]{16,}$/.test(v)) return v;
            const m = v.match(/([0-9a-f]{16,})/);
            if (m) return m[1];
        }
        return ''; }""")
    print('job id =', job, flush=True)
    br.close()

if not job:
    print('没找到 job id')
    raise SystemExit(1)

j = post('job', {'id': job})
print('status =', j.get('status'))
print('error  =', str(j.get('error'))[:1500])
print('split_probe =', json.dumps(j.get('split_probe'), ensure_ascii=False)[:400])
res = j.get('result') or {}
print('result keys =', list(res)[:12] if isinstance(res, dict) else type(res))
