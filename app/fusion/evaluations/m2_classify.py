#!/usr/bin/env python3
"""按机主定义的五类结果重评 M2 融合实验（2026-09-30）。

36 号文 M2-3 的旧门槛只问「融合臂有没有胜过单臂」，把五类里的三类（1/3/4）整体
排除在价值之外，于是出现「三对全部未过门槛」的结论。按机主口径重评：

  1  比 A 好
  2  比 B 好
  3  与 A、B 都无关，但可用
  4  比 A 和 B 都好
  5  不可用、有缺失，需要 AI 补足

1/2/4 是数值判定；3 与 5 需要「均衡」与「不可用」的界线，这里把两个余量显式写出来
（TIE=0.3 分、UNUSABLE=0.3 分），不藏在代码里。定性判断（如「方案描述质量不足」）
仍以 m2-value-report.json 里的 verdict 为证据，脚本只做数值归类并附上它。

    python app/fusion/evaluations/m2_classify.py            # 打印
    python app/fusion/evaluations/m2_classify.py --write    # 写出 m2-taxonomy-report.json
"""
from __future__ import annotations
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
TIE = 0.3          # 与最好单臂的差距在这个以内算「均衡」（第 3 类候选）
UNUSABLE = 0.3     # 低于两个单臂这么多算「不可用」（第 5 类候选）
ARMS = ['A_only', 'B_only', 'mechanical_concatenation', 'model_only',
        'fusion', 'fusion_without_A', 'fusion_without_B']


def classify(pair, body, verdict=''):
    fusion = body['fusion']
    a, b = body['A_only'], body['B_only']
    wins = body.get('_wins', {})
    fusion_wins = wins.get('fusion', 0)
    labels = []
    if fusion > a:
        labels.append(1)
    if fusion > b:
        labels.append(2)
    if fusion > a and fusion > b:
        labels.append(4)
    if not labels:
        # 没有胜过任何一个单臂：要么「均衡可用」，要么「明显不可用」
        if fusion >= max(a, b) - TIE:
            labels.append(3)
        else:
            labels.append(5)
    # 消融臂（融合但去掉一个来源）是「融合能力」的一部分，单列出来看
    ablations = {name: body[name] for name in ('fusion_without_A', 'fusion_without_B') if name in body}
    return {
        'tasks': body.get('_n_tasks'),
        'scores': {name: body[name] for name in ARMS if name in body},
        'wins': wins,
        'categories': sorted(set(labels)),
        'fusion_wins': fusion_wins,
        'ablations': ablations,
        'ablation_beats_both': [name for name, value in ablations.items() if value > a and value > b],
        'verdict': verdict,
    }


def main() -> int:
    summary = json.loads((HERE / 'm2-prejudge-summary.json').read_text(encoding='utf-8'))
    report = json.loads((HERE / 'm2-value-report.json').read_text(encoding='utf-8'))
    verdicts = {pair: body.get('verdict', '')
                for pair, body in report.get('prejudge_findings', {}).items()}
    result = {
        'schema_version': 1,
        'date': '2026-09-30',
        'taxonomy': {
            '1': '比 A 好', '2': '比 B 好', '3': '与 A、B 都无关，但可用',
            '4': '比 A 和 B 都好', '5': '不可用，有缺失，需要 AI 补足',
        },
        'supersedes': '36 号文 M2-3 的「融合 ≥7/10 题占优 × ≥2 对成立」门槛——它只计第 1/2/4 类',
        'thresholds': {'tie_margin': TIE, 'unusable_margin': UNUSABLE},
        'caveat': '数值来自 glm-4.7 自评，存在同源偏差；正式判定仍需机主/领域人审（E6）。',
        'pairs': {pair: classify(pair, body, verdicts.get(pair, ''))
                  for pair, body in summary.items()},
    }
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if '--write' in sys.argv:
        (HERE / 'm2-taxonomy-report.json').write_text(text + '\n', encoding='utf-8')
        print('已写出 m2-taxonomy-report.json')
    print(text)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
