"""通用单次碰撞留档器（48 号文 V1 切片扩量用）。

    FLASHPOINT_ENDPOINT=https://api.deepseek.com/v1/chat/completions \
    FLASHPOINT_MODEL=deepseek-v4-pro FLASHPOINT_KEY_FILE=%LOCALAPPDATA%\flashpoint\api-key-deepseek \
    python tools/collide_once.py --a <母包A目录> --b <母包B目录> \
        --goal '<引导语>' --out <留档目录>

## 为什么需要它

- `product-e2e.py` 是全链验证（碰撞→物化→登记），V1 切片扩量只要碰撞产物
  （accepted 候选 + 双方证据），多跑一次物化纯浪费额度；
- `five_arm.py` 的 `--result` 需要一份 synthesize 全量结果 JSON，此前靠临时脚本
  产生、从未入库——本工具补上这个缺口，全程走产品 HTTP 路由（session →
  documents/inventory → context → run → job 轮询），与 e2e 同链路。

## 纪律

- 留档目录已存在即拒绝（换 --out，不覆盖）；
- 请求参数（endpoint/model/thinking/budget/时长/费用计数）原样写进 result；
- 失败如实留档，不重试到过。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
import urllib.request
from pathlib import Path
from urllib import error as urlerror

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _key import load_key                                    # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.fusion.server import make_server                    # noqa: E402

ENDPOINT = os.environ.get('FLASHPOINT_ENDPOINT', '')
MODEL = os.environ.get('FLASHPOINT_MODEL', '')
THINKING = os.environ.get('FLASHPOINT_THINKING', 'disabled') or None
TIMEOUT = int(os.environ.get('FLASHPOINT_TIMEOUT', '600'))
BUDGET = int(os.environ.get('FLASHPOINT_BUDGET', '30000'))


def main() -> int:
    global token
    ap = argparse.ArgumentParser(description='通用单次碰撞留档器（走产品路由）')
    ap.add_argument('--a', required=True, help='母包 A 目录')
    ap.add_argument('--b', required=True, help='母包 B 目录')
    ap.add_argument('--goal', required=True, help='碰撞引导语')
    ap.add_argument('--out', required=True, help='留档目录（须不存在）')
    ap.add_argument('--mounts', default='', help='可选资源挂载 JSON，如 {"B":[{"mount":"lib","path":"..."}]}')
    args = ap.parse_args()
    if not ENDPOINT or not MODEL:
        print('拒绝：需要 FLASHPOINT_ENDPOINT / FLASHPOINT_MODEL')
        return 1
    key = load_key()
    if not key:
        print('缺少密钥：FLASHPOINT_API_KEY / FLASHPOINT_KEY_FILE')
        return 1
    outdir = Path(args.out)
    if outdir.exists():
        print('拒绝：%s 已存在，换 --out' % outdir)
        return 1

    from app.fusion.server import Workspace
    ws = Workspace()
    server = make_server(0, ws)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    origin = 'http://127.0.0.1:%d' % server.server_port

    def call(route, body):
        req = urllib.request.Request(
            f'{origin}/api/{route}', method='POST', data=json.dumps(body).encode(),
            headers={'Content-Type': 'application/json', 'Origin': origin,
                     'X-Spark-Token': token})
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                return r.status, json.load(r)
        except urlerror.HTTPError as exc:
            return exc.code, json.loads(exc.read().decode('utf-8', 'replace') or '{}')

    with urllib.request.urlopen(f'{origin}/api/session', timeout=10) as r:
        token = json.load(r)['token']
    print('会话握手 ✓  端点 %s  模型 %s  thinking=%s' % (ENDPOINT, MODEL, THINKING), flush=True)

    t0 = time.time()
    status, inv = call('inventory', {'a': args.a, 'b': args.b, 'goal': args.goal,
                                     'auto_select': True, 'lean_budget': BUDGET,
                                     **({'mounts': json.loads(args.mounts)} if args.mounts else {})})
    if status != 200:
        print('[FAIL] inventory HTTP %s %s' % (status, inv))
        return 1
    print('inventory ✓ packet=%s（%.0fs）' % (inv['packet_sha256'][:12], time.time() - t0), flush=True)
    status, ctx = call('context', {'inventory_sha256': inv['inventory_sha256'],
                                   'selection': inv['context_selection']})
    if status != 200 or not ctx.get('budget_ok'):
        print('[FAIL] context HTTP %s budget_ok=%s' % (status, ctx.get('budget_ok')))
        return 1
    import hashlib
    request_id = hashlib.sha256(('collide-once' + args.out + str(t0)).encode()).hexdigest()[:32]
    status, sent = call('run', {'request_id': request_id, 'packet_sha256': ctx['packet_sha256'],
                                'endpoint': ENDPOINT, 'model': MODEL, 'api_key': key,
                                'thinking': THINKING})
    if status != 200:
        print('[FAIL] run HTTP %s %s' % (status, sent))
        return 1
    print('run 已启动 %s，轮询…' % sent['id'], flush=True)
    job = {'status': 'running'}
    while job.get('status') == 'running':
        time.sleep(5)
        _, job = call('job', {'id': sent['id']})
        print('  [%.0fs] %s' % (time.time() - t0, job.get('status')), flush=True)
    server.shutdown(); server.server_close()

    outdir.mkdir(parents=True)
    meta = {'a': args.a, 'b': args.b, 'goal': args.goal, 'endpoint': ENDPOINT,
            'model': MODEL, 'thinking': THINKING, 'budget': BUDGET,
            'packet_sha256': ctx['packet_sha256'], 'job': sent['id'],
            'elapsed_seconds': round(time.time() - t0, 1), 'when': time.strftime('%Y-%m-%d %H:%M:%S')}
    (outdir / 'transcript.json').write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding='utf-8')
    if job.get('status') == 'completed':
        result = job['result']
        (outdir / 'result.json').write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding='utf-8')
        cands = result.get('result', {}).get('candidates', [])
        print('碰撞完成（%.0fs）：status=%s，候选 %d 个' % (
            time.time() - t0, result.get('status'), len(cands)))
        for c in cands:
            print('  %s 向 [%s] %s' % (c.get('orientation'), c.get('disposition'), c.get('title')))
        return 0
    print('碰撞失败：' + str(job.get('error'))[:400])
    (outdir / 'failed.json').write_text(json.dumps(job, ensure_ascii=False, indent=1), encoding='utf-8')
    return 1


if __name__ == '__main__':
    raise SystemExit(main())
