#!/usr/bin/env python3
"""物化 CLI：从 fuse 留档取 accepted 方案，调 `app.fusion.materialize` 出可运行包。

    FLASHPOINT_KEY_FILE=... FLASHPOINT_MODEL=glm-4.5-air \
        python tools/materialize-skill.py --evidence fuse-glm45air-gen1.json \
            --round 1 --pick C

全部逻辑（哨兵传输、本地校验、截断路径钉死、selftest 运行、traceback 修复
回路）都在 `app/fusion/materialize`——本文件只是留档外壳。机主裁定
（2026-10-07）：「能跑得动就说明是正常的」；本工具只回答「跑不跑得动」。
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _key import load_key                                    # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.fusion.engine import inspect_packages               # noqa: E402,F401  (保持与 fuse-pair 同形)
from app.fusion.materialize import materialize_candidate     # noqa: E402

ENDPOINT = __import__('os').environ.get('FLASHPOINT_ENDPOINT', 'https://open.bigmodel.cn/api/paas/v4/chat/completions')
MODEL = __import__('os').environ.get('FLASHPOINT_MODEL', 'glm-4.5-air')
THINKING = __import__('os').environ.get('FLASHPOINT_THINKING', 'disabled')
TIMEOUT = int(__import__('os').environ.get('FLASHPOINT_TIMEOUT', '300'))
FIX_ROUNDS = int(__import__('os').environ.get('FLASHPOINT_FIX_ROUNDS', '2'))
EVAL = ROOT / 'app' / 'fusion' / 'evaluations'


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--evidence', required=True)
    ap.add_argument('--round', type=int, default=1)
    ap.add_argument('--pick', default=None, help='候选朝向；缺省自动选（independent_usable 优先）')
    ap.add_argument('--retries', type=int, default=2)
    ap.add_argument('--stem', default=None)
    args = ap.parse_args()
    stem = args.stem or ('materialize-' + args.evidence.replace('.json', '') + '-r%d' % args.round
                         + (args.pick or ''))
    dest = EVAL / (stem + '.json')
    pkg_dir = EVAL / 'materialize' / stem
    if dest.exists() or pkg_dir.exists():
        print('拒绝：%s 已存在。换 --stem。' % stem)
        return 1
    key = load_key()
    if not key:
        print('缺少密钥')
        return 1
    data = json.loads((EVAL / args.evidence).read_text(encoding='utf-8'))
    rec = data['records'][args.round - 1]
    if rec.get('outcome') != 'accepted':
        print('该轮不是 accepted，没有可物化的方案。')
        return 1
    cands = rec['result']['candidates']
    pick = args.pick
    if not pick:
        pref = [c for c in cands if c.get('expected_outcome', {}).get('outcome_class')
                == 'independent_usable']
        pick = (pref or cands)[0]['orientation']
    cand = next(c for c in cands if c['orientation'] == pick)
    print('候选 %s「%s」：物化 %d 个产物 + selftest'
          % (pick, cand['title'], len(cand.get('artifacts') or [])))
    t0 = time.time()
    report = materialize_candidate(
        {'result': rec['result'], 'goal': data.get('goal')}, pick, pkg_dir,
        endpoint=ENDPOINT, model=MODEL, api_key=key, timeout=TIMEOUT,
        thinking=THINKING or None, retries=args.retries, fix_rounds=FIX_ROUNDS)
    report.update({'when': time.strftime('%Y-%m-%d %H:%M'), 'model': MODEL,
                   'evidence': args.evidence, 'round': args.round, 'stem': stem})
    diag = report['diag']
    print('生成段：成功 %d 文件，调用 %d 次（重试 %d），%.0fs'
          % (len(report['files']), diag['calls'], diag['retries'], time.time() - t0))
    print('运行段：selftest 退出码 %r → 可运行=%s'
          % (report['selftest'].get('exit_code'), report['runnable']))
    if report['selftest'].get('stdout_tail'):
        print('  stdout 尾部：%s' % report['selftest']['stdout_tail'][-260:].replace('\n', ' | '))
    dest.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print('留档 → %s（包体 → evaluations/materialize/%s/）' % (dest.name, stem))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
