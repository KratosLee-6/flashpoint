"""查「产出处文件名被写断」的真实机制——**看原始输出，不猜**。

2026-10-01 的教训：六批都在没有原始输出的情况下猜，方向从一开始就错了。
本脚本抓一份原始输出，把 artifacts 的**原始字符串**连同它在 JSON 里的
字节位置一起打出来：长度、末尾 repr、是否等于内容里的某个前缀。

关键要区分两种可能：
  A. 模型就写了 `auth_audit_rules.`（内容里本来就没有扩展名）
  B. 模型写了完整的 `auth_audit_rules.py`，但输出在某处被截短（内容里有、但 JSON 收尾异常）
"""
import json
import os
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))  # 同目录的 _key
from _key import load_key

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.fusion.engine import inspect_packages, messages, request_model  # noqa: E402

ENDPOINT = 'https://open.bigmodel.cn/api/paas/v4/chat/completions'
ROOT = Path(__file__).resolve().parents[1]
A = ROOT / 'skillhub-skill' / 'ast-static-scan-arch'
B = ROOT / 'skillhub-skill' / 'device-key-attestation'

packet = inspect_packages(A, B, goal='把静态分析里的证据链方法用到设备密钥证明上')
body = {'model': 'glm-4.7', 'messages': messages(packet), 'stream': False,
        'response_format': {'type': 'json_object'}, 'max_tokens': 8192,
        'thinking': {'type': 'disabled'}}

raw = request_model(ENDPOINT, load_key(), body, 300)
choice = raw['choices'][0]
content = choice['message']['content']
usage = raw.get('usage', {})

print('finish_reason   :', choice.get('finish_reason'))
print('usage           :', {k: v for k, v in usage.items() if 'token' in k})
print('content 字符数  :', len(content))
print('content 字节数  :', len(content.encode('utf-8')))
print('content 末尾 80 :', repr(content[-80:]))
print()

parsed = json.loads(content)
print('=== artifacts 原始字符串 ===')
for ci, cand in enumerate(parsed.get('candidates', [])):
    for ai, art in enumerate(cand.get('artifacts', [])):
        p = art.get('path', '')
        print(f'  candidates[{ci}].artifacts[{ai}].path')
        print(f'      长度 {len(p)}  末尾字符 {p[-1]!r}')
        print(f'      值   {p!r}')
        print(f'      原始 JSON 片段 {json.dumps(p, ensure_ascii=False)}')
print()
print('=== 该候选在原始文本里的位置（看是否在尾部）===')
for cand in parsed.get('candidates', []):
    for art in cand.get('artifacts', []):
        frag = json.dumps(art.get('path', ''), ensure_ascii=False)
        at = content.find(frag)
        print(f'  {frag[:40]:44s} 位置 {at} / 总长 {len(content)}'
              f'{"  ← 靠近尾部" if at > len(content) * 0.8 else ""}')
