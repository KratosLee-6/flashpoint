#!/usr/bin/env python3
"""E3 五臂对照实验 · 运行器（机主 2026-10-01 裁定方向 A / 每臂 3 次）。

公平性的关键：**五个臂只有「方法材料」不同**。
任务说明、规则清单、输出格式、调用参数全部逐字相同——所以评分差异
只能归因于「拿到的方法材料不同」，而不是「提示词写得不一样」。

    A_only        只给 A 的 SKILL.md 正文
    B_only        只给 B 的 SKILL.md 正文
    concatenation A 与 B 的正文**机械拼接**（不做任何融合处理）
    model_only    不给任何材料
    fusion        给一次真实融合产出的方案（机制 / 流程 / 产物清单）

产物一律是声明式检查规则（见 e3_arms.compile_checks），**不执行模型给的任何代码**。
"""
from __future__ import annotations

import json
import os
import sys
import time
import hashlib
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))  # 同目录的 _key
from _key import load_key

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.fusion.evaluations.e3_arms import (  # noqa: E402
    active_rules, build_corpus, compile_checks, score,
)

ENDPOINT = 'https://open.bigmodel.cn/api/paas/v4/chat/completions'
MODEL = 'glm-4.7'
THINKING = 'disabled'
ROOT = Path(__file__).resolve().parents[1]

# 运行器自己管的顶层键。**留档里的其他顶层键（分析产物）不归它管，写回时必须保留。**
MANAGED_KEYS = ('model', 'runs_per_arm', 'pair', 'defects', 'records', 'corpus_fingerprint')


def corpus_fingerprint(corpus: dict) -> str:
    """语料指纹：规则集 + 文件内容 + ground truth 的 sha256。

    **续跑必须校验它。** 2026-10-01 实测：域3 换了语料（`missing_required_field`
    改名为 `empty_required_field`，语料整体重写）之后重跑，运行器看到留档里
    「每臂已有 3 次有效」就全部沿用，**一次调用都没发**——
    15 次真金白银的实验用旧语料的样本顶了包，而且从输出上看完全正常。

    这与 2026-10-01 那次「failed 记录被当成已完成样本」是同一类事故：
    **续跑机制自己把一次失效的实验固化成了结果。**
    """
    payload = json.dumps(
        {'rules': corpus['rules'],
         'files': corpus['files'],
         'defects': corpus['defects']},
        ensure_ascii=False, sort_keys=True).encode('utf-8')
    return hashlib.sha256(payload).hexdigest()


def locate(name: str) -> Path:
    for folder in ('skillhub-skill', 'app/examples'):
        p = ROOT / folder / name
        if (p / 'SKILL.md').exists():
            return p
    raise SystemExit(f'找不到包 {name}')


def arm_material(arm: str, skill_a: Path, skill_b: Path, fusion_text: str) -> str:
    a = (skill_a / 'SKILL.md').read_text(encoding='utf-8')
    b = (skill_b / 'SKILL.md').read_text(encoding='utf-8')
    if arm == 'a_only':
        return f'# 方法材料（Skill A 的做法）\n{a}'
    if arm == 'b_only':
        return f'# 方法材料（Skill B 的做法）\n{b}'
    if arm == 'concatenation':
        return f'# 方法材料（两份正文机械拼接，未做任何融合）\n{a}\n\n---\n\n{b}'
    if arm == 'model_only':
        return '# 方法材料\n（无）'
    if arm == 'fusion':
        return f'# 方法材料（两包融合后产出的方案）\n{fusion_text}'
    raise SystemExit(f'未知臂 {arm}')


def task_text() -> str:
    """任务说明**必须跟着当前域走**——写死第一套的规则会让编译器把
    模型写的每条规则都当成「发明的规则名」丢掉。"""
    rules = active_rules()
    return (
        '你要为一批文本文件写一个**缺陷检查器**。'
        '缺陷只有下面几类，各类的自然语言定义已经给出——这是任务说明的一部分，不是答案：\n'
        + '\n'.join(f'- {rule}：{desc}' for rule, desc in rules.items())
        + '\n\n只输出一个 JSON 对象，不要任何解释文字：\n'
          '{"checks": [{"rule": "<上面某个规则的 ID>", "pattern": "<识别该缺陷的正则>"}]}\n'
          '规则 ID 必须原样取自上面的清单；每条规则可以给多个 pattern，也可以只给一部分。'
    )


def call(prompt: str, api_key: str) -> dict:
    from app.fusion.engine import request_model
    body = {'model': MODEL, 'max_tokens': 4096, 'stream': False,
            'thinking': {'type': THINKING},
            'response_format': {'type': 'json_object'},
            'messages': [{'role': 'user', 'content': prompt}]}
    raw = request_model(ENDPOINT, api_key, body, 300)
    item = raw['choices'][0]
    if item.get('finish_reason') != 'stop':
        raise RuntimeError(f"finish_reason={item.get('finish_reason')}")
    return json.loads(item['message']['content'])


