"""循环抓取「产出处文件名被写断」的样本——抓到一个就能定论。

单次采样未必复现（2026-10-01 第七批的 6 次里只有 3 次截断）。
每次都打印关键判据：finish_reason、completion_tokens、content 长度、
该路径在原始文本中的位置。命中截断即停。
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

ENDPOINT = 'https://open.bigmodel.cn/api/paas/v4/chat/completions'
ROOT = Path(__file__).resolve().parents[1]
A = ROOT / 'skillhub-skill' / 'ast-static-scan-arch'
B = ROOT / 'skillhub-skill' / 'device-key-attestation'
LIMIT = int(sys.argv[1]) if len(sys.argv) > 1 else 5

packet = inspect_packages(A, B, goal='把静态分析里的证据链方法用到设备密钥证明上')
wire = messages(packet)

for n in range(1, LIMIT + 1):
    body = {'model': 'glm-4.7', 'messages': wire, 'stream': False,
            'response_format': {'type': 'json_object'}, 'max_tokens': 8192,
            'thinking': {'type': 'disabled'}}
    raw = request_model(ENDPOINT, load_key(), body, 300)
    choice = raw['choices'][0]
    content = choice['message']['content']
    usage = raw.get('usage', {})
    try:
        parsed = json.loads(content)
    except Exception as exc:
        print(f'#{n} JSON 解析失败：{exc}（content 末尾 {content[-60:]!r}）', flush=True)
        continue

    paths = [art.get('path', '') for c in parsed.get('candidates', []) for art in c.get('artifacts', [])]
    truncated = [p for p in paths if p.endswith('.') or not Path(p).suffix]
    print(f'#{n} finish={choice.get("finish_reason")} '
          f'tok={usage.get("completion_tokens")} 字符={len(content)} '
          f'路径 {len(paths)} 个，截断 {len(truncated)} 个', flush=True)

    if truncated:
        print('\n=== 抓到了 ===')
        print('usage 全量：', usage)
        print(f'content 末尾 120：{content[-120:]!r}')
        for p in truncated:
            frag = json.dumps(p, ensure_ascii=False)
            at = content.find(frag)
            print(f'  截断路径 {p!r}')
            print(f'      长度 {len(p)}  原始片段 {frag}')
            print(f'      在 content 中的位置 {at} / {len(content)}'
                  f'{"  ← 靠近尾部" if at > len(content) * 0.8 else "  ← 不在尾部"}')
        # 关键：**把该候选所有产物的 path + purpose 一起打出来**。
        # 补推断白名单必须按真实措辞补——「名字里有 schema 就该是 .json」是猜，不是依据。
        print('\n  === 该候选的全部产物（补白名单要用的真实依据）===')
        for ci, cand in enumerate(parsed.get('candidates', [])):
            for ai, art in enumerate(cand.get('artifacts', [])):
                mark = '★' if art.get('path', '') in truncated else ' '
                print(f'   {mark} [{ci}][{ai}] path={art.get("path", "")!r}')
                print(f'        purpose={art.get("purpose", "")!r}')
        # 关键：把截断点附近的原文打出来
        first = min((content.find(json.dumps(p, ensure_ascii=False)) for p in truncated),
                    default=0)
        if first > 0:
            print(f'  该处前后文：{content[max(0, first-70):first+90]!r}')
        break
    time.sleep(1)
else:
    print('\n本轮未复现截断。')
