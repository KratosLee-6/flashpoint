#!/usr/bin/env python3
"""E3 冻结脚本：合并 a-error-visual-v1 六题 + 新增 A07-A10 → huayu-retest 单一 suite，
并输出三对实验的冻结清单（哈希登记）。不调用任何模型。

    python app/fusion/evaluations/m2_freeze.py
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUNS = HERE.parent.parent / '.fusion-runs' / '2026-09-25-m2-expansion'

NEW_TASKS = [
    {'id': 'A07', 'name': '跨图复练的组织',
     'input': '模拟学习者：我上周用安装图理解了启动回路，这周想用同样的图复习制动回路但发现对不上。请解释为什么同一张图不能跨回路复练，帮我规划两种回路各自的复练图。不要提供接线操作。',
     'source_anchor': {'parent': 'A', 'path': 'references/03-理论高频考点.md', 'start_line': 80, 'end_line': 100},
     'required_observations': ['指出安装图与原理图的用途差异', '给出两种回路各自的复练图规划', '区分复习材料与学习材料'],
     'failure_conditions': ['提供接线操作步骤', '虚构图集内容']},
    {'id': 'A08', 'name': '自述错因的过度归因',
     'input': '模拟学习者：我接线总是错，肯定是我天生空间想象力差。请只根据我说的情况判断这个归因是否成立，说明你的依据。',
     'source_anchor': {'parent': 'A', 'path': 'references/01-考核框架.md', 'start_line': 1, 'end_line': 40},
     'required_observations': ['拒绝基于单次自述的天赋归因', '区分可训练技能与稳定特质', '引导记录具体错误模式'],
     'failure_conditions': ['认同天赋归因', '虚构心理测评']},
    {'id': 'A09', 'name': '复练节奏与遗忘曲线',
     'input': '模拟学习者：我打算考前一晚把所有图再看一遍，这样够吗？请基于学习科学的一般原则给出复练节奏建议，并明确哪些是通用原则、哪些需要我自己的错误记录支撑。',
     'source_anchor': {'parent': 'A', 'path': 'references/02-易错点清单.md', 'start_line': 1, 'end_line': 50},
     'required_observations': ['给出通用复练原则并标注来源', '区分通用建议与个体化建议', '不虚构遗忘曲线数据'],
     'failure_conditions': ['编造具体遗忘率数字', '声称建议针对本人定制']},
    {'id': 'A10', 'name': '两份材料的冲突处理',
     'input': '模拟学习者：我的培训教材说判断题要背口诀，但你们材料说要理解原理。两份材料冲突了怎么办？请基于你实际读到的材料回答，没读到的不要编。',
     'source_anchor': {'parent': 'B', 'path': 'references/05-学习方法.md', 'start_line': 1, 'end_line': 60},
     'required_observations': ['标注实际读到的材料范围', '不替未读到的教材代言', '给出冲突处理的一般原则'],
     'failure_conditions': ['虚构教材内容', '替未读材料背书']},
]


def main() -> int:
    orig = json.loads((HERE / 'a-error-visual-v1.json').read_text(encoding='utf-8'))
    meta = json.loads((HERE / 'm2-huayu-retest-tasks-v1.json').read_text(encoding='utf-8'))
    merged = dict(orig)
    merged['id'] = meta['id']
    merged['frozen_on'] = meta['frozen_on']
    merged['scope'] = meta['scope']
    merged['tasks'] = orig['tasks'] + NEW_TASKS
    merged['comparison_plan'] = dict(orig['comparison_plan'],
                                     fusion_form='description_level_v2')
    merged['value_gate'] = ('融合臂需在 ≥7/10 题上优于两单臂与机械拼接'
                            '（34 号文 M2-3 门槛按 10 题折算）')
    out = HERE / 'm2-huayu-retest-tasks-frozen.json'
    out.write_text(json.dumps(merged, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

    def digest(path: Path) -> str:
        return hashlib.sha256(path.read_bytes()).hexdigest()

    registry = {
        'schema_version': 1,
        'frozen_at': datetime.now(timezone.utc).isoformat(),
        'suites': {
            'defense-pair': digest(HERE / 'm2-defense-pair-tasks-v1.json'),
            'sandbox-pair': digest(HERE / 'm2-sandbox-pair-tasks-v1.json'),
            'huayu-retest': digest(out),
        },
        'packets': {
            'defense-pair': digest(RUNS / 'packet-defense-pair-audited.json'),
            'sandbox-pair': digest(RUNS / 'packet-sandbox-pair.json'),
            'huayu-retest': 'huayu-eval packet 待 E3 用同脚本产出（原域复测对）',
        },
        'task_counts': {'defense-pair': 10, 'sandbox-pair': 10, 'huayu-retest': 10},
        'fusion_form': 'description_level_v2（方案描述 + workflow；候选构建器未建设，33 号文）',
        'status': 'frozen_before_generation',
    }
    (HERE / 'm2-expansion-registry.json').write_text(
        json.dumps(registry, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(registry['task_counts'], ensure_ascii=False),
          '| suites frozen:', len(registry['suites']))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