def run_arm(arm: str, material: str, corpus: dict, api_key: str,
            target: int = 8, done: list | None = None) -> list:
    """跑一个臂到 `target` 次为止；`done` 是已完成次数的记录（续跑时传入，不再重复调用）。

    续跑的理由很实在：**方差是当前实验的主要敌人**（每臂 3 次的极差 0.125–0.185，
    与臂间中位数差同量级）。要多几次就得多几次调用，但**不该把已经跑过的重跑一遍**。
    """
    runs = list(done or [])
    for n in range(len(runs) + 1, target + 1):
        started = time.time()
        record = {'arm': arm, 'run': n}
        try:
            declared = call(f'{material}\n\n---\n\n{task_text()}', api_key)
            record['declared'] = declared
            checker, problems = compile_checks(declared)
            record['spec_problems'] = problems
            record['result'] = score(checker, corpus)
            record['outcome'] = 'scored'
        except Exception as exc:
            record['outcome'] = 'failed'
            record['error'] = f'{type(exc).__name__}: {exc}'
        record['elapsed_seconds'] = round(time.time() - started, 1)
        runs.append(record)
        r = record.get('result')
        print(f"  {arm:15s} #{n} {record['outcome']:7s} "
              + (f"检出 {r['detection_rate']:.0%} 误报 {r['false_positive_rate']:.0%} "
                 f"（{record['elapsed_seconds']}s）" if r else record.get('error', '')[:70]),
              flush=True)
    return runs


def archive_doc(kept: dict, **managed) -> dict:
    """拼出要写回的留档：运行器管的键用它自己的，**其余键原样保留**。

    单独抽成纯函数是为了能被守卫直接测——`main()` 依赖 API key 和网络，
    而这条规则（不得吃掉分析产物）恰恰最需要一条不依赖网络的守卫。
    """
    return {**kept, **{k: managed[k] for k in MANAGED_KEYS if k in managed}}


def main() -> int:
    key = load_key()
    if not key:
        print('缺少 FLASHPOINT_API_KEY（不要作为命令行参数传入）')
        return 1
    fusion_path = ROOT / 'app' / 'fusion' / 'evaluations' / 'e3-fusion-method.md'
    if not fusion_path.exists():
        print(f'缺少融合材料 {fusion_path}；先跑一次真实融合并把方案存成这个文件')
        return 1

    corpus = build_corpus(per_rule=int(os.environ.get('FLASHPOINT_PER_RULE', '4')))
    fingerprint = corpus_fingerprint(corpus)
    # 材料对可换：结论若只在某一对材料上成立，就不稳健。
    # 换的是「给谁看」，**不是**任务与评分——任务、输出格式、语料、评分器全都逐字不变。
    pair = os.environ.get('FLASHPOINT_PAIR', 'ast-static-scan-arch:device-key-attestation')
    name_a, name_b = pair.split(':')
    skill_a, skill_b = locate(name_a), locate(name_b)
    print(f'材料对：{name_a} × {name_b}')
    target = int(os.environ.get('FLASHPOINT_TARGET', '8'))
    print(f'语料 {len(corpus["files"])} 个文件 / {len(corpus["defects"])} 处缺陷 / {len(active_rules())} 条规则')
    print(f'每臂目标 {target} 次（已跑过的次数会沿用，不重复调用）\n', flush=True)

    suffix = os.environ.get('FLASHPOINT_OUT_SUFFIX', '')
    out = ROOT / 'app' / 'fusion' / 'evaluations' / f'e3-five-arm{suffix}.json'
    previous = []
    # 留档文件里**不只有运行器写的字段**：分析产物（`final_analysis` 等）也住在
    # 同一个 JSON 里。2026-10-01 实测：一次误跑把 e3-five-arm.json 的 `final_analysis`
    # 整段覆盖掉了——分析结论随一次零调用的续跑一起消失。写回时必须原样保留
    # 运行器不管理的顶层键。
    kept: dict = {}
    if out.exists():
        doc = json.loads(out.read_text(encoding='utf-8'))
        previous = doc.get('records', [])
        kept = {k: v for k, v in doc.items() if k not in MANAGED_KEYS}
        # **语料变了，旧样本一律不算数**（见 corpus_fingerprint 的说明）。
        stored = doc.get('corpus_fingerprint')
        if previous and stored != fingerprint:
            print('!! 留档里的语料与当前语料不一致，**旧样本一律不沿用**。')
            print(f'   留档指纹 {stored}\n   当前指纹 {fingerprint}')
            print('   （换过语料/规则就必须重跑；沿用旧样本会让一次失效实验看起来正常）')
            previous = []
    # **只有成功打分的记录才算样本。** 之前把 failed 也计入目标，
    # 于是 30 次全废的那一轮被当成"已完成 6 次"，重跑直接沿用、一次都不跑——
    # 续跑机制自己把一次事故固化成了结果。
    already = {}
    for r in previous:
        if r.get('outcome') != 'scored':
            continue
        already.setdefault(r['arm'], []).append(r)
    skipped = len(previous) - sum(len(v) for v in already.values())
    if skipped:
        print(f'（已有 {skipped} 条失败记录，**不计入样本**，本轮重跑）')
    for arm, recs in already.items():
        print(f'{arm}: 已有 {len(recs)} 次有效，沿用')

    everything = []
    for arm in ('model_only', 'a_only', 'b_only', 'concatenation', 'fusion'):
        material = arm_material(arm, skill_a, skill_b,
                                fusion_path.read_text(encoding='utf-8'))
        everything += run_arm(arm, material, corpus, key,
                              target=target, done=already.get(arm, []))

    out.write_text(json.dumps(archive_doc(
        kept,
        model=MODEL, runs_per_arm=target,
        pair=[name_a, name_b],
        defects=len(corpus['defects']),
        records=everything,
        corpus_fingerprint=fingerprint), ensure_ascii=False, indent=2),
                   encoding='utf-8')
    print(f'\n逐次留档已写入 {out}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
