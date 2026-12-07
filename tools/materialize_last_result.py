"""从服务端 last_result 物化 MiniMax-M3.1-Flash 那一轮的碰撞结果。

背景（2026-10-21）：桌面 UI 那轮的碰撞**其实成功了**，是驱动脚本自己 1500 秒
等超时放弃的（服务端 running 已释放、last_result 已落盘）。物化路由用的是
last_result，所以可以接着物化，不必重跑 25 分钟的碰撞。

    python tools/materialize_last_result.py <port> <model> <endpoint> <key_file>

只报状态与产物，不打印 key。
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 4187
MODEL = sys.argv[2] if len(sys.argv) > 2 else 'MiniMax-M3.1-Flash'
ENDPOINT = sys.argv[3] if len(sys.argv) > 3 else 'https://api.minimaxi.com/v1/chat/completions'
KEYFILE = sys.argv[4] if len(sys.argv) > 4 else 'api-key-minimax'
BASE = 'http://127.0.0.1:%d' % PORT

KEY = (Path(os.environ['LOCALAPPDATA']) / 'flashpoint' / KEYFILE).read_text(
    encoding='utf-8-sig').strip()
TOK = json.load(urllib.request.urlopen(BASE + '/api/session', timeout=20))['token']


def post(route, body, timeout=120):
    req = urllib.request.Request(
        BASE + '/api/' + route,
        data=json.dumps(body, ensure_ascii=False).encode('utf-8'),
        method='POST',
        headers={'Content-Type': 'application/json', 'X-Spark-Token': TOK})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode('utf-8'))
    except urllib.error.HTTPError as e:
        return {'__http': e.code, 'error': e.read().decode('utf-8', 'replace')[:300]}
    except Exception as e:
        return {'error': '%s: %s' % (type(e).__name__, str(e)[:200])}


# ① 拿当前 packet 的 sha（物化路由要先过材料快照这一关）
inv = post('inventory', {'a': str(Path(os.environ['LOCALAPPDATA']) / 'flashpoint' / 'skillhub-packs' / 'libai'),
                         'b': str(Path(os.environ['LOCALAPPDATA']) / 'flashpoint' / 'skillhub-packs' / 'dev-expert'),
                         'goal': '把代码去 AI 味和根因调试硬闭环合成一个工程助手',
                         'auto_select': True, 'lean_budget': 30000, 'max_context_chars': 400000})
sha = inv.get('packet_sha256')
print('packet_sha256 =', sha, flush=True)
if not sha:
    print('inventory 失败：', str(inv)[:300])
    raise SystemExit(1)

# ② 试各朝向：哪个候选存在就物化哪个
job_id = None
for orientation in ('A', 'B', 'C'):
    r = post('materialize', {'packet_sha256': sha, 'endpoint': ENDPOINT, 'model': MODEL,
                             'api_key': KEY, 'orientation': orientation})
    if r.get('id'):
        job_id = r['id']
        print('物化朝向 = %s · job = %s' % (orientation, job_id), flush=True)
        break
    print('  朝向 %s：%s' % (orientation, str(r.get('error'))[:150]), flush=True)

if not job_id:
    print('没有任何朝向可物化 → last_result 为空或候选不在其中')
    raise SystemExit(2)

# ③ 轮询
t0 = time.time()
while time.time() - t0 < 2400:
    j = post('job', {'id': job_id})
    st = j.get('status')
    if st != 'running':
        print('状态 = %s（%.0fs）' % (st, time.time() - t0), flush=True)
        print('error =', str(j.get('error'))[:800], flush=True)
        rep = j.get('result') or {}
        print('report keys =', list(rep)[:14], flush=True)
        checks = rep.get('selftest') or rep.get('checks') or []
        if isinstance(checks, list):
            ok = sum(1 for c in checks if (c.get('ok') if isinstance(c, dict) else False))
            print('逐项自检 = %d/%d' % (ok, len(checks)), flush=True)
            for c in checks:
                if isinstance(c, dict):
                    print('   %s %s' % ('PASS' if c.get('ok') else 'FAIL', str(c.get('name'))[:70]), flush=True)
        for k in ('orientation', 'title', 'runnable', 'value_verified', 'repair_rounds',
                  'artifacts', 'files', 'output_dir'):
            if k in rep:
                print('%s = %s' % (k, str(rep[k])[:400]), flush=True)
        print('--- 完整 report ---', flush=True)
        print(json.dumps(rep, ensure_ascii=False, indent=2)[:4000], flush=True)
        break
    time.sleep(10)
    if int(time.time() - t0) % 60 < 11:
        print('  ... %ds' % int(time.time() - t0), flush=True)
else:
    print('超时')
