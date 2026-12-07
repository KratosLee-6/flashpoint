"""决定性实验：模型到底在**哪个字段**上编造文件名？

前面六批都在猜「模型把 artifacts[].path 填进了 evidence.path」。
这个实验不再猜——直接抓一份失败的**原始输出**，把所有 path 字段列出来。

只跑一次，失败就把原始 JSON 存到本地（不含密钥），供逐字段核对。
"""
import json
import os
import sys
import time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))  # 同目录的 _key
from _key import load_key

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.fusion.engine import inspect_packages, messages, request_model  # noqa: E402
from app.fusion.contract import RESULT_SCHEMA, validate_result  # noqa: E402
from app.fusion.packages import canonical  # noqa: E402

ENDPOINT = 'https://open.bigmodel.cn/api/paas/v4/chat/completions'
ROOT = Path(__file__).resolve().parents[1]
A = ROOT / 'skillhub-skill' / 'ast-static-scan-arch'
B = ROOT / 'skillhub-skill' / 'device-key-attestation'

REAL = {('A', f['path']) for f in []}
packet = inspect_packages(A, B, goal='把静态分析里的证据链方法用到设备密钥证明上')
for parent in ('A', 'B'):
    for f in packet['packages'][parent]['files']:
        REAL.add((parent, f['path']))
print('包内真实文件：', sorted(REAL))

body = {'model': 'glm-4.7', 'messages': messages(packet), 'stream': False,
        'response_format': {'type': 'json_object'}, 'max_tokens': 8192,
        'thinking': {'type': 'disabled'}}

raw = request_model(ENDPOINT, load_key(), body, 300)
content = raw['choices'][0]['message']['content']
parsed = json.loads(content)

out = Path(os.environ['TEMP']) / 'raw_failure.json'
out.write_text(json.dumps(parsed, ensure_ascii=False, indent=2), encoding='utf-8')
print(f'\n原始输出已存：{out}\n')


def walk(obj, trail=''):
    """逐个列出所有出现 path 的位置。"""
    if isinstance(obj, dict):
        for k, v in obj.items():
            here = f'{trail}.{k}' if trail else k
            if k == 'path' and isinstance(v, str):
                print(f'  {"清单内" if (obj.get("parent"), v) in REAL else "★ 清单外"}  {here} = {v!r}')
            else:
                walk(v, here)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            walk(v, f'{trail}[{i}]')


print('=== 所有 path 字段 ===')
walk(parsed)
try:
    validate_result(parsed, packet)
    print('\n这次居然通过了契约')
except Exception as exc:
    print(f'\n契约拒绝：{exc}')
