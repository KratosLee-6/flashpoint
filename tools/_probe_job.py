"""查服务端 job 状态：UI 那次发送到底有没有到服务端。"""
import json
import sys
import time
import urllib.request
from pathlib import Path
import os

base = 'http://127.0.0.1:%d' % int(sys.argv[1]) if False else 'http://127.0.0.1:4185'
tok = json.load(urllib.request.urlopen(base + '/api/session', timeout=20))['token']
job_id = sys.argv[1] if len(sys.argv) > 1 else ''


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
        return {'err': str(e)[:200]}


if not job_id:
    print('用法：python _probe_job.py <job_id>')
    raise SystemExit(1)

t0 = time.time()
while time.time() - t0 < 900:
    j = post('job', {'id': job_id})
    st = j.get('status')
    if st != 'running':
        print('状态 =', st, '耗时 %.0fs' % (time.time() - t0))
        print('error =', str(j.get('error'))[:400])
        res = j.get('result') or {}
        cands = ((res.get('result') or {}).get('candidates') or [])
        print('候选数 =', len(cands))
        for c in cands:
            print('  [%s] %s' % (c.get('orientation'), (c.get('title') or '')[:60]))
            print('     机制: %s' % (c.get('new_mechanism') or '')[:160])
        print('value_verified =', res.get('value_verified'))
        break
    time.sleep(10)
    if int(time.time() - t0) % 60 < 11:
        print('  ... %ds' % int(time.time() - t0))
else:
    print('超时仍未完成')
