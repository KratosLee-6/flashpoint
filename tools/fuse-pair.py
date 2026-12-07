#!/usr/bin/env python3
"""把两个指定的 Skill 包走完整碰撞融合，产出「新 Skill 方案」并按契约验收。

    $env:FLASHPOINT_API_KEY = ...
    python tools/fuse-pair.py --a outline-writer --b device-key-attestation \
        --goal "" --rounds 1 --retries 2

与 `ab-blocksplit.py` 的区别：那是受控 A/B（固定包对、两臂对照）；
本工具是**产品路径演示**——任选两包、走 `split_segments` 分段模式，
跑完给出每个候选的认领/产物/火花读数，留档进 evaluations。

「可用」的判据来自项目文档（30 号文验收目标、41 号文机主裁定）：
**accepted（65 项契约全部通过）+ 证据逐字可核 + 方案具体（workflow/artifacts）**。
`value_verified` 恒为 False 是产品边界（任务级实测未建设），如实报告，不冒充成功。
"""
from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _key import load_key                                    # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.fusion.engine import inspect_packages, messages, synthesize   # noqa: E402

ENDPOINT = os.environ.get('FLASHPOINT_ENDPOINT', 'https://api.minimax.cn/v1/chat/completions')
MODEL = os.environ.get('FLASHPOINT_MODEL', 'MiniMax-M3')
THINKING = os.environ.get('FLASHPOINT_THINKING', 'disabled')
MAX_TOKENS = int(os.environ.get('FLASHPOINT_MAX_TOKENS', '32768'))
TIMEOUT = int(os.environ.get('FLASHPOINT_TIMEOUT', '400'))
EVAL = ROOT / 'app' / 'fusion' / 'evaluations'


def locate(name: str) -> Path:
    """查找顺序：仓库内 curated 目录 → **本机 SkillHub 下载区**（仓库外，
    `LOCALAPPDATA/flashpoint/skillhub-packs/<name>/`，第三方上架包不入库）。"""
    for folder in ('skillhub-skill', 'app/examples'):
        p = ROOT / folder / name
        if (p / 'SKILL.md').exists():
            return p
    external = Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) \
        / 'flashpoint' / 'skillhub-packs' / name
    if (external / 'SKILL.md').exists():
        return external
    raise SystemExit('missing package: ' + name)


def lean_selection(packet: dict, budget: int = 10_000) -> dict:
    """转发产品实现（`app.fusion.context.auto_selection`，2026-10-11 起
    工具与产品共用同一份精简逻辑，消除双份漂移）。"""
    from app.fusion.context import auto_selection
    return auto_selection(packet, budget=budget)


