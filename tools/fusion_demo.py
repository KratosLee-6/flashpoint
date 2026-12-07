"""跑一次完整的「两 Skill 碰撞出新 Skill」流程，打印每一步的读数。

    python tools/fusion_demo.py [--port 4180] [--pair libai+dev-expert]

不依赖浏览器——直接调本机服务的 HTTP API。每一环都打印可核验的读数。
阶段：
  1 材料准备（选两个母包 → 精简选择 → 规则方向）
  2 碰撞（模型出 A/B/C 三个融合候选）
  3 物化（把候选变成可运行包体 → selftest → 失败定点修 → 重跑）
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


def _post(base, route, body, token, timeout=900):
    req = urllib.request.Request(
        base + '/api/' + route,
        data=json.dumps(body, ensure_ascii=False).encode('utf-8'),
        method='POST',
        headers={'Content-Type': 'application/json', 'X-Spark-Token': token})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode('utf-8'))
    except urllib.error.HTTPError as e:
        raw = e.read().decode('utf-8', 'replace')
        try:
            raw = json.loads(raw).get('error', raw)
        except Exception:
            pass
        raise SystemExit('【%s】HTTP %d: %s' % (route, e.code, raw))


def _session(base):
    with urllib.request.urlopen(base + '/api/session', timeout=30) as r:
        return json.loads(r.read().decode('utf-8'))['token']


def _wait_job(base, job_id, token, label, poll=5):
    t0 = time.time()
    while True:
        time.sleep(poll)
        job = _post(base, 'job', {'id': job_id}, token, timeout=60)
        if job.get('status') != 'running':
            break
        print('  ... %s 仍在跑 %.0fs' % (label, time.time() - t0), flush=True)
    print('  %s 状态 = %s · 耗时 %.0fs' % (label, job.get('status'), time.time() - t0))
    if job.get('error'):
        print('  错误 =', str(job['error'])[:500])
        raise SystemExit(1)
    return job


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--port', type=int, default=4180)
    ap.add_argument('--pair', default='libai+dev-expert', choices=list(PAIRS))
    ap.add_argument('--budget', type=int, default=30000)
    ap.add_argument('--ctx', type=int, default=400000,
                    help='context_limit_chars（UI 里的「预算」字段，默认 160000）')
    ap.add_argument('--endpoint', default='https://api.deepseek.com/v1/chat/completions')
    ap.add_argument('--model', default='deepseek-v4-pro')
    ap.add_argument('--orientation', default='C', choices=['A', 'B', 'C'])
    ap.add_argument('--skip-materialize', action='store_true')
    ap.add_argument('--key-file', default=None,
                    help='%%LOCALAPPDATA%%/flashpoint/ 下的 key 文件名'
                         '（api-key-deepseek / api-key-minimax …）')
    args = ap.parse_args()

    base = 'http://127.0.0.1:%d' % args.port
    token = _session(base)
    a, b, goal = PAIRS[args.pair]
    key_file = Path(os.environ['LOCALAPPDATA']) / 'flashpoint' / (
        args.key_file or 'api-key-deepseek')
    api_key = key_file.read_text(encoding='utf-8-sig').strip() if key_file.is_file() else ''

    print('═══ 阶段 1 · 材料准备 ═══')
    print('A =', a)
    print('B =', b)
    print('目标 =', goal)
    t0 = time.time()
    inv = _post(base, 'inventory', {
        'a': a, 'b': b, 'goal': goal,
        'auto_select': True, 'lean_budget': args.budget,
        'max_context_chars': args.ctx}, token)
    sha = inv['packet_sha256']
    print('  packet_sha256 =', sha[:16])
    print('  耗时 %.1fs · request_characters = %s' % (time.time() - t0, inv.get('request_characters')))
    print('  规则方向 =', (inv.get('rule_directions') or {}).get('status'))
    for side, obs in (inv.get('rule_directions') or {}).get('observations', {}).items():
        sigs = (obs.get('signals') or {})
        n = sum(len(v) for v in sigs.values() if isinstance(v, list))
        print('  %s 方向线索 = %d 条' % (side, n))

    print()
    print('═══ 阶段 2 · 碰撞（模型出融合候选）═══')
    print('  端点 =', args.endpoint)
    print('  模型 =', args.model)
    t0 = time.time()
    ack = _post(base, 'run', {'packet_sha256': sha, 'endpoint': args.endpoint,
                              'model': args.model, 'api_key': api_key}, token)
    job = _wait_job(base, ack['id'], token, '碰撞')
    result = job.get('result') or {}
    cands = (result.get('result') or {}).get('candidates') or []
    print('  候选数 =', len(cands))
    for c in cands:
        print('   ── [%s] %s' % (c.get('orientation'), (c.get('title') or '')[:80]))
        print('      new_mechanism =', (c.get('new_mechanism') or '')[:260])
        ev = (c.get('evaluation') or [{}])[0]
        print('      success_criterion =', (ev.get('success_criterion') or '')[:200])
        arts = [a2.get('path') for a2 in (c.get('artifacts') or [])]
        print('      产物 =', arts)
    out = ROOT / 'Temp' / ('fusion-result-%s.json' % args.pair.replace('+', '-'))
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print('  结果落盘 =', out)

    if args.skip_materialize:
        return 0

    print()
    print('═══ 阶段 3 · 物化（生成 → selftest → 定点修 → 重跑）═══')
    t0 = time.time()
    ack = _post(base, 'materialize', {
        'packet_sha256': sha, 'endpoint': args.endpoint, 'model': args.model,
        'api_key': api_key, 'orientation': args.orientation}, token)
    job = _wait_job(base, ack['id'], token, '物化')
    rep = job.get('result') or {}
    print('  标题 =', rep.get('title'))
    print('  产物数 =', len(rep.get('files') or {}), '→', list(rep.get('files') or {}))
    st = rep.get('selftest') or {}
    print('  selftest 退出码 =', st.get('exit_code'))
    checks = st.get('checks') or []
    passed = [c for c in checks if c.get('passed')]
    print('  逐项 CHECK = %d/%d 通过' % (len(passed), len(checks)))
    for c in checks:
        print('     %s %s%s' % ('✓' if c.get('passed') else '✗',
                                c.get('name'),
                                ('  · ' + str(c.get('detail'))[:80]) if c.get('detail') else ''))
    print('  修复回路轮数 =', len(rep.get('fix_rounds') or []))
    print('  仍未通过的验收项 =', rep.get('acceptance_failed') or '（无）')
    print('  可运行 =', rep.get('runnable'))
    print('  包体目录 =', rep.get('package_dir'))
    print('  耗时 %.0fs' % (time.time() - t0))
    m = ROOT / 'Temp' / ('materialize-%s.json' % args.pair.replace('+', '-'))
    m.write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding='utf-8')
    print('  报告落盘 =', m)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
