"""产品化端到端实跑（2026-11-07）：碰撞算法装进项目——全走产品 HTTP 链路。

    FLASHPOINT_ENDPOINT=https://api.deepseek.com/v1/chat/completions \
    FLASHPOINT_MODEL=deepseek-v4-pro FLASHPOINT_KEY_FILE=%LOCALAPPDATA%\\flashpoint\\api-key-deepseek \
    python app/fusion/evaluations/product-e2e.py --tag 20261107 \
        --a <母包A> --b <母包B> --goal "面向文本润色交付场景的防刷与审计"

流程（每步都是产品代码路径，不经任何实验 runner）：

    GET  /api/session            取会话令牌
    POST /api/inventory          真实母包只读快照 + auto_select 快速碰撞（自动选择）
    POST /api/run                真实模型碰撞（synthesize 全链，契约验收）
    POST /api/job                轮询至完成
    POST /api/materialize        C 向候选 → 可运行包体 + selftest（+修复回路）
    POST /api/deliverables/stage 登记为本地交付物三件套
    GET  /api/deliverables       核对已出现在交付物库

零密钥打印；留档写 evaluations/product-e2e-<tag>/。
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.request
from pathlib import Path

from urllib import error as urlerror

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tools'))

import os as _os
from _key import load_key                                   # noqa: E402
from app.fusion.server import make_server                   # noqa: E402

ENDPOINT = _os.environ.get('FLASHPOINT_ENDPOINT', '')
MODEL = _os.environ.get('FLASHPOINT_MODEL', '')
TIMEOUT = int(_os.environ.get('FLASHPOINT_TIMEOUT', '600'))


class ProductClient:
    def __init__(self):
        self.server = make_server(0)
        import threading
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.origin = 'http://127.0.0.1:%d' % self.server.server_port
        status, session = self.call('session', None, method='GET', token='')
        assert status == 200, session
        self.token = session['token']
        print('session ok @', self.origin, flush=True)

    def call(self, route, body, method=None, token=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.origin + '/api/' + route, data=data,
                                     method=method or ('POST' if data is not None else 'GET'),
                                     headers={'Content-Type': 'application/json',
                                              'X-Spark-Token': self.token if token is None else token,
                                              'Origin': self.origin})
        try:
            with urllib.request.urlopen(req, timeout=60) as response:
                return response.status, json.load(response)
        except urlerror.HTTPError as exc:
            return exc.code, json.load(exc)

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()


def poll(client, job, *, deadline, label):
    while True:
        status, view = client.call('job', {'id': job['id']})
        if status != 200:
            raise SystemExit('job 轮询失败：%s %s' % (status, view))
        if view['status'] != 'running':
            print('%s 结束：%s' % (label, view['status']), flush=True)
            return view
        if time.time() > deadline:
            client.call('cancel', {'id': job['id']})
            raise SystemExit('%s 超过 %ds 上限，已请求取消' % (label, deadline - job.get('t0', 0)))
        time.sleep(5)


def main() -> int:
    sys.stdout.reconfigure(encoding='utf-8')
    ap = argparse.ArgumentParser(description='产品化端到端实跑（碰撞→物化→交付）')
    ap.add_argument('--tag', required=True)
    ap.add_argument('--a', required=True)
    ap.add_argument('--b', required=True)
    ap.add_argument('--goal', default='面向文本润色交付场景的防刷与审计能力')
    ap.add_argument('--orientation', default='C')
    ap.add_argument('--budget', type=int, default=30000)
    args = ap.parse_args()

    if not ENDPOINT or not MODEL:
        print('拒绝：需要 FLASHPOINT_ENDPOINT / FLASHPOINT_MODEL')
        return 1
    key = load_key()
    if not key:
        print('缺少密钥：FLASHPOINT_API_KEY / FLASHPOINT_KEY_FILE')
        return 1
    outdir = HERE / ('product-e2e-%s' % args.tag)
    if outdir.exists():
        print('拒绝：%s 已存在。换 --tag。' % outdir)
        return 1
    outdir.mkdir(parents=True)
    transcript = {'when': time.strftime('%Y-%m-%d %H:%M:%S'),
                  'endpoint': ENDPOINT, 'model': MODEL,
                  'a': args.a, 'b': args.b, 'goal': args.goal,
                  'orientation': args.orientation, 'steps': []}

    def step(name, payload):
        transcript['steps'].append({'step': name, 'payload': payload})
        (outdir / 'transcript.json').write_text(
            json.dumps(transcript, ensure_ascii=False, indent=2), encoding='utf-8')

    client = ProductClient()
    try:
        # 1) 真实母包只读快照 + auto_select 快速碰撞
        status, report = client.call('inventory', {
            'a': args.a, 'b': args.b, 'goal': args.goal,
            'auto_select': True, 'lean_budget': args.budget})
        if status != 200:
            raise SystemExit('inventory 失败：%s' % report)
        packet_sha = report['inventory_sha256']
        print('inventory ok：packet %s…（请求 %d 字符）'
              % (packet_sha[:12], report.get('request_characters', -1)), flush=True)
        step('inventory', {'inventory_sha256': packet_sha,
                           'request_characters': report.get('request_characters')})

        # 2) 真实模型碰撞（synthesize 全链 + 契约验收）
        status, job = client.call('run', {'packet_sha256': packet_sha,
                                          'endpoint': ENDPOINT, 'model': MODEL,
                                          'api_key': key, 'thinking': 'disabled'})
        if status != 200:
            raise SystemExit('run 启动失败：%s' % job)
        print('碰撞已启动 %s…' % job['id'], flush=True)
        t0 = time.time()
        job['t0'] = t0
        done = poll(client, job, deadline=t0 + TIMEOUT + 120, label='碰撞')
        if done['status'] != 'completed':
            step('run', {'status': done['status'], 'error': done.get('error')})
            raise SystemExit('碰撞未完成：%s' % (done.get('error') or done['status']))
        result = done['result']
        candidates = result['result']['candidates']
        titles = {c['orientation']: c['title'] for c in candidates}
        print('碰撞完成：', titles, flush=True)
        (outdir / 'result.json').write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
        step('run', {'elapsed': round(time.time() - t0, 1),
                     'split_probe': result.get('split_probe'),
                     'candidates': titles})

        # 3) C 向候选物化（产品物化链：生成→补齐→selftest→修复回路）
        status, job = client.call('materialize', {
            'packet_sha256': packet_sha, 'orientation': args.orientation,
            'endpoint': ENDPOINT, 'model': MODEL, 'api_key': key, 'thinking': 'disabled'})
        if status != 200:
            raise SystemExit('materialize 启动失败：%s' % job)
        print('物化已启动 %s…' % job['id'], flush=True)
        t0 = time.time()
        job['t0'] = t0
        done = poll(client, job, deadline=t0 + TIMEOUT + 120, label='物化')
        report_m = done.get('result') or {}
        step('materialize', {'status': done['status'], 'error': done.get('error'),
                             'runnable': report_m.get('runnable'),
                             'integrity_ok': report_m.get('integrity_ok'),
                             'selftest_exit': (report_m.get('selftest') or {}).get('exit_code'),
                             'files': report_m.get('files')})
        if done['status'] != 'completed':
            raise SystemExit('物化未完成：%s' % (done.get('error') or done['status']))
        print('物化完成：runnable=%s selftest_exit=%s files=%s'
              % (report_m.get('runnable'), (report_m.get('selftest') or {}).get('exit_code'),
                 list((report_m.get('files') or {}).keys())), flush=True)

        # 4) 登记为本地交付物
        status, staged = client.call('deliverables/stage', {'orientation': args.orientation})
        if status != 200:
            raise SystemExit('交付登记失败：%s' % staged)
        print('已登记交付物：', staged, flush=True)
        step('stage', staged)
        status, listed = client.call('deliverables', {})
        ids = [d['id'] for d in listed.get('deliverables', [])]
        print('交付物库：', ids, flush=True)
        step('deliverables_list', ids)
        assert staged['id'] in ids, '登记后未出现在交付物列表'
        print('端到端完成：碰撞 → 方案 → 可运行包 → 交付物（全产品链路）', flush=True)
        return 0
    finally:
        client.close()


if __name__ == '__main__':
    raise SystemExit(main())
