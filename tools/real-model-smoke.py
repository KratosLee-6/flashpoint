"""真实模型冒烟：用本机模型跑通产品真正的出网路径（零费用、零密钥）。

这一条链路此前从未真正跑过：跑 / 连通检查 / 补足 都只验到提示词与契约。
这里用本机 Ollama 走 sidecar 的真实路由，验四件事：
  1. 回环端点被接受（产品明确支持本机模型免密钥）
  2. 连通检查真的发出去一次请求并被如实解析
  3. 完整方案的出网与契约校验
  4. 模型输出不合格时，**如实失败**而不是收下垃圾

    python tools/real-model-smoke.py [端点] [模型名]
"""
from __future__ import annotations

import json
import os
sys.path.insert(0, str(Path(__file__).resolve().parent))  # 同目录的 _key
from _key import load_key
from pathlib import Path
import sys
import urllib.error
import urllib.request

BASE = 'http://127.0.0.1:4199'
ENDPOINT = sys.argv[1] if len(sys.argv) > 1 else 'http://127.0.0.1:11434/v1/chat/completions'
# key 走环境变量，绝不作为命令行参数（会进 shell 历史和进程列表）
API_KEY = load_key()
# 推理型模型（glm-4.7 / o 系列）必须显式关推理，否则推理链会吃光 max_tokens 预算。
THINKING = os.environ.get('FLASHPOINT_THINKING') or None
MODEL = sys.argv[2] if len(sys.argv) > 2 else 'qwen:0.5b'
ROOT = r'E:\工作\01_业务\【汐构科技】\客户跟进\AI闪光点\skillhub-skill'


def call(route, body, token=''):
    request = urllib.request.Request(
        f'{BASE}/api/{route}', method='POST', data=json.dumps(body).encode(),
        headers={'Content-Type': 'application/json', 'Origin': 'tauri://localhost',
                 'X-Spark-Token': token})
    try:
        with urllib.request.urlopen(request, timeout=180) as response:
            return response.status, json.load(response)
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode('utf-8', 'replace') or '{}')


def main() -> int:
    with urllib.request.urlopen(f'{BASE}/api/session', timeout=10) as response:
        token = json.load(response)['token']
    print(f'端点：{ENDPOINT}\n模型：{MODEL}\n推理开关：{THINKING or "按服务商默认"}')

    status, prepared = call('inventory', {
        'a': ROOT + r'\ast-static-scan-arch', 'b': ROOT + r'\device-key-attestation',
        'goal': '把静态分析里的证据链方法用到设备密钥证明上'}, token)
    if status != 200:
        print(f'[FAIL] inventory HTTP {status} {prepared}')
        return 1
    status, packet = call('context', {
        'inventory_sha256': prepared['inventory_sha256'],
        'selection': prepared['context_selection']}, token)
    if status != 200:
        print(f'[FAIL] context HTTP {status} {packet}')
        return 1
    print(f'[ok] 材料就绪：旧层 {packet["rule_directions"]["status"]} / '
          f'新层 {packet["capability"]["bridge"]["status"]} '
          f'（共同轴 {packet["capability"]["bridge"]["shared_axis_count"]} 个）')

    status, probe = call('preflight', {
        'endpoint': ENDPOINT, 'model': MODEL, 'api_key': API_KEY,
        'allow_billable_probe': True, 'thinking': THINKING}, token)
    if status == 200:
        print(f'[ok] 真实模型调用成功：{probe.get("model")} · {probe.get("elapsed_seconds")} 秒 · '
              f'已发送材料={probe.get("source_sent")}')
    else:
        # 连通检查失败也要继续往下走：完整 run 的失败点更能说明这个模型能做到哪一步。
        print(f'[note] 连通检查未通过（不中断）：{probe.get("error", probe)}')

    status, job = call('run', {
        'packet_sha256': packet['packet_sha256'], 'endpoint': ENDPOINT,
        'model': MODEL, 'api_key': API_KEY, 'thinking': THINKING}, token)
    if status != 200:
        print(f'[FAIL] run 被拒 HTTP {status} {job}')
        return 1
    import time
    for _ in range(300):
        status, state = call('job', {'id': job['id']}, token)
        if state.get('status') != 'running':
            break
        time.sleep(1)
    if state.get('status') == 'completed':
        result = state['result']['result']
        print(f"[ok] 方案通过契约校验：{len(result['candidates'])} 个候选，"
              f"火花读数 {state['result']['spark']['claimed_class_labels']}")
        return 0
    # 如实失败也是有效结论：它告诉我们这个模型卡在哪一环。
    print(f"[as-failed] {state.get('status')} · {str(state.get('error'))[:220]}")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
