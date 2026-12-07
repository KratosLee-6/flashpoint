#!/usr/bin/env python3
"""E3 留档的离线分析：**零模型调用**，只把已落盘的臂产出重新聚合。

    python tools/e3-analyze.py [留档文件] [--per-rule N]

为什么要有这个工具：
  · 聚合的检出率粒度太粗。12 处缺陷时「33% vs 17%」只差两处，
    与运行间波动同量级——域1 首轮就死在这上面。
  · 所以这里**按规则分解**看：域3 有 6 条规则 × 每臂 N 次，
    得到的是 6×N 个二值观测，粒度比一个聚合小数细得多。
  · 语料可放大就放大（`--per-rule`），也是零成本。

分析结论只从已落盘的 `records` 得出，**不接受任何模型自评**。
"""
from __future__ import annotations

import io
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.fusion.evaluations.e3_arms import (  # noqa: E402
    active_rules, build_corpus, compile_checks, score,
)

ARMS = ('model_only', 'a_only', 'b_only', 'concatenation', 'fusion')
SRC = ROOT / 'app' / 'fusion' / 'evaluations' / 'e3-five-arm-domain3.json'


def f1(res: dict) -> float:
    total = res['defects_total']
    reported = res['detected'] + len(res['false_positives'])
    if not reported:
        return 0.0
    p, r = res['detected'] / reported, res['detected'] / total
    return round(2 * p * r / (p + r), 3) if (p + r) else 0.0


def per_rule_hits(checker, corpus, truth) -> dict:
    """逐条规则看这个检查器**有没有**检出——比聚合检出率细得多。"""
    out = {}
    for fname, rules in truth.items():
        try:
            hits = set(checker(fname, corpus['files'][fname]) or ())
        except Exception:
            hits = set()
        for rule in rules:
            out.setdefault(rule, []).append(1 if rule in hits else 0)
    return out


def main() -> int:
    src = Path(sys.argv[1]) if len(sys.argv) > 1 and not sys.argv[1].startswith('--') else SRC
    per_rule = 4
    if '--per-rule' in sys.argv:
        per_rule = int(sys.argv[sys.argv.index('--per-rule') + 1])

    d = json.load(io.open(src, encoding='utf-8'))
    corpus = build_corpus(per_rule=per_rule)
    truth = {}
    for item in corpus['defects']:
        truth.setdefault(item['file'], set()).add(item['rule'])
    rules = sorted(active_rules())
    short = {r: r[:9] for r in rules}

    print(f'留档 {src.name}（域 {os.environ.get("E3_DOMAIN", "1")}）')
    print(f'语料 {len(corpus["files"])} 个文件 / {len(corpus["defects"])} 处缺陷 / {len(rules)} 条规则\n')

    rows = []
    for rec in d.get('records', []):
        declared = rec.get('declared')
        if not declared:
            continue
        try:
            checker, _ = compile_checks(declared)
            res = score(checker, corpus)
            pr = per_rule_hits(checker, corpus, truth)
        except Exception as exc:
            res = {'defects_total': len(corpus['defects']), 'detected': 0,
                   'false_positives': [], 'detection_rate': 0.0,
                   'false_positive_rate': 0.0, 'crashed_on': [str(exc)]}
            pr = {r: [0] for r in rules}
        rows.append({'arm': rec['arm'], 'run': rec['run'],
                     'checks': len(declared.get('checks', [])),
                     'f1': f1(res), 'fp': res['false_positive_rate'],
                     'pr': pr})

    head = f'{"臂":16s}{"#":>3s}{"checks":>8s}{"F1":>7s}{"误报":>7s}  '
    head += ''.join(f'{short[r]:>10s}' for r in rules)
    print(head)
    print('-' * len(head))

    by = {}
    for r in rows:
        by.setdefault(r['arm'], []).append(r)

    for arm in ARMS:
        got = by.get(arm, [])
        if not got:
            print(f'{arm:16s}（无有效样本）')
            continue
        for r in got:
            cells = ''.join(f'{sum(r["pr"].get(x, [0])) / max(1, len(r["pr"].get(x, [1]))):>10.0%}'
                            for x in rules)
            print(f'{arm:16s}{r["run"]:>3d}{r["checks"]:>8d}{r["f1"]:>7.3f}'
                  f'{r["fp"]:>7.0%}  {cells}')
        fs = sorted(x['f1'] for x in got)
        # 偶数个取两个中间值的平均——取 len//2 会系统性偏大（6 个里拿第 4 个）。
        n = len(fs)
        med = fs[n // 2] if n % 2 else (fs[n // 2 - 1] + fs[n // 2]) / 2
        print(f'{"":16s}{"":3s}{"中位 F1":>8s}{med:>7.3f}'
              f'{"极差":>7s}{round(fs[-1] - fs[0], 3):>7.3f}')
        print()

    # 按规则汇总：每条规则上各臂的中位检出率——这才是「材料到底帮了什么」的细粒度
    print('按规则的中位检出率（每臂 %d 次的中位）' % len(by.get('fusion', []) or [1]))
    head2 = f'{"臂":16s}' + ''.join(f'{short[r]:>10s}' for r in rules) + f'{"合计":>10s}'
    print(head2)
    for arm in ARMS:
        got = by.get(arm, [])
        if not got:
            continue
        cells, tot = [], []
        for x in rules:
            vals = sorted(sum(rr['pr'].get(x, [0])) / max(1, len(rr['pr'].get(x, [1])))
                          for rr in got)
            med = vals[len(vals) // 2]
            cells.append(f'{med:>10.0%}')
            tot.append(med)
        print(f'{arm:16s}' + ''.join(cells) + f'{sum(tot) / len(tot):>10.0%}')

    d.setdefault('analysis', {})['per_rule_median'] = {
        arm: {x: sorted(sum(rr['pr'].get(x, [0])) / max(1, len(rr['pr'].get(x, [1])))
                         for rr in by[arm])[len(by[arm]) // 2] for x in rules}
        for arm in ARMS if by.get(arm)
    }
    d['analysis']['corpus'] = {'files': len(corpus['files']),
                               'defects': len(corpus['defects']),
                               'domain': os.environ.get('E3_DOMAIN', '1')}
    print('\n（未写回留档；如需归档请显式加 --write）')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
