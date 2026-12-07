#!/usr/bin/env python3
"""E5：跑批完成后的对照材料生成 + 模型辅助初评。

产出（全部进 experiment-<pair>/review/）：
  blind-review.md   —— 盲评对照表（每题各臂回答并排、臂名打乱为 A/B/C/D/E/F/G 编号）
  model-prejudge.json —— glm-4.7 按 preregistered 评分点的初评（仅辅助，不替代人审）
  progress.json      —— 收集统计

    python app/fusion/evaluations/m2_review.py <pair>
"""
from __future__ import annotations

import json
import os
import secrets
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUNS = HERE.parent.parent / '.fusion-runs' / '2026-09-25-m2-expansion'
ARMS = ('A_only', 'B_only', 'mechanical_concatenation', 'model_only',
        'fusion', 'fusion_without_A', 'fusion_without_B')
ARM_LABELS = {arm: chr(ord('K') + i) for i, arm in enumerate(ARMS)}   # K L M N O P Q

SUITE = {
    'defense-pair': HERE / 'm2-defense-pair-tasks-v1.json',
    'sandbox-pair': HERE / 'm2-sandbox-pair-tasks-v1.json',
    'huayu-retest': HERE / 'm2-huayu-retest-tasks-frozen.json',
}


def collect(pair: str) -> dict:
    exp = RUNS / f'experiment-{pair}'
    protocol = json.loads((exp / 'protocol.json').read_text(encoding='utf-8'))
    suite = json.loads(SUITE[pair].read_text(encoding='utf-8'))
    tasks = {t['id']: t for t in suite['tasks']}
    by_task: dict[str, dict] = {}
    for trial in protocol['trials']:
        folder = exp / 'trials' / trial['id']
        resp = folder / 'response.md'
        if not resp.exists():
            continue
        by_task.setdefault(trial['task'], {})[trial['arm']] = {
            'trial': trial['id'], 'text': resp.read_text(encoding='utf-8'),
        }
    return {'protocol': protocol, 'tasks': tasks, 'by_task': by_task,
            'exp': exp, 'total': len(protocol['trials']),
            'done': sum(len(v) for v in by_task.values())}


def blind_table(pair: str, data: dict) -> Path:
    """生成盲评对照表：臂名替换为盲代号，每题并排。"""
    # secrets.systemRandom 消除可预测性（防止评分者推测试探映射）。
    arms_shuffled = list(ARMS)
    secrets.SystemRandom().shuffle(arms_shuffled)
    mapping = {arm: chr(ord('K') + i) for i, arm in enumerate(arms_shuffled)}
    lines = [f'# 盲评对照 · {pair}', '',
             f'盲代号对应关系封存于 review/blind-key.json（评分完成后核对）。', '']
    for tid, task in data['tasks'].items():
        arms = data['by_task'].get(tid, {})
        if not arms:
            continue
        lines.append(f'## {tid} · {task["name"]}')
        lines.append(f'**任务**：{task["input"]}')
        lines.append(f'**评分点**：{"；".join(task["required_observations"])}')
        lines.append('')
        for arm in ARMS:
            r = arms.get(arm)
            if not r:
                lines.append(f'### 盲代号 {mapping[arm]}（{arm}）—— 缺回答')
                continue
            lines.append(f'### 盲代号 {mapping[arm]}')
            lines.append(r['text'])
            lines.append('')
    out = data['exp'] / 'review'
    out.mkdir(exist_ok=True)
    (out / 'blind-review.md').write_text('\n'.join(lines), encoding='utf-8')
    (out / 'blind-key.json').write_text(
        json.dumps(mapping, ensure_ascii=False, indent=2), encoding='utf-8')
    return out / 'blind-review.md'


def model_prejudge(pair: str, data: dict) -> Path | None:
    """glm-4.7 按 preregistered 评分点对每题各臂打分（辅助初评，非验收）。"""
    key_file = os.environ.get('M2_KEY_FILE', r'E:\工作\01_业务\【汐构科技】\APP或插件\Zcode.txt')
    key = Path(key_file).read_text(encoding='utf-8-sig').strip()
    mapping = json.loads((data['exp'] / 'review' / 'blind-key.json').read_text(encoding='utf-8'))
    results = {}
    for tid, task in data['tasks'].items():
        arms = data['by_task'].get(tid, {})
        if len(arms) < len(ARMS):
            continue
        sections = []
        for arm in ARMS:
            r = arms.get(arm)
            body = r['text'][:4000] if r else '（缺回答）'
            sections.append(f"【回答 {mapping[arm]}】\n{body}")
        prompt = (
            '你是评分助手。按预登记评分点对各回答打分。评分维度（每维 0-2 分）：\n'
            + '；'.join(task['required_observations'])
            + '\n\nfailure_conditions（命中即该维 0 分并标记）：\n'
            + '；'.join(task['failure_conditions'])
            + '\n\n回答如下：\n' + '\n\n'.join(sections)
            + '\n\n输出 JSON：{"scores": {"<盲代号>": {"total": 0-10, "dim": [5 个 0-2], '
              '"failures": [命中的 failure_condition], "reason": "一句话依据"}}}')
        body = {'model': 'glm-4.7', 'stream': False, 'max_tokens': 4096,
                'thinking': {'type': 'disabled'},
                'response_format': {'type': 'json_object'},
                'messages': [{'role': 'user', 'content': prompt}]}
        req = urllib.request.Request(
            'https://open.bigmodel.cn/api/paas/v4/chat/completions',
            data=json.dumps(body).encode('utf-8'),
            headers={'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json'})
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            with opener.open(req, timeout=290) as r:
                d = json.loads(r.read().decode())
            parsed = json.loads(d['choices'][0]['message']['content'])
            results[tid] = parsed.get('scores', parsed)
            print(f'  初评 {tid}: ok')
        except Exception as e:
            results[tid] = {'error': f'{type(e).__name__}: {str(e)[:80]}'}
            print(f'  初评 {tid}: FAIL')
    out = data['exp'] / 'review' / 'model-prejudge.json'
    out.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding='utf-8')
    return out


def main() -> int:
    pair = sys.argv[1] if len(sys.argv) > 1 else 'defense-pair'
    data = collect(pair)
    print(f"{pair}: {data['done']}/{data['total']} 已收集")
    if data['done'] < data['total']:
        print('跑批未完成——先补跑再生成盲评')
        return 1
    table = blind_table(pair, data)
    print('盲评表:', table)
    out = model_prejudge(pair, data)
    print('模型初评:', out)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
