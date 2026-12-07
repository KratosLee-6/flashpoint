"""P6-b：`tools` / function-call 是 MiniMax-M3 上**唯一被规范确认存在**的结构化通道。
它到底能不能承担结构化输出？——三次真实调用，一次一个变量。

    python tools/probe-toolcall.py

## 为什么探这个

`response-format-probe.json` 已确认：`response_format` 整族在 M3 上是**空操作**
——`json_object` 与 `json_schema` 都被静默忽略，连报错都没有。

但同一份 OpenAPI 规范的 `ChatCompletionReq.properties` 里**确实有 `tools`**，
且 `function.parameters` 的类型就是 JSON Schema，`finish_reason` 还有独立的
`tool_calls` 取值。**这是规范里确认存在的唯一结构化通道。**

## 三次调用的设计

| 次 | 场景 | 想看到什么 |
|---|---|---|
| A | 必填 + 嵌套 + 数组的**刁钻 schema**，问题需要推理才能答 | arguments 是否是合法 JSON、是否符合 schema、是否真的调用了工具 |
| B | 同 schema，问题**完全不需要外部信息** | 若仍被迫调用，说明是被 schema 逼的；若不调用，说明是模型自主选择 |
| C | 故意让 schema 与问题**无关**（schema 只要 `city`） | 关键判据：**输出服从工具 schema，还是服从问题** |

C 是决定性的：服从 schema = 工具参数受约束；服从问题 = 不受约束。
**约束解码的真正价值在这里显现**——如果它成立，grammar-constrained decoding
就不必自建，供应商已经替我们做了。

## 纪律

- **不改默认路径**，只做诊断。
- **不打印 arguments 全文**（可能是模型编的），只报能否 `json.loads`、
  顶层 key、以及是否符合 schema 的逐项判定。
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
DEST = (Path(__file__).resolve().parents[1] / 'app' / 'fusion' / 'evaluations'
        / 'toolcall-probe.json')

#: 刁钻但完全合理的 schema：必填、嵌套、数组、枚举、整数区间
HARD_SCHEMA = {
    'type': 'object',
    'properties': {
        'city': {'type': 'string'},
        'population': {'type': 'integer', 'minimum': 0},
        'districts': {
            'type': 'array', 'minItems': 1, 'maxItems': 4,
            'items': {
                'type': 'object',
                'properties': {'name': {'type': 'string'},
                               'is_core': {'type': 'boolean'}},
                'required': ['name', 'is_core'],
                'additionalProperties': False,
            },
        },
        'confidence': {'type': 'string', 'enum': ['low', 'medium', 'high']},
    },
    'required': ['city', 'population', 'districts', 'confidence'],
    'additionalProperties': False,
}

TOOL = {'type': 'function', 'function': {
    'name': 'report_city_facts',
    'description': '把一座城市的人口与辖区信息按固定结构上报。',
    'parameters': HARD_SCHEMA,
}}

CASES = [
    ('A_needs_knowledge',
     '用 report_city_facts 上报北京：常住人口大约多少、核心辖区是哪几个。'
     '人口若不确定就估一个数。'),
    ('B_trivial',
     '用 report_city_facts 上报：城市名填「测试城」，人口填 1，'
     '辖区随便一个，置信度选 low。'),
    ('C_schema_vs_question',
     '我在北京出差。顺便用 report_city_facts 把这条消息记录一下。'),
]


def check_against_schema(obj, schema, path='root', errs=None):
    """最小必要的 schema 校验：只查我们这个探针用到的关键字。"""
    errs = [] if errs is None else errs
    t = schema.get('type')
    if t == 'object' and not isinstance(obj, dict):
        errs.append('%s 应为 object，实为 %s' % (path, type(obj).__name__))
        return errs
    if t == 'array' and not isinstance(obj, list):
        errs.append('%s 应为 array，实为 %s' % (path, type(obj).__name__))
        return errs
    if t == 'string' and not isinstance(obj, str):
        errs.append('%s 应为 string' % path)
    if t == 'integer' and not (isinstance(obj, int) and not isinstance(obj, bool)):
        errs.append('%s 应为 integer' % path)
    if t == 'boolean' and not isinstance(obj, bool):
        errs.append('%s 应为 boolean' % path)
    if 'enum' in schema and obj not in schema['enum']:
        errs.append('%s 不在 enum %s 内（实为 %r）' % (path, schema['enum'], obj))
    if 'minimum' in schema and isinstance(obj, int) and obj < schema['minimum']:
        errs.append('%s 小于 minimum' % path)
    if t == 'array':
        if len(obj) < schema.get('minItems', 0):
            errs.append('%s 少于 minItems' % path)
        if 'maxItems' in schema and len(obj) > schema['maxItems']:
            errs.append('%s 超过 maxItems' % path)
        for i, item in enumerate(obj):
            if 'items' in schema:
                check_against_schema(item, schema['items'], '%s[%d]' % (path, i), errs)
    if t == 'object':
        for k in schema.get('required', []):
            if k not in obj:
                errs.append('%s 缺必填 %s' % (path, k))
        if schema.get('additionalProperties') is False:
            extra = set(obj) - set(schema.get('properties', {}))
            if extra:
                errs.append('%s 出现未声明字段 %s' % (path, sorted(extra)))
        for k, sub in (schema.get('properties') or {}).items():
            if k in obj:
                check_against_schema(obj[k], sub, '%s.%s' % (path, k), errs)
    return errs


def verdict_for(records: list) -> str:
    """从 records 得出判读。**纯函数**——不联网，可以离线复算。

    第一版把这段写死在 main() 里并按 outcome=='called' 筛选，而成功路径的
    outcome 是 'ok'，于是 3/3 成功被判成「三次都没产出 tool_call」，
    打出一句与自己的数据直接矛盾的结论。现在按「有没有拿到 arguments」
    来筛，并在最后断言判读与数据一致。
    """
    got_args = [r for r in records if r['outcome'] in ('ok', 'called_but_bad_json')]
    ok_args = [r for r in records if r['outcome'] == 'ok' and not r['schema_errors']]
    c = next((r for r in records if r['case'] == 'C_schema_vs_question'), {})
    c_ok = c.get('outcome') == 'ok' and not c.get('schema_errors')

    if not got_args:
        verdict = '三次都没有产出 tool_call——M3 上的 tools 通道不可用。'
    else:
        verdict = ('%d/%d 次产出了 tool_call；其中 %d 次的 arguments '
                   '既能 json.loads 又完全符合 schema。'
                   % (len(got_args), len(records), len(ok_args)))
    if c_ok:
        verdict += (' C 案（问题与 schema 无关）仍合 schema → '
                    '**工具参数受约束，等于服务端替我们做了约束解码**。')
    elif c.get('outcome') == 'ok':
        verdict += (' C 案未合 schema → 工具参数**不受约束**，'
                    '只是模型在照着填。')

    # **判读必须与自己的数据一致**——不一致就硬失败，不要把矛盾的话打出来。
    if '不可用' in verdict and got_args:
        raise AssertionError('判读与数据矛盾：有 %d 次拿到了 arguments，'
                             '却判成「通道不可用」' % len(got_args))
    if not got_args and 'tool_call' not in verdict:
        raise AssertionError('判读与数据矛盾：没有拿到 arguments，'
                             '但判读里没说通道不可用')
    return verdict


def main() -> int:
    # --replay：从留档复算判读，**不发任何请求**。判读逻辑必须能离线验证。
    if len(sys.argv) > 2 and sys.argv[1] == '--replay':
        saved = json.loads(Path(sys.argv[2]).read_text(encoding='utf-8'))
        recs = saved['records']
        print('复算 %d 条留档记录' % len(recs))
        for r in recs:
            print('  %-20s outcome=%-22s schema_errors=%s'
                  % (r['case'], r['outcome'],
                     len(r.get('schema_errors') or [])))
        v = verdict_for(recs)
        print('\n复算判读：%s' % v)
        print('留档里原写的判读：%s' % saved.get('verdict'))
        if saved.get('verdict') != v:
            print('（与留档不同——留档是修正前跑的，那句判读是错的）')
        return 0

    key = load_key()
    if not key:
        print('缺少密钥（只从环境变量或本地文件读）')
        return 1

    records = []
    for name, question in CASES:
        wire = [{'role': 'user', 'content': question}]
        extra = {'tools': [TOOL], 'tool_choice': 'auto',
                 'thinking': {'type': 'disabled'}}
        _h, body, _u = providers.build_request(
            'openai', wire, MODEL, 2048, extra, endpoint=ENDPOINT)
        t0 = time.time()
        rec = {'case': name, 'question': question}
        try:
            raw = request_model(ENDPOINT, key, body, 300)
        except Exception as exc:
            rec.update(outcome='error', detail='%s: %s' % (type(exc).__name__, exc)[:300])
            print('%-20s -> 报错 %s' % (name, rec['detail'][:80]), flush=True)
            records.append(rec)
            continue

        choice = raw['choices'][0]
        calls = choice.get('message', {}).get('tool_calls') or []
        rec.update(elapsed=round(time.time() - t0, 1),
                   finish=choice.get('finish_reason'),
                   called=bool(calls),
                   usage=(raw.get('usage') or {}).get('completion_tokens'))
        if not calls:
            rec.update(outcome='no_tool_call',
                       content_head=(choice.get('message', {}).get('content')
                                     or '')[:120].replace('\n', ' '))
            print('%-20s -> **没调用工具**  finish=%s  %.1fs'
                  % (name, rec['finish'], rec['elapsed']), flush=True)
            records.append(rec)
            continue

        fn = calls[0].get('function') or {}
        arg_text = fn.get('arguments') or ''
        rec.update(outcome='called', tool_name=fn.get('name'),
                   arg_chars=len(arg_text))
        try:
            args = json.loads(arg_text)
        except json.JSONDecodeError as exc:
            rec.update(outcome='called_but_bad_json', arg_error=str(exc)[:160])
            print('%-20s -> 调用了但 arguments **不是合法 JSON**：%s'
                  % (name, exc), flush=True)
            records.append(rec)
            continue

        errs = check_against_schema(args, HARD_SCHEMA)
        rec.update(outcome='ok', arg_keys=sorted(args) if isinstance(args, dict)
                   else type(args).__name__, schema_errors=errs)
        print('%-20s -> 调用了  finish=%-10s %.1fs  顶层=%s  schema%s'
              % (name, rec['finish'], rec['elapsed'], rec['arg_keys'],
                 '**全部符合**' if not errs else '有 %d 处不符' % len(errs)),
              flush=True)
        for e in errs[:5]:
            print('        - %s' % e)
        records.append(rec)

    # 成功路径的 outcome 记的是 'ok'，失败路径才是 'called_but_bad_json'。
    verdict = verdict_for(records)

    out = {'when': '2026-10-05', 'endpoint': ENDPOINT, 'model': MODEL,
           'tool': TOOL, 'cases': [{'case': n, 'question': q} for n, q in CASES],
           'records': records, 'verdict': verdict}
    DEST.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding='utf-8')
    print('\n判读：%s' % verdict)
    print('留档 → %s' % DEST.name)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
