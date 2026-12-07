"""一次性连通性探针：只测「这个模型今天能不能回话」，不碰产品代码。

绝不打印 key：key 从环境变量 FLASHPOINT_API_KEY 读，只进请求头。
"""
import json
import os
sys.path.insert(0, str(Path(__file__).resolve().parent))  # 同目录的 _key
from _key import load_key
from pathlib import Path
import time
import urllib.error
import urllib.request

ENDPOINT = 'https://open.bigmodel.cn/api/paas/v4/chat/completions'
KEY = load_key()


def call(model, thinking, prompt='只回答一个词：就绪'):
    body = {'model': model, 'messages': [{'role': 'user', 'content': prompt}], 'max_tokens': 64}
    if thinking is not None:
        body['thinking'] = {'type': thinking}
    req = urllib.request.Request(ENDPOINT, data=json.dumps(body).encode(),
                                 headers={'Authorization': 'Bearer ' + KEY, 'Content-Type': 'application/json'})
    start = time.time()
    try:
        with urllib.request.urlopen(req, timeout=120) as response:
            data = json.load(response)
        choice = data['choices'][0]
        used = data.get('usage', {})
        return (f"{model:16s} thinking={str(thinking):8s} {time.time() - start:6.1f}s "
                f"finish={choice.get('finish_reason')} "
                f"tok={used.get('completion_tokens')} "
                f"content={choice['message'].get('content', '')[:30]!r}")
    except urllib.error.HTTPError as exc:
        detail = ''
        try:
            detail = json.load(exc).get('error', {}).get('message', '')[:110]
        except Exception:
            detail = exc.read()[:110].decode('utf-8', 'replace')
        return f'{model:16s} thinking={str(thinking):8s} FAIL HTTP {exc.code} {detail}'
    except Exception as exc:
        return f'{model:16s} thinking={str(thinking):8s} FAIL {type(exc).__name__} {str(exc)[:110]}'


if __name__ == '__main__':
    for model, thinking in [('glm-4.7', 'disabled'), ('glm-4.7', None),
                            ('glm-4.5-air', None), ('glm-5.3-flash', None)]:
        print(call(model, thinking), flush=True)
