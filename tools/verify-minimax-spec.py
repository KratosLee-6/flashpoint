"""核一条会推翻前提的说法：MiniMax 的 OpenAI 兼容端到底认不认 response_format。

    python tools/verify-minimax-spec.py

子 Agent 报告称：官方 OpenAPI 规范 `ChatCompletionReq` 的 properties 里
没有 `response_format`。如果属实，我们过去两周一直在传的
`response_format={"type":"json_object"}` 可能**从未生效过**。

本脚本只报告事实：字段在不在、properties 到底有哪些、上限是多少。
不下结论说「一定被丢弃」——那是需要实测的事。
"""
from __future__ import annotations

import json
import sys
import urllib.request

sys.stdout.reconfigure(encoding='utf-8')

SPECS = [
    ('英文站 ChatCompletionReq',
     'https://platform.minimax.io/docs/api-reference/text/api/openapi-chat-openai.json'),
    ('中文站 全量规范',
     'https://platform.minimax.cn/docs/api-reference/text/api/openapi.json'),
]
NEEDLES = ('response_format', 'json_object', 'json_schema', 'tools',
           'max_completion_tokens')


def fetch(url: str) -> str:
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode('utf-8', 'replace')


def main() -> int:
    for title, url in SPECS:
        print('=' * 78)
        print('%s\n%s' % (title, url))
        print('=' * 78)
        try:
            raw = fetch(url)
        except Exception as exc:
            print('抓取失败：%s: %s' % (type(exc).__name__, exc))
            print()
            continue
        print('抓到 %d 字节' % len(raw))
        for n in NEEDLES:
            print('  全文出现 %-22s %d 次' % (n, raw.count(n)))
        try:
            spec = json.loads(raw)
        except json.JSONDecodeError as exc:
            print('  不是合法 JSON：%s' % exc)
            print()
            continue
        schemas = (spec.get('components') or {}).get('schemas') or {}
        req = schemas.get('ChatCompletionReq') or {}
        props = sorted((req.get('properties') or {}).keys())
        print('  ChatCompletionReq.properties（%d 个）：%s' % (len(props), props))
        if 'response_format' in props:
            print('  ** response_format 存在 **')
        else:
            print('  ** ChatCompletionReq 里没有 response_format **')
        for name, sch in schemas.items():
            if 'max_completion_tokens' in (sch.get('properties') or {}):
                t = (sch['properties']['max_completion_tokens'] or {})
                print('  %s.max_completion_tokens: 最大=%s 描述=%s'
                      % (name, t.get('maximum'),
                         (t.get('description') or '')[:120]))
        fr = (req.get('properties') or {}).get('response_format')
        if fr:
            print('  response_format 定义：%s' % json.dumps(fr, ensure_ascii=False)[:600])
        for name, sch in schemas.items():
            props = sch.get('properties') or {}
            if any('json_schema' in k for k in props):
                print('  含 json_schema 的 schema：%s' % name)
                for k, v in props.items():
                    if 'json_schema' in k or k in ('type', 'name'):
                        print('      %s = %s' % (k, json.dumps(v, ensure_ascii=False)[:400]))
        print()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
