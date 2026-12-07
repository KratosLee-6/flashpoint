"""用**更大的语料**给已有的 15 次臂产出重新打分——不需要任何新的模型调用。

2026-10-01 首轮 E3 只有 6 处缺陷，于是「17% vs 33%」**只差一条规则**，
任何「融合更好」的说法在这个粒度下都无从谈起。

臂的产出（`{"checks": [...]}`）已经全部落盘，换语料重打分是**零成本**的放大。
"""
import io
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.fusion.evaluations.e3_arms import (  # noqa: E402
    build_corpus, compile_checks, score,
)

SRC = ROOT / 'app' / 'fusion' / 'evaluations' / 'e3-five-arm.json'
PER_RULE = int(sys.argv[1]) if len(sys.argv) > 1 else 10


def f1(res):
    if not res:
        return None
    total = res['defects_total']
    reported = res['detected'] + len(res['false_positives'])
    if not reported:
        return None
    p, r = res['detected'] / reported, res['detected'] / total
    return round(2 * p * r / (p + r), 3) if (p + r) else 0.0


def main() -> int:
    d = json.load(io.open(SRC, encoding='utf-8'))
    corpus = build_corpus(per_rule=PER_RULE)
    print(f'语料放大到 {len(corpus["files"])} 个文件 / {len(corpus["defects"])} 处缺陷\n')

    rows = []
    for rec in d['records']:
        declared = rec.get('declared')
        if not declared:
            continue
        try:
            checker, _ = compile_checks(declared)
            res = score(checker, corpus)
        except Exception as exc:
            res = {'detected': 0, 'defects_total': len(corpus['defects']),
                   'false_positives': [], 'detection_rate': 0.0,
                   'false_positive_rate': 0.0, 'crashed_on': [str(exc)]}
        rows.append({
            'arm': rec['arm'], 'run': rec['run'],
            'patterns': len(declared.get('checks', [])),
            'detection_rate': res['detection_rate'],
            'false_positive_rate': res['false_positive_rate'],
            'f1': f1(res),
        })

    by_arm = {}
    for r in rows:
        by_arm.setdefault(r['arm'], []).append(r)
    print(f'{"臂":16s} {"F1 三次":26s} {"中位数":8s} {"极差":6s}')
    for arm, rs in by_arm.items():
        fs = sorted(x['f1'] for x in rs)
        print(f'{arm:16s} {str(fs):26s} {fs[len(fs)//2]:8.3f} {round(fs[-1]-fs[0],3):6.3f}')

    d['rescored_larger_corpus'] = {
        'defects': len(corpus['defects']),
        'files': len(corpus['files']),
        'note': '**零新增模型调用**——臂的产出已落盘，只换语料重打分。',
        'records': rows,
    }
    io.open(SRC, 'w', encoding='utf-8', newline='').write(
        json.dumps(d, ensure_ascii=False, indent=2))
    print(f'\n已写入 {SRC.name} 的 rescored_larger_corpus 段')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
