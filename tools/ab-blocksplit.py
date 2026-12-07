#!/usr/bin/env python3
"""合取结构改造（split_segments）的 A/B 对照——**四轴一起报，只看通过率必被骗**。

    $env:FLASHPOINT_API_KEY = ...
    python tools/ab-blocksplit.py --rounds 16

## 两臂

| 臂 | 路径 | 留档 |
|---|---|---|
| A | `synthesize` 默认（一次整份 2.5 万字符长输出） | `blocksplit-whole-n16.json` |
| B | `synthesize(split_segments=True)`（约 5 次短调用 + 段级校验 + 定点重试） | `blocksplit-split-n16.json` |

两臂同材料、同模型、同参数，**唯一变量是 split_segments**——
验收链完全相同（assemble → 填哈希 → 重锚定 → validate_result），
所以 `accepted` 的口径天然可比。

## 判据（必须一起看，2026-10-05/06 三次「失败前移」的教训）

1. **accepted** —— 唯一的目标。它不动，其他轴再好看也不算成功。
2. **失败分布**（沿用 e2e-sample 的写死口径）：机制声称 `shape` 类
   （缺字段/数组长度——正是 seg-retry 收敛出的两条形状）会**大头减少**；
   `content` / `json_strict` / `accepted 前的重锚定失败` 机制**没声称**会改善。
3. **块级读数**（仅 B 臂）：每块首过率、重试次数——块级成功率 <70% 说明拆得太碎
   （28 号文 §六 的证伪条件）。
4. **成本**：调用次数、耗时、tokens。通过率没动而成本翻倍，不构成成功。

n=3 的 seg-retry 那次 accepted 0/3，**不能**当作本改造的死刑判决——
它没有段级指令、没有段级校验、重试不带指控，三条正是本次补上的东西。
但反过来，**本工具跑出 accepted 0/N 之前，任何「分段有效」的说法都不成立**。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import statistics
import sys
import time
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _key import load_key                                    # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.fusion.engine import inspect_packages, synthesize   # noqa: E402

ENDPOINT = os.environ.get('FLASHPOINT_ENDPOINT', 'https://api.minimax.cn/v1/chat/completions')
MODEL = os.environ.get('FLASHPOINT_MODEL', 'MiniMax-M3')
THINKING = os.environ.get('FLASHPOINT_THINKING', 'disabled')
MAX_TOKENS = int(os.environ.get('FLASHPOINT_MAX_TOKENS', '32768'))
TIMEOUT = int(os.environ.get('FLASHPOINT_TIMEOUT', '400'))
EVAL = ROOT / 'app' / 'fusion' / 'evaluations'
GOAL = '把静态分析里的证据链方法用到设备密钥证明上'
PAIR = ('ast-static-scan-arch', 'device-key-attestation')

#: 鉴权失败不写留档（与 e2e-sample.write_guard 同一条纪律）。
AUTH_HINT = re.compile(r'login fail|密钥无效|未提供|unauthor|invalid api key|401', re.I)

#: 分类口径**照抄 e2e-sample.classify**，顺序即优先级——不要每次临时重写。
SHAPE = re.compile(
    r'must hold exactly|Invalid array length|multiplicities|'
    r'缺少 \[|多出 \[|not one of|is not of type|'
    r'has fewer|has more|Exact number|恰好|必须恰好|数量|长度')
CONTENT = re.compile(
    r'Evidence|quotation|anchor|reanchor|coverage|retention|'
    r'blocked|blocker|outcome_class|gaps_to_fill|引文|归属|方向')


def classify(message: str) -> str:
    # 供应商计费/限流最先判：它不是产品行为，混进任何产品类失败都会带偏读数
    # （2026-10-07 libai A/B 实测：额度中途耗尽，7 轮 429 被记成 other）。
    if '额度不足' in message or '余额不足' in message or '访问量过大' in message:
        return 'quota'
    # ⚠️ **顺序要紧。** 分段判定必须排在 json_syntax 之前：
    # 分段失败的 `issues` 里常常含 `parse_lenient` 的文案
    # （"…not one this product repairs…"），而 json_syntax 那条判据正好认它，
    # 于是**段级失败会被误报成整份模式的 JSON 语法失败**——两种机制混为一谈，
    # A/B 读数直接作废。
    if ('仍未通过本地确定性校验' in message
            or '未通过本地确定性校验的块' in message):
        # 分段模式下「段级重试耗尽」——被段级校验器拦下的那类失败。
        # 它对应整份模式的 shape/content 混合体，单列才能看清机制是否生效。
        return 'segment_rejected'
    if 'Model output was incomplete' in message or 'requested tools' in message:
        return 'truncated'
    if 'repaired but then rejected by the strict checks' in message:
        return 'json_strict'
    if 'json 自己的判定' in message or 'not one this product repairs' in message:
        return 'json_syntax'
    if 'connection/timeout' in message or 'IncompleteRead' in message:
        return 'timeout'
    if SHAPE.search(message):
        return 'shape'
    if CONTENT.search(message):
        return 'content'
    return 'other'


def locate(name: str) -> Path:
    """查找顺序：仓库内 curated 目录 → 本机 SkillHub 下载区（仓库外，同 fuse-pair）。"""
    for folder in ('skillhub-skill', 'app/examples'):
        p = ROOT / folder / name
        if (p / 'SKILL.md').exists():
            return p
    external = Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) \
        / 'flashpoint' / 'skillhub-packs' / name
    if (external / 'SKILL.md').exists():
        return external
    raise SystemExit('missing package: ' + name)


def one(packet, key: str, n: int, split: bool, retries: int) -> dict:
    t0 = time.time()
    try:
        out = synthesize(packet, endpoint=ENDPOINT, model=MODEL, api_key=key,
                         timeout=TIMEOUT, max_tokens=MAX_TOKENS,
                         thinking=THINKING or None, split_segments=split,
                         segment_retries=retries,
                         # **测量模式**：B 臂跑完全部块再报。
                         # 默认早退是对的（注定失败的轮次不该烧完 5 块），
                         # 但只早退的话 `profiles:A` 一失败，后面四块根本没跑过，
                         # A/B 就只能回答「第一块行不行」，回答不了「分段行不行」。
                         segment_measure_all=bool(split))
    except Exception as exc:
        message = '%s: %s' % (type(exc).__name__, exc)
        return {'round': n, 'outcome': classify(message),
                'elapsed': round(time.time() - t0, 1), 'detail': message[:500]}
    reanchor = out.get('reanchor') or {}
    seg = out.get('segments') or {}
    return {'round': n, 'outcome': 'accepted', 'elapsed': out.get('elapsed_seconds'),
            'candidates': len(out['result']['candidates']),
            'reanchor_fixed': reanchor.get('fixed'),
            'reanchor_unfixed': len(reanchor.get('rejected') or []),
            'blocks': [{'tag': b['tag'], 'attempts': b['attempts']} for b in seg.get('blocks', [])],
            'retries': seg.get('retries')}


def write_guard(records: list) -> str:
    if not records:
        return '没有任何采样结果'
    if all(r['outcome'] == 'other' and AUTH_HINT.search(r.get('detail') or '')
           for r in records):
        return ('全部 %d 次都卡在鉴权上。这不是产品行为，留档保持原样。' % len(records))
    return ''


def run_arm(packet, key: str, rounds: int, split: bool, retries: int, stem: str) -> Path:
    dest = EVAL / (stem + '.json')
    if dest.exists():
        print('拒绝：%s 已存在。换 --stem 或删掉旧留档。' % dest.name)
        raise SystemExit(1)
    records = []
    for n in range(1, rounds + 1):
        rec = one(packet, key, n, split, retries)
        records.append(rec)
        print('  %s 第%02d 轮：%-16s %.0fs %s'
              % ('B 分段' if split else 'A 整份', n, rec['outcome'],
                 rec.get('elapsed') or 0,
                 ('重试 %d 次' % rec['retries']) if rec.get('retries') else ''),
              flush=True)
    reason = write_guard(records)
    if reason:
        print('留档不写：%s' % reason)
        raise SystemExit(1)
    dest.write_text(json.dumps(
        {'when': time.strftime('%Y-%m-%d %H:%M'), 'endpoint': ENDPOINT, 'model': MODEL,
         'thinking': THINKING, 'rounds': rounds, 'split_segments': split,
         'segment_retries': retries, 'pair': list(PAIR), 'goal': GOAL,
         'note': '两臂唯一变量是 split_segments；验收链完全相同。',
         'records': records}, ensure_ascii=False, indent=2), encoding='utf-8')
    return dest


def report(paths: list, out_name='ab-blocksplit.txt', pair_tag='') -> None:
    lines = ['=' * 96, '合取结构改造（split_segments）A/B 对照' +
             ('｜包对 %s' % pair_tag if pair_tag else ''), '=' * 96,
             '%-28s %-8s %-42s' % ('臂（留档）', 'accepted', '失败分布（写死口径，顺序即优先级）'),
             '-' * 96]
    for stem, label in paths:
        data = json.loads((EVAL / (stem + '.json')).read_text(encoding='utf-8'))
        recs = data['records']
        dist = {}
        for r in recs:
            dist[r['outcome']] = dist.get(r['outcome'], 0) + 1
        acc = dist.pop('accepted', 0)
        shown = ' '.join('%s=%d' % (k, v) for k, v in sorted(dist.items())) or '-'
        lines.append('%-28s %-8s %-42s' % ('%s（%s）' % (label, stem + '.json'),
                                           '%d/%d' % (acc, len(recs)), shown))
        if data.get('split_segments'):
            attempts = [b['attempts'] for r in recs for b in (r.get('blocks') or [])]
            if attempts:
                first = sum(1 for a in attempts if a == 1)
                lines.append('    块级首过率 %d/%d；重试后定稿 %d 块；单轮中位 %.0fs'
                             % (first, len(attempts), len(attempts) - first,
                                statistics.median([r.get('elapsed') or 0 for r in recs])))
    lines += ['-' * 96,
              '**判读纪律**：accepted 不动则不成立，无论其他轴多好看；',
              'shape/segment_rejected 大降而 content/重锚定失败不降 = 机制只对它声称的那类有效；',
              '块级首过率 <70% = 拆得太碎（28 号文 §六 证伪条件），加大块重测。',
              '两臂 n 必须相等且 ≥16——n=4 已让本项目栽过至少五次。']
    out = '\n'.join(lines)
    (EVAL / out_name).write_text(out, encoding='utf-8')
    print('\n' + out)
    print('\n留档 → ' + out_name)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--rounds', type=int, default=16,
                    help='每臂轮数；本项目纪律 n≥16')
    ap.add_argument('--retries', type=int, default=1,
                    help='B 臂每段重试次数上限（默认 1，与产品默认一致）')
    ap.add_argument('--a', default=PAIR[0], help='母包 A（curated 或 skillhub-packs 名称）')
    ap.add_argument('--b', default=PAIR[1], help='母包 B')
    ap.add_argument('--goal', default=GOAL, help='融合偏好（空串＝自由探索）')
    ap.add_argument('--lean', type=int, default=0,
                    help='>0 时先做精简选择（SKILL.md 必留 + 体积升序装满该字符预算）——'
                         '第三方大包默认全选会超上下文预算')
    ap.add_argument('--stem', default='blocksplit',
                    help='留档文件名前缀（防覆盖：已存在即拒绝）')
    ap.add_argument('--arms', default='AB', choices=['A', 'B', 'AB'],
                    help='跑哪些臂（默认 AB 两臂对照）。自适应探测门控下可单跑一臂：'
                         '探测未通过的模型不放行 B 臂，只补 A 臂基线。')
    args = ap.parse_args()
    key = load_key()
    if not key:
        print('缺少密钥（只从环境变量或本地文件读，密钥不进仓库）')
        return 1
    packet = inspect_packages(locate(args.a), locate(args.b), goal=args.goal)
    if args.lean:
        import importlib.util
        spec = importlib.util.spec_from_file_location('fp', Path(__file__).parent / 'fuse-pair.py')
        fp = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(fp)
        packet = fp.lean_selection(packet, budget=args.lean)
        print('已启用精简选择（预算 %d 字符正文）' % args.lean, flush=True)
    pair_tag = '%s-x-%s' % (args.a, args.b)
    ran = []
    if 'A' in args.arms:
        print('包对：%s × %s｜A 臂：整份长输出，n=%d' % (args.a, args.b, args.rounds), flush=True)
        run_arm(packet, key, args.rounds, split=False, retries=0,
                stem='%s-whole-n%d' % (args.stem, args.rounds))
        ran.append(('%s-whole-n%d' % (args.stem, args.rounds), 'A 整份（默认）'))
    if 'B' in args.arms:
        print('B 臂：语义分段 + 段级校验 + 定点重试，n=%d' % args.rounds, flush=True)
        run_arm(packet, key, args.rounds, split=True, retries=args.retries,
                stem='%s-split-n%d' % (args.stem, args.rounds))
        ran.append(('%s-split-n%d' % (args.stem, args.rounds), 'B 分段'))
    if ran:
        report(ran, out_name='%s-n%d-report.txt' % (args.stem, args.rounds),
               pair_tag=pair_tag)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
