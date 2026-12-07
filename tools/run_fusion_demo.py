"""跑一次完整的「两 Skill 碰撞出新 Skill」流程，打印每一步的读数。

    python tools/run_fusion_demo.py [--port 4180] [--arm libai+dev-expert]

不依赖浏览器——直接调本机服务的 HTTP API。每一环都打印可核验的读数。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')
ROOT = Path(__file__).resolve().parents[1]

PACKS = Path(os.environ.get('LOCALAPPDATA', '')) / 'flashpoint' / 'skillhub-packs'
WORKSPACE = ROOT / 'skillhub-skill'

PAIRS = {
    'libai+dev-expert': (
        str(PACKS / 'libai'), str(PACKS / 'dev-expert'),
        '把「代码去 AI 味」和「根因调试硬闭环」合成一个工程助手：'
        '读入生硬的生成代码，先去 AI 味让它读起来像人写的，'
        '再按根因调试流程定位真因并给出修复'),
    'libai+anti-cheat': (
        str(PACKS / 'libai'), str(WORKSPACE / 'anti-cheat-scoring'),
        '把「中文去 AI 味改写」和「信号防刷分级」合成一个内容质量助手：'
        '既把文本改得像人写的，又保证改写行为本身不刷分——'
        '作者自改记 0 分、重复改写边际递减、权重来源如实标注'),
}


def call(base, route, body, token, timeout=900):
    req = urllib.request.Request(
        base + '/api/' + route,
        data=json.dumps(body, ensure_ascii=False).encode('utf-8'),
        method='POST',
        headers={'Content-Type': 'application/json', 'X-Spark-Token': token})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode('utf-8'))


def get(base, route, token, timeout=120):
    req = urllib.request.Request(base + '/api/' + route,
                                 headers={'X-Spark-Token': token})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode('utf-8'))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--port', type=int, default=4180)
    ap.add_argument('--pair', default='libai+dev-expert', choices=list(PAIRS))
    ap.add_argument('--budget', type=int, default=30000)
    ap.add_argument('--endpoint', default='https://api.deepseek.com/v1/chat/completions')
    ap.add_argument('--model', default='deepseek-v4-pro')
    ap.add_argument('--thinking', default='')
    args = ap.parse_args()

    base = 'http://127.0.0.1:%d' % args.port
    token = get(base, 'session', '')['token']
    a, b, goal = PAIRS[args.pair]
    print('═══ 阶段 1 · 材料准备（选两个母包 + 精简选择）═══')
    print('A =', a)
    print('B =', b)
    print('目标 =', goal)

    t0 = time.time()
    inv = call(base, 'inventory', {
        'a': a, 'b': b, 'goal': goal,
        'auto_select': True, 'lean_budget': args.budget}, token)
    print('  packet_sha256 =', inv['packet_sha256'][:16])
    print('  耗时 %.1fs' % (time.time() - t0))
    print('  规则方向 status =', (inv.get('rule_directions') or {}).get('status'))
    for side in ('A', 'B'):
        sel = inv.get('selection', {}).get(side) or inv.get('selection')
        if isinstance(sel, dict):
            print('  %s 选中文件数 = %s' % (side, len(sel.get('files') or [])))
    print('  request_characters =', inv.get('request_characters'))

    print()
    print('═══ 阶段 2 · 碰撞（模型出融合方案）═══')
    body = {'endpoint': args.endpoint, 'model': args.model, 'api_key': '',
            'thinking': args.thinking or None}
    key_file = Path(os.environ['LOCALAPPDATA']) / 'flashpoint' / 'api-key-deepseek'
    if key_file.is_file():
        body['api_key'] = key_file.read_text(encoding='utf-8-sig').strip()
    print('  端点 =', args.endpoint)
    print('  模型 =', args.model)
    t0 = time.time()
    ack = call(base, 'run', body, token)
    job_id = ack['id']
    print('  job =', job_id)
    while True:
        time.sleep(5)
        job = get(base, 'job', token, timeout=60) if False else None
        req = urllib.request.Request(base + '/api/job', method='POST',
                                     data=json.dumps({'id': job_id}).encode('utf-8'),
                                     headers={'Content-Type': 'application/json',
                                              'X-Spark-Token': token})
        with urllib.request.urlopen(req, timeout=60) as r:
            job = json.loads(r.read().decode('utf-8'))
        if job.get('status') != 'running':
            break
        print('  ... 仍在跑 %.0fs' % (time.time() - t0))
    print('  状态 =', job.get('status'), '耗时 %.0fs' % (time.time() - t0))
    if job.get('error'):
        print('  错误 =', job['error'][:400])
        return 1
    result = job.get('result') or {}
    cands = (result.get('result') or {}).get('candidates') or []
    print('  候选数 =', len(cands))
    for c in cands:
        print('   - [%s] %s' % (c.get('orientation'), (c.get('title') or '')[:70]))
        print('     new_mechanism =', (c.get('new_mechanism') or '')[:200])
    out = ROOT / 'Temp' / ('fusion-result-%s.json' % args.pair.replace('+', '-'))
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print('  结果落盘 =', out)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
