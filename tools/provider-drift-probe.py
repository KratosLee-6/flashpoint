# -*- coding: utf-8 -*-
"""供应商漂移探针（48 号文实机验收建议项）。

    python tools/provider-drift-probe.py            # 全模型 ×3 次形状探针
    python tools/provider-drift-probe.py --n 5     # 加密采样

两级检测：
  1. 连通性：产品 probe_model（固定 JSON 测试句）——网络/鉴权/端点是否活着；
  2. 形状遵循：迷你契约任务——要求模型返回一个带 independent 候选形状约束的
     JSON（relationship=independent_new_skill ⇔ independent_usable=true +
     ablation_checks 恰为空）。这正是 2026-11-14 实机验收发现 v4-pro 系统性
     漂移的形状（installed-070-accept：5 连挂）。单次调用、百级 token、零材料。

结果落 evaluations/drift/<date>.json，控制台出表。只报告，不拦截任何东西。
"""
from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _key import load_key                                    # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.fusion.engine import chat_complete                  # noqa: E402
from app.fusion.packages import FusionError                  # noqa: E402
from app.fusion.engine import probe_model                    # noqa: E402

OUT = ROOT / 'app' / 'fusion' / 'evaluations' / 'drift'
DEEPSEEK = 'https://api.deepseek.com/v1/chat/completions'
BIGMODEL = 'https://open.bigmodel.cn/api/coding/paas/v4/chat/completions'
MINIMAX = 'https://api.minimaxi.com/v1/chat/completions'

SHAPE_PROMPT = (
    '返回一个 JSON 对象（只输出 JSON，不要多余文字）：'
    '{"candidates": [ 一个元素的对象 ]}，该候选对象必须同时满足：'
    'orientation="C"、relationship="independent_new_skill"、'
    'title 为任意非空字符串、independent_usable=true、ablation_checks 为空数组 []。'
    '记住三条硬规则：orientation=C 时 relationship 只能是 independent_new_skill；'
    'relationship=independent_new_skill 时必须带 independent_usable=true；'
    'ablation_checks 必须恰好是空数组。'
)


def check_shape(text: str) -> dict:
    issues = []
    try:
        start, end = text.find('{'), text.rfind('}')
        data = json.loads(text[start:end + 1])
    except Exception as exc:
        return {'pass': False, 'issues': ['JSON 不可解析: %s' % str(exc)[:80]]}
    cands = data.get('candidates')
    if not isinstance(cands, list) or len(cands) != 1:
        return {'pass': False, 'issues': ['candidates 必须是恰好 1 个元素的数组']}
    c = cands[0]
    if c.get('orientation') != 'C':
        issues.append('orientation != "C"')
    if c.get('relationship') != 'independent_new_skill':
        issues.append('relationship != "independent_new_skill"')
    if c.get('independent_usable') is not True:
        issues.append('independent_usable != true')
    if c.get('ablation_checks') != []:
        issues.append('ablation_checks != []')
    return {'pass': not issues, 'issues': issues}


def load(p):
    return Path(p).read_text(encoding='utf-8-sig').strip()


LOCAL = Path.home() / 'AppData/Local/flashpoint'
TARGETS = [
    ('deepseek-v4-pro', DEEPSEEK, 'deepseek-v4-pro', load(LOCAL / 'api-key-deepseek')),
    ('deepseek-flash', DEEPSEEK, 'deepseek-flash', load(LOCAL / 'api-key-deepseek')),
    ('glm-5.3-flash', BIGMODEL, 'glm-5.3-flash', load(LOCAL / 'api-key-zcode-plan')),
    ('MiniMax-M3.1-Flash', MINIMAX, 'MiniMax-M3.1-Flash', load(LOCAL / 'api-key-minimax')),
]


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument('--n', type=int, default=3)
    ap.add_argument('--max-tokens', type=int, default=512)
    args = ap.parse_args()
    stamp = time.strftime('%Y-%m-%d')
    report = {'when': time.strftime('%Y-%m-%d %H:%M:%S'), 'n': args.n, 'models': []}
    for name, ep, model, key in TARGETS:
        row = {'model': name, 'probe': None, 'shape_runs': []}
        # 1) 连通性
        try:
            probe_model(ep, model, api_key=key, allow_billable_probe=True, thinking=None)
            row['probe'] = 'ok'
        except FusionError as e:
            row['probe'] = 'fail: %s' % str(e)[:80]
        except Exception as e:
            row['probe'] = 'fail: %s %s' % (type(e).__name__, str(e)[:80])
        if not str(row['probe']).startswith('ok'):
            print('%-20s 连通 ❌ %s' % (name, row['probe']))
            report['models'].append(row)
            continue
        print('%-20s 连通 ✅' % name)
        # 2) 形状遵循 ×n
        for k in range(1, args.n + 1):
            t0 = time.time()
            try:
                reply = chat_complete([{'role': 'user', 'content': SHAPE_PROMPT}],
                                      endpoint=ep, model=model, api_key=key,
                                      timeout=120, max_tokens=args.max_tokens,
                                      thinking=None, json_mode=False)
                if reply.get('truncated'):
                    verdict = {'pass': False, 'issues': ['输出截断']}
                else:
                    verdict = check_shape(reply['text'])
                verdict['elapsed'] = round(time.time() - t0, 1)
            except FusionError as e:
                verdict = {'pass': False, 'issues': ['FusionError: %s' % str(e)[:100]], 'elapsed': round(time.time() - t0, 1)}
            except Exception as e:
                verdict = {'pass': False, 'issues': ['%s: %s' % (type(e).__name__, str(e)[:100])], 'elapsed': round(time.time() - t0, 1)}
            row['shape_runs'].append(verdict)
            print('    形状 %d/%d: %s %s（%.0fs）' % (
                k, args.n, '✅' if verdict['pass'] else '❌',
                '；'.join(verdict['issues'])[:90], verdict.get('elapsed', 0)))
        ok = sum(1 for v in row['shape_runs'] if v['pass'])
        row['shape_pass'] = '%d/%d' % (ok, len(row['shape_runs']))
        print('%-20s 形状遵循 %s' % (name, row['shape_pass']))
        report['models'].append(row)
    OUT.mkdir(parents=True, exist_ok=True)
    out = OUT / ('drift-%s.json' % stamp)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding='utf-8')
    print('\n留档 ->', out)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
