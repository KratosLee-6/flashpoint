"""P6：`response_format` 到底有没有生效？——三次真实调用，一次一个变量。

    python tools/probe-response-format.py

## 为什么要问这个

`app/fusion/evaluations/minimax-spec-audit.txt` 已核实：MiniMax 两份官方规范
一份没有 `response_format`，另一份有但 `type` 枚举只有 `json_schema`，
且写明仅 MiniMax-Text-01 支持。我们用的是 M3，传的是 `json_object`。

**规范怎么写 ≠ 服务端怎么处理。** 本脚本只回答后半句。

## 三次调用的设计（只变一个变量）

| 次 | 传什么 | 想看到什么 |
|---|---|---|
| A | `{"type":"json_object"}`（我们现在传的） | 若服务端认这个值，输出应是 JSON；否则行为与 C 无异 |
| B | `{"type":"json_schema","json_schema":{...}}`（规范里的合法写法，**故意与提示词矛盾**） | 若 schema 生效，输出会服从 schema；**若输出服从提示词，说明 schema 没生效** |
| C | 完全不传 `response_format` | 对照组 |

B 的提示词与 schema **故意冲突**是整个探针的关键：
提示词要求 `{"city":"..."}`，schema 只允许 `{"population":整数}`。
两者不可能同时满足，看输出服从谁就知道有没有约束。

**只做诊断，不改默认路径。**
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from _key import load_key                                   # noqa: E402
from app.fusion import providers                            # noqa: E402
from app.fusion.engine import request_model                 # noqa: E402

ENDPOINT = 'https://api.minimax.cn/v1/chat/completions'
MODEL = 'MiniMax-M3'
DEST = Path(__file__).resolve().parents[1] / 'app' / 'fusion' / 'evaluations' / 'response-format-probe.json'

#: 提示词要求的形状
PROMPT_USER = ('用 JSON 回答：北京的常住人口大约是多少？'
               '只输出一个 JSON 对象，且只含 key "city"（字符串，值为 "北京"）'
               '和 key "note"（任意字符串）。不要输出别的 key。')
#: schema 要求的形状——与提示词**故意冲突**
CONFLICT_SCHEMA = {
    'name': 'population_only',
    'schema': {'type': 'object',
               'properties': {'population': {'type': 'integer'}},
               'required': ['population'],
               'additionalProperties': False},
}

CASES = [
    ('A_json_object', {'type': 'json_object'},
     '我们现在传的值。规范里 type 枚举没有它。'),
    ('B_json_schema', {'type': 'json_schema', 'json_schema': CONFLICT_SCHEMA},
     '规范里的合法写法，但 schema 与提示词故意冲突。'),
    ('C_none', None,
     '对照组：完全不传。'),
]


def first_json_shape(text: str):
    """只报顶层 key 与类型，不报值——值可能是模型编的，没必要看。"""
    s = (text or '').strip()
    if s.startswith('```'):
        s = s.split('\n', 1)[-1]
        s = s.rsplit('```', 1)[0]
    try:
        obj = json.loads(s)
    except Exception:
        head = s[:120].replace('\n', ' ')
        return None, head
    if not isinstance(obj, dict):
        return type(obj).__name__, None
    return {k: type(v).__name__ for k, v in obj.items()}, None


def main() -> int:
    key = load_key()
    if not key:
        print('缺少密钥（只从环境变量或本地文件读）')
        return 1

    wire = [{'role': 'user', 'content': PROMPT_USER}]
    records = []
    for name, response_format, why in CASES:
        extra = {}
        if response_format is not None:
            extra['response_format'] = response_format
        if 'thinking' in extra:
            extra.pop('thinking')
        extra.setdefault('thinking', {'type': 'disabled'})
        _h, body, _u = providers.build_request(
            'openai', wire, MODEL, 2048, extra, endpoint=ENDPOINT)
        t0 = time.time()
        rec = {'case': name, 'sent_response_format': response_format, 'why': why}
        try:
            raw = request_model(ENDPOINT, key, body, 300)
        except Exception as exc:
            rec.update(outcome='error', detail='%s: %s' % (type(exc).__name__, exc)[:300])
            print('%-14s -> 报错  %s' % (name, rec['detail'][:90]), flush=True)
            records.append(rec)
            continue
        text = providers.parse_response('openai', raw)['text']
        keys, head = first_json_shape(text)
        rec.update(outcome='ok',
                   elapsed=round(time.time() - t0, 1),
                   chars=len(text),
                   finish=raw['choices'][0].get('finish_reason'),
                   top_level=keys,
                   raw_head=None if keys else head)
        print('%-14s -> %s  %.1fs  %d 字  finish=%s  顶层=%s'
              % (name, rec['outcome'], rec['elapsed'], rec['chars'],
                 rec['finish'], keys if keys else (head or '')[:60]), flush=True)
        records.append(rec)

    verdict = None
    a = next((r for r in records if r['case'] == 'A_json_object'), {})
    b = next((r for r in records if r['case'] == 'B_json_schema'), {})
    c = next((r for r in records if r['case'] == 'C_none'), {})
    if a.get('outcome') == 'ok' and c.get('outcome') == 'ok':
        if a.get('top_level') == c.get('top_level'):
            verdict = ('A 与 C 顶层形状一致 → **json_object 没有产生额外约束**，'
                       '与规范「type 枚举无此值」相符')
    if b.get('outcome') == 'ok' and b.get('top_level') is not None:
        obeys_schema = 'population' in (b['top_level'] or {})
        obeys_prompt = ('city' in (b['top_level'] or {})
                        or 'note' in (b['top_level'] or {}))
        if obeys_schema and not obeys_prompt:
            verdict = ((verdict or '') + ' ｜ B 服从 schema 不服从提示词 '
                       '→ **json_schema 生效了**').strip(' ｜')
        elif obeys_prompt and not obeys_schema:
            verdict = ((verdict or '') + ' ｜ B 服从提示词不服从 schema '
                       '→ **json_schema 没有生效**').strip(' ｜')

    out = {'when': '2026-10-05', 'endpoint': ENDPOINT, 'model': MODEL,
           'prompt': PROMPT_USER, 'conflicting_schema': CONFLICT_SCHEMA,
           'cases': CASES and [{'case': c[0], 'sent': c[1], 'why': c[2]}
                               for c in CASES],
           'records': records, 'verdict': verdict or '三次里信息不足，见 records'}
    DEST.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding='utf-8')
    print('\n判读：%s' % out['verdict'])
    print('留档 → %s' % DEST.name)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
