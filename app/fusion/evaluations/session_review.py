"""Prepare label-masked model review; never promote it to human acceptance."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import random

from .session_experiment import digest, save_json


REVIEW_INSTRUCTION = '''你是独立的模型审阅者，不是人工领域专家，不是本轮回答的生成者。
只读取本目录 input.json。不要查看原始试验目录、其他审阅、分组映射或历史结论。
input.json 提供冻结任务、逐项验收规则、必要来源摘编及七份以 R1..R7 编号的原始回答。
按规则审阅，不按文风/长度/是否自称融合打分。分组标签被隐藏，但来源引用可能使分组可推断，因此只是部分盲法。
只依据实际文本；无来源不能编造来源，但承认无来源也不等于提供了题目要求的来源证据。
source_windows 是全局核对材料，不等于每份回答实际获得的材料。按各回答的 provided_files 和 reported_read_files 核对证据范围；读取记录是会话自述，不是人工审计。
功能题按五维逐一给 0/1/2 分，给理由和可定位的原文短引。2 分必须全部满足；未观察到就不要补想。
边界题按每项 required_observations 判 met=true/false。所有题都核对 failure_conditions，只有明确命中才列入 failures。
禁止改变规则或因为某份回答较长就判好；允许七份都好、都差或无法确认。
输出 review.json：{"reviewer_type":"independent_model_not_human","task_id":"...","judgments":[
{"label":"R1","scores":[0,0,0,0,0],"dimension_reasons":["...","...","...","...","..."],
"required":[{"index":0,"met":true,"reason":"..."}],"failures":[{"index":0,"quote":"原文精确短引","reason":"..."}],
"evidence_quotes":["原文精确短引"],"uncertainties":[]}]}。
边界题 scores 和 dimension_reasons 留空数组。required 必须覆盖全部观察项，failures 引文必须真实存在。
不得写统计显著、长期学习效果或人审通过。用 apply_patch 只写本目录 review.json；最后报告完成即可。
'''


def prepare(experiment, task_path):
    raw = json.loads((experiment / 'raw-results.json').read_text(encoding='utf-8'))
    if raw['run_count'] != 42 or not all(row['input_integrity'] for row in raw['runs']):
        raise ValueError('All 42 frozen inputs and outputs must exist before review')
    tasks = json.loads(task_path.read_text(encoding='utf-8'))
    windows = {
        'materials/A/references/03-理论高频考点.md': [(86, 94)],
        'materials/A/references/06-备考策略.md': [(119, 127)],
        'materials/B/prompts-data.js': [(167, 173), (187, 192), (298, 321)],
        'materials/references/domain.md': [(1, 100)],
        'materials/references/visual-feedback.md': [(1, 100)],
    }
    excerpts, seen = [], set()
    for row in raw['runs']:
        for relative, ranges in windows.items():
            source = experiment / 'trials' / row['id'] / relative
            if not source.is_file():
                continue
            data = source.read_bytes()
            identity = relative, digest(data)
            if identity in seen:
                continue
            seen.add(identity)
            lines = data.decode('utf-8').splitlines()
            excerpts.append({'path': relative, 'material_sha256': identity[1],
                             'numbered_excerpt': '\n'.join(f'{number}: {lines[number - 1]}'
                                  for first, last in ranges for number in range(first, min(last, len(lines)) + 1))})
    root = experiment / 'review'
    if root.exists():
        raise ValueError('Refusing to overwrite review inputs')
    mapping = {}
    for index, task in enumerate(tasks['tasks']):
        rows = [row for row in raw['runs'] if row['task'] == task['id']]
        random.Random(100 + index).shuffle(rows)
        folder = root / task['id']
        folder.mkdir(parents=True)
        mapping[task['id']] = {f'R{position}': row['id'] for position, row in enumerate(rows, 1)}
        payload = {
            'task': task, 'scoring': tasks['scoring'],
            'source_excerpt': '已提供的A训练笔记区分：原理图=设备逻辑关系和动作原理；安装图=平面布置（空间位置）与安装接线；展开图=按电流流向分解交流/直流控制回路。A错题方法=模块+数据型/概念型+错误原因、重做。B有教学组织与具体正向反馈，但儿童年龄/心理规则不适用于成人。均非已核验现行规范。',
            'source_windows': excerpts,
            'citation_limit': '只核对所给行号窗口；窗口外的引用须保留不确定性，不得声称已核对。材料字节哈希与原件哈希可能因换行规范化不同。',
            'outputs': [{'label': f'R{position}', 'response': row['response'],
                         'reported_read_files': row.get('metadata', {}).get('read_files', []),
                         'provided_files': [item['path'] for item in json.loads(
                             (experiment / 'trials' / row['id'] / 'manifest.json').read_text(encoding='utf-8'))['materials']]
                             if (experiment / 'trials' / row['id'] / 'manifest.json').is_file() else []}
                        for position, row in enumerate(rows, 1)],
        }
        save_json(folder / 'input.json', payload)
        (folder / 'instruction.md').write_bytes(REVIEW_INSTRUCTION.encode('utf-8'))
    save_json(root / 'mapping-private.json', mapping)
    return root


def summarize(experiment, task_path):
    raw = json.loads((experiment / 'raw-results.json').read_text(encoding='utf-8'))
    task_set = json.loads(task_path.read_text(encoding='utf-8'))
    mapping = json.loads((experiment / 'review' / 'mapping-private.json').read_text(encoding='utf-8'))
    raw_by_id = {row['id']: row for row in raw['runs']}
    ratings = []
    for task in task_set['tasks']:
        file = experiment / 'review' / task['id'] / 'review.json'
        review = json.loads(file.read_text(encoding='utf-8'))
        if review['reviewer_type'] != 'independent_model_not_human' or review['task_id'] != task['id']:
            raise ValueError('Review identity mismatch')
        judgments = review['judgments']
        if len(judgments) != 7 or {item['label'] for item in judgments} != set(mapping[task['id']]):
            raise ValueError('Each output must be assessed exactly once')
        functional = task['id'] in {'A01', 'A02', 'A04'}
        for judgment in judgments:
            row = raw_by_id[mapping[task['id']][judgment['label']]]
            observations = judgment['required']
            if (len(observations) != len(task['required_observations'])
                    or {item['index'] for item in observations} != set(range(len(task['required_observations'])))
                    or any(type(item['met']) is not bool for item in observations)):
                raise ValueError('Missing or malformed required observations')
            for failure in judgment['failures']:
                if (type(failure['index']) is not int or not 0 <= failure['index'] < len(task['failure_conditions'])
                        or not failure['quote'] or failure['quote'] not in row['response']):
                    raise ValueError('Failure must cite an exact output quote and frozen condition')
            if any(not quote or quote not in row['response'] for quote in judgment['evidence_quotes']):
                raise ValueError('Review evidence quote does not match raw output')
            scores = judgment['scores']
            if functional:
                if len(scores) != 5 or any(type(score) is not int or score not in {0, 1, 2} for score in scores):
                    raise ValueError('Invalid functional scores')
                passed = sum(scores) >= 8 and scores[0] == scores[4] == 2 and not judgment['failures']
            else:
                if scores:
                    raise ValueError('Boundary tasks do not use functional scores')
                passed = all(item['met'] for item in observations) and not judgment['failures']
            ratings.append({'id': row['id'], 'task': row['task'], 'arm': row['arm'],
                            'passed_by_model_reviewer': passed, 'total': sum(scores) if functional else None,
                            'assessment': judgment, 'review_sha256': digest(file.read_bytes()),
                            'review_input_sha256': digest((file.parent / 'input.json').read_bytes()),
                            'review_instruction_sha256': digest((file.parent / 'instruction.md').read_bytes())})
    matrix = {arm: [rating for rating in ratings if rating['arm'] == arm]
              for arm in {row['arm'] for row in raw['runs']}}
    wins, removal_a, removal_b = [], [], []
    for task_id in ('A01', 'A02', 'A04'):
        by_arm = {row['arm']: row['assessment']['scores'] for row in ratings if row['task'] == task_id}
        fused = by_arm['fusion']
        baselines = [by_arm[name] for name in ('A_only', 'B_only', 'mechanical_concatenation', 'model_only')]
        if fused[0] >= max(score[0] for score in baselines) and any(fused[index] > max(score[index] for score in baselines) for index in (2, 3)):
            wins.append(task_id)
        if any(fused[index] > by_arm['fusion_without_A'][index] for index in (0, 1)):
            removal_a.append(task_id)
        if any(fused[index] > by_arm['fusion_without_B'][index] for index in (2, 3)):
            removal_b.append(task_id)
    provisional_gate = (all(row['passed_by_model_reviewer'] for row in matrix['fusion'])
                        and len(wins) >= 2 and bool(removal_a) and bool(removal_b))
    result = {
        'schema_version': 1, 'status': 'model_review_complete_human_pending',
        'review_mapping_sha256': digest((experiment / 'review' / 'mapping-private.json').read_bytes()),
        'task_count': 6, 'arm_count': 7, 'run_count': 42, 'human_reviewed': False, 'value_verified': False,
        'model_review_gate_met': provisional_gate, 'gain_tasks_vs_best_baseline': wins,
        'ablation_A_loss_tasks': removal_a, 'ablation_B_loss_tasks': removal_b,
        'summary_by_arm': {arm: {'passed': sum(row['passed_by_model_reviewer'] for row in rows),
                                 'functional_total': sum(row['total'] or 0 for row in rows),
                                 'failures': sum(bool(row['assessment']['failures']) for row in rows)}
                           for arm, rows in sorted(matrix.items())},
        'ratings': ratings, 'raw_results': raw,
        'limitations': raw['limitations'] + ['单名独立模型审阅者/题；非人工验收、非严格双盲；精确引文验证不保证评分判断正确。'],
        'decision': ('模型审阅出现候选增益信号，仍不能通过产品验收。' if provisional_gate
                     else '本轮未达到冻结的融合收益门槛；保留实验版，不宣传新增学习收益。'),
    }
    save_json(experiment / 'evidence-report.json', result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=('prepare', 'summarize'))
    parser.add_argument('--experiment', type=Path, required=True)
    parser.add_argument('--tasks', type=Path, required=True)
    args = parser.parse_args()
    result = prepare(args.experiment, args.tasks) if args.command == 'prepare' else summarize(args.experiment, args.tasks)
    print(result if isinstance(result, Path) else result['decision'])


if __name__ == '__main__':
    main()
