#!/usr/bin/env python3
"""引文保真度的**分布诊断**：修不动的那些，到底是真幻觉还是我们太严？

    $env:FLASHPOINT_API_KEY = ...
    python tools/evidence-fidelity.py --rounds 3

## 要回答的问题

2026-10-04 的实测里，重锚定每次「修正 3–22 处、未能重锚 2–15 处」。
**未能重锚的那些分两类，处置完全相反**：

| 类别 | 特征 | 该怎么办 |
|---|---|---|
| **转写误差**（内容真实存在，只是抄错几个字或行号偏了） | 相似度偏高 | 判据太严 → 可以调 |
| **凭空编造**（文件里根本没有这段话） | 相似度接近 0 | **判据必须拒**——调松就是给幻觉开门 |

只看「未能重锚 15 处」这个数字**分不出这两类**，所以必须把相似度打出来。

## 怎么测：**一次调用，扫全部阈值**

调用一次模型拿到原始结果，然后**离线**在多个 `min_similarity` 上各跑一遍
`reanchor_evidence`（每次都在深拷贝上跑，互不影响）。

这样**一次 API 调用就能扫完所有阈值**，而不是每个阈值各烧一次调用。

**「唯一命中」这条硬边界在任何阈值下都不放松**——扫的是相似度门槛，
不是把「多处出现也归位」打开。

## 只报读数，不改判据

本项目已经吃过六次小样本的亏。这里**只诊断**，
调不调 `min_similarity` 由机主看完分布再定。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from copy import deepcopy
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))  # 同目录的 _key
from _key import load_key

ROOT = Path(__file__).resolve().parents[1]

sys.path.insert(0, str(Path(__file__).resolve().parent))  # 同目录的 _evidence_stamp
from _evidence_stamp import stamp
sys.path.insert(0, str(ROOT))

from app.fusion.engine import (inspect_packages, messages, request_model,   # noqa: E402
                               _text_files, unfence)
from app.fusion.evidence_reanchor import reanchor_evidence                 # noqa: E402
from app.fusion.json_repair import parse_lenient                            # noqa: E402
from app.fusion import providers                                            # noqa: E402

ENDPOINT = os.environ.get('FLASHPOINT_ENDPOINT', 'https://api.minimax.cn/v1/chat/completions')
MODEL = os.environ.get('FLASHPOINT_MODEL', 'MiniMax-M3')
THINKING = os.environ.get('FLASHPOINT_THINKING', 'disabled')
MAX_TOKENS = int(os.environ.get('FLASHPOINT_MAX_TOKENS', '32768'))
TIMEOUT = int(os.environ.get('FLASHPOINT_TIMEOUT', '400'))
DEST = ROOT / 'app' / 'fusion' / 'evaluations' / 'evidence-fidelity.json'

GOAL = '把静态分析里的证据链方法用到设备密钥证明上'
PAIR = ('ast-static-scan-arch', 'device-key-attestation')
SWEEP = (0.50, 0.60, 0.70, 0.80, 0.90)
AVG = re.compile(r'avg=([0-9.]+)')


def locate(name: str) -> Path:
    for folder in ('skillhub-skill', 'app/examples'):
        p = ROOT / folder / name
        if (p / 'SKILL.md').exists():
            return p
    raise SystemExit('missing package: ' + name)


def bucket(avg: float) -> str:
    if avg < 0.30:
        return '0.0-0.3 近乎必然是编造'
    if avg < 0.60:
        return '0.3-0.6 灰色地带'
    if avg < 0.80:
        return '0.6-0.8 多半是转写误差'
    return '0.8-1.0 高度疑似转写误差'


def one_raw(packet, key: str):
    """一次调用，返回解析后的结果对象（拿不到就返回 None 并说明原因）。"""
    wire = messages(packet, with_skeleton=True)
    extra = {'response_format': {'type': 'json_object'}}
    if THINKING:
        extra['thinking'] = {'type': THINKING}
    _h, body, _u = providers.build_request('openai', wire, MODEL, MAX_TOKENS,
                                            extra, endpoint=ENDPOINT)
    raw = request_model(ENDPOINT, key, body, TIMEOUT)
    text = providers.parse_response('openai', raw)['text']
    try:
        return parse_lenient(unfence(text))[0], None
    except Exception as exc:
        return None, str(exc)[:160]


def sweep(obj, files):
    """在**深拷贝**上逐阈值跑一遍重锚定——互不影响。"""
    rows = []
    for t in SWEEP:
        trial = deepcopy(obj)
        fixed, rejected = reanchor_evidence(trial, files, min_similarity=t)
        avgs = [float(AVG.search(r[2]).group(1)) for r in rejected if AVG.search(r[2])]
        rows.append({'threshold': t, 'fixed': fixed, 'unfixed': len(rejected),
                     'unfixed_avg_buckets': _bucketize(avgs),
                     'worst_unfixed_avg': round(min(avgs), 3) if avgs else None})
    return rows


def _bucketize(avgs):
    out = {}
    for a in avgs:
        out[bucket(a)] = out.get(bucket(a), 0) + 1
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--rounds', type=int, default=3)
    args = ap.parse_args()
    key = load_key()
    if not key:
        print('缺少 FLASHPOINT_API_KEY（只从环境变量读）')
        return 1

    packet = inspect_packages(locate(PAIR[0]), locate(PAIR[1]), goal=GOAL)
    files = _text_files(packet)

    rounds = []
    for n in range(1, args.rounds + 1):
        t0 = time.time()
        obj, why = one_raw(packet, key)
        if obj is None:
            rounds.append({'round': n, 'elapsed': round(time.time() - t0, 1),
                           'skipped': why})
            print('第 %d 次：没拿到可解析的结果（%s）' % (n, why), flush=True)
            continue
        rows = sweep(obj, files)
        rounds.append({'round': n, 'elapsed': round(time.time() - t0, 1),
                       'evidence_total': _count_refs(obj), 'sweep': rows})
        print('第 %d 次：引文 %d 条 · %s'
              % (n, _count_refs(obj),
                 ' | '.join('t=%.2f 修%d/剩%d' % (r['threshold'], r['fixed'], r['unfixed'])
                            for r in rows)), flush=True)

    DEST.write_text(json.dumps(stamp(
        {'when': '2026-10-04', 'goal': GOAL, 'pair': list(PAIR), 'model': MODEL,
         'sweep_thresholds': list(SWEEP),
         'note': '只报读数；判据不因本脚本改变。「唯一命中」边界在任何阈值下都没放松',
         'rounds': rounds}, ensure_ascii=False, indent=2), encoding='utf-8'))

    print('\n阈值扫描（每行是一次采样）')
    for r in rounds:
        if 'sweep' not in r:
            continue
        print('  round %d' % r['round'])
        for row in r['sweep']:
            print('    t=%.2f  修正 %-3d 未能重锚 %-3d  最低相似度 %s  %s'
                  % (row['threshold'], row['fixed'], row['unfixed'],
                     row['worst_unfixed_avg'], row['unfixed_avg_buckets'] or ''))
    print('\n留档 → %s' % DEST.name)
    return 0


def _count_refs(obj):
    from app.fusion.evidence_reanchor import _walk_refs
    return len(list(_walk_refs(obj)))


if __name__ == '__main__':
    raise SystemExit(main())