def summarize_result(out: dict) -> list:
    lines = []
    result = out['result']
    seg = out.get('segments') or {}
    blocks = seg.get('blocks') or []
    first = sum(1 for b in blocks if b.get('first_pass'))
    re_fixed = sum(b.get('reanchor_fixed', 0) for b in blocks)
    lines.append('块级：首过 %d/%d，段级重锚定修复 %d 处，调用 %d 次（重试 %d），耗时 %.0fs'
                 % (first, len(blocks), re_fixed, seg.get('calls', 0),
                    seg.get('retries', 0), out.get('elapsed_seconds', 0)))
    final_re = out.get('reanchor') or {}
    lines.append('终链重锚定：再修 %d 处，未修 %d 处'
                 % (final_re.get('fixed') or 0, len(final_re.get('rejected') or [])))
    spark = out.get('spark') or {}
    claims = ['%s=%s' % (c.get('orientation'), c.get('claimed_class'))
              for c in (spark.get('candidates') or [])]
    lines.append('火花读数：%s；认领：%s'
                 % (spark.get('version'), '、'.join(claims) or '无'))
    for c in result['candidates']:
        outcome = c.get('expected_outcome', {})
        arts = '、'.join(a['path'] for a in (c.get('artifacts') or [])) or '（无产物）'
        lines.append('  · 候选 %s（锚 %s）：%s' % (c['orientation'], c['direction_id'], c['title']))
        lines.append('    disposition=%s，outcome_class=%s，产物：%s'
                     % (c['disposition'], outcome.get('outcome_class'), arts))
        lines.append('    问题：%s' % str(c.get('problem'))[:160])
        lines.append('    新机制：%s' % str(c.get('new_mechanism'))[:160])
    for p in result['profiles']:
        lines.append('  · profile %s：coverage=%s，missing %d 条'
                     % (p['parent'], p.get('coverage'), len(p.get('missing') or [])))
    return lines


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--a', required=True)
    ap.add_argument('--b', required=True)
    ap.add_argument('--goal', default='')
    ap.add_argument('--rounds', type=int, default=1)
    ap.add_argument('--retries', type=int, default=2)
    ap.add_argument('--two-phase', action='store_true',
                    help='候选块二段化：叙述与证据分开生成（批 3 实验开关）')
    ap.add_argument('--stem', default=None)
    args = ap.parse_args()
    stem = args.stem or ('fuse-%s-x-%s-n%d' % (args.a, args.b, args.rounds))
    dest = EVAL / (stem + '.json')
    if dest.exists():
        print('拒绝：%s 已存在。换 --stem。' % dest.name)
        return 1
    key = load_key()
    if not key:
        print('缺少密钥（只从环境变量或本地文件读，密钥不进仓库）')
        return 1
    packet = inspect_packages(locate(args.a), locate(args.b), goal=args.goal)
    try:
        messages(packet)                       # 预检预算：超了就走精简选择
    except Exception as exc:                   # noqa: BLE001
        if 'budget' not in str(exc):
            raise
        print('默认全选超上下文预算，启用精简选择（SKILL.md 必留 + 体积升序装满预算）')
        packet = lean_selection(packet)
    collisions = (packet.get('collision') or {}).get('candidates') or []
    print('包对：%s × %s（intent=%s）' % (args.a, args.b, packet['intent_mode']))
    print('本地碰撞落点 %d 个：%s' % (
        len(collisions), '；'.join(c['gap'][:60] for c in collisions[:4])))
    records = []
    for n in range(1, args.rounds + 1):
        t0 = time.time()
        try:
            out = synthesize(packet, endpoint=ENDPOINT, model=MODEL, api_key=key,
                             timeout=TIMEOUT, max_tokens=MAX_TOKENS,
                             thinking=THINKING or None, split_segments=True,
                             segment_retries=args.retries, segment_measure_all=True,
                             candidate_two_phase=args.two_phase)
        except Exception as exc:
            message = '%s: %s' % (type(exc).__name__, exc)
            rec = {'round': n, 'outcome': 'rejected', 'elapsed': round(time.time() - t0, 1),
                   'detail': message[:1500]}
            records.append(rec)
            print('第%d轮：rejected %.0fs' % (n, rec['elapsed']))
            print('  %s' % message[:800])
            continue
        rec = {'round': n, 'outcome': 'accepted', 'elapsed': out.get('elapsed_seconds'),
               'segments': out.get('segments'), 'reanchor': out.get('reanchor'),
               'spark': out.get('spark'), 'result': out.get('result')}
        records.append(rec)
        print('第%d轮：accepted %.0fs' % (n, rec['elapsed'] or 0))
        for line in summarize_result(out):
            print('  ' + line)
    dest.write_text(json.dumps(
        {'when': time.strftime('%Y-%m-%d %H:%M'), 'endpoint': ENDPOINT, 'model': MODEL,
         'a': args.a, 'b': args.b, 'goal': args.goal, 'rounds': args.rounds,
         'segment_retries': args.retries, 'split_segments': True,
         'standard': 'accepted=65 项契约全过；value_verified 恒 False（任务级实测未建设，41 号文）',
         'records': records}, ensure_ascii=False, indent=2), encoding='utf-8')
    acc = sum(1 for r in records if r['outcome'] == 'accepted')
    print('\naccepted %d/%d；留档 → %s' % (acc, len(records), dest.name))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
