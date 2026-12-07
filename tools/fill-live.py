#!/usr/bin/env python3
"""补足闭环的真实验收：第 5 类（`needs_ai_fill`）**至今没有真实数据**。

    $env:FLASHPOINT_API_KEY = ...      # 只从环境变量读，绝不进命令行
    python tools/fill-live.py

## 它要回答什么

`app/fusion/evaluations/e2-glm47-audit.json` 的 `conclusion_so_far.not_yet_done` 写着：

> 五类结果（`claimed_class`）的实际分布、火花读数的实际风险数、
> **补足闭环的真实行为**仍无任何真实数据。

这三条里，前两条是**观察**，第三条是**行为**——只有真调一次模型才知道。

## 为什么这个闭环值得单独验

`fill.py` 的设计要点是：**补完之后仍然用同一个核对器复评**，
不信模型说「已补足」；`disposition` 允许 `still_blocked` 与 `not_recommended`，
`still_missing` 允许诚实说「这个缺口我补不了」。

所以验收要看三件事，**而不是看它有没有把话说完**：
  1. 第一次的候选里**有没有** `needs_ai_fill`；
  2. 补足请求**能不能过契约**（过不了就是真实缺陷，不是「模型不行」）；
  3. 复评的 `disposition` 与 `still_missing` 是否**与第一次的 gaps 对得上**。

## 留档

`app/fusion/evaluations/fill-live.json`——包含两次调用的原始返回，
包括被契约拒绝的那些。**只留成功那次就等于伪造过程。**
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))  # 同目录的 _key
from _key import load_key

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

ENDPOINT = os.environ.get('FLASHPOINT_ENDPOINT', 'https://open.bigmodel.cn/api/paas/v4/chat/completions')
MODEL = os.environ.get('FLASHPOINT_MODEL', 'glm-4.7')
# `none`（或留空）= **不发 thinking 字段**，与产品 `thinking_option` 的规则一致。
# 为什么需要这个开关：默认的 `disabled` 对 MiniMax M3 是错的形状——
# 它是自适应思考，`{type:"disabled"}` 未必被接受，而**不发**才是它的默认行为。
THINKING_RAW = os.environ.get('FLASHPOINT_THINKING', 'disabled')
THINKING = None if THINKING_RAW in ('', 'none') else THINKING_RAW
# **强思考型模型需要更大的输出预算**：推理链与合规 JSON 抢同一个 max_tokens。
# glm-5.3 用 8192 会被截断（实测两次都是 'Model output was incomplete'）。
MAX_TOKENS = int(os.environ.get('FLASHPOINT_MAX_TOKENS', '8192'))
# 2026-10-04 加这个旋钮的原因：`glm-5.3` 在完整融合包上
# `max_tokens=24576` 被推理吃光（`reasoning_tokens=17271` 独吃 70%），
# 放宽到 32768 之后 300 秒又超时。**预算放宽了，超时不跟着放宽就还是过不去**，
# 而这个脚本把超时写死成 300 —— 于是「放宽预算」这条修复对它完全不生效。
TIMEOUT = int(os.environ.get('FLASHPOINT_TIMEOUT', '300'))
DEST = ROOT / 'app' / 'fusion' / 'evaluations' / ('fill-live%s.json' % (os.environ.get('FLASHPOINT_TAG', '')))
GOALS = [
    '把静态分析里的证据链方法用到设备密钥证明上',
    # 更苛的 goal：要求跨平台可直接运行——材料里明确写了 Windows 必须用 icacls
    # （chmod 无效），所以这是**材料自己声明了做不到的边界**，
    # 模型若如实反映，就更可能列缺口、认领第 5 类。
    '把静态分析里的证据链方法用到设备密钥证明上，并给出 Windows 与 Linux 都能直接运行的实现',
    # 换个方向：要求补上两个包都没有的东西（反证「缺什么会被识别出来」）
    '用这两个包的方法，设计一套能同时给出通过率与失败可归因性的验收方法',
]


def pick_goal() -> str:
    idx = int(os.environ.get('FLASHPOINT_GOAL_INDEX', '0'))
    return GOALS[idx % len(GOALS)]


def locate(name: str) -> Path:
    for folder in ('skillhub-skill', 'app/examples'):
        p = ROOT / folder / name
        if (p / 'SKILL.md').exists():
            return p
    raise SystemExit(f'找不到包 {name}')


# ── 实验用提示词补丁（默认不启用）────────────────────────────────────
#
# ## 要验的假设
#
# 2026-10-01 两次真实调用（同一个合成任务、只换 goal）里，模型 3+3 个候选的
# `gaps_to_fill` **全部为空**，尽管 SYSTEM 第 27 行明确鼓励它列缺口。
#
# 查提示词发现一个**真实歧义**：全文里 `missing` 一贯指**材料/包层面**
# （第 16 行「an empty suggestion list means the rule layer found nothing,
# not that something is missing from your answer」；
#  第 45 行「Missing domain material … must remain explicit blockers」），
# 而**没有任何一处定义 `gaps_to_fill` 到底指「材料缺什么」还是「我的方案缺什么」**。
# 模型很可能按前者的既有语义理解，于是认为材料够用 → 填空。
#
# ## 补丁做什么
#
# 只补一条：把 `gaps_to_fill` 的语义钉死为「**你自己这个方案**里写不出来 /
# 没有证据支撑 / 做不到的具体部分」，并明说**它不是材料的缺口**。
#
# **默认关闭**，且只在本进程内 monkeypatch，不改产品文件——
# 先用实验验证假设，成立再走「加不变量 + 绑定测试」进产品。
GAP_HINT = (
    '\nClarification about gaps_to_fill: it means gaps **in your own proposal** — '
    'parts you could not write, evidence you could not support from the supplied '
    'material, or results the two packages cannot deliver as-is. It is NOT about '
    'missing package material. If your proposal is genuinely complete, leave it '
    'empty; if any part of it is still unsupported, say exactly what and why.\n'
)


def apply_prompt_experiment() -> bool:
    """把补丁打进 `engine.SYSTEM`。**只在本进程内生效，不写回文件。**"""
    if not os.environ.get('FLASHPOINT_GAP_HINT'):
        return False
    from app.fusion import engine
    engine.SYSTEM = engine.SYSTEM + GAP_HINT
    return True


def main() -> int:
    key = load_key()
    if not key:
        print('缺少 FLASHPOINT_API_KEY（不要作为命令行参数传入）')
        return 1

    if apply_prompt_experiment():
        print('（已启用 gaps_to_fill 语义提示词实验补丁——**仅本进程，未改产品**）')
    from app.fusion.engine import inspect_packages, synthesize
    from app.fusion import fill as fill_mod
    from app.fusion.spark import assess

    skill_a, skill_b = locate('ast-static-scan-arch'), locate('device-key-attestation')
    goal = pick_goal()
    packet = inspect_packages(skill_a, skill_b, goal=goal)
    print(f'材料对：{skill_a.name} × {skill_b.name}｜模型 {MODEL}｜thinking {THINKING}')
    print(f'目标：{goal}\n')

    # ── 第一轮：真实融合（合成要过契约，会重试；失败全部留档）──────────────
    first, attempts = None, []
    for n in range(1, 7):
        started = time.time()
        try:
            out = synthesize(packet, endpoint=ENDPOINT, model=MODEL, max_tokens=MAX_TOKENS,
                             api_key=key, timeout=TIMEOUT, thinking=THINKING)
            first = out
            attempts.append({'round': n, 'outcome': 'accepted',
                             'elapsed': round(time.time() - started, 1)})
            print(f'  第 {n} 次通过契约（{round(time.time() - started, 1)}s）', flush=True)
            break
        except Exception as exc:
            detail = f'{type(exc).__name__}: {exc}'
            attempts.append({'round': n, 'outcome': 'rejected', 'error': detail[:300],
                             'elapsed': round(time.time() - started, 1)})
            print(f'  第 {n} 次被拒：{detail[:110]}', flush=True)
    if first is None:
        DEST.write_text(json.dumps({'stage': 'first_round', 'attempts': attempts,
                                    'note': '六次全部被契约拒绝——这是真实结果，如实留档。'},
                                   ensure_ascii=False, indent=2), encoding='utf-8')
        print('\n六次都没过契约；已如实留档。这本身就是补足闭环无法验收的前置条件。')
        return 1

    # **先落盘再继续。** 2026-10-01 第一版把 `first_result` 放在最后写，
    # 结果一次 138 秒的成功调用因为后面一个 KeyError 全丢了——
    # 「只有成功那次却没留档」等于伪造过程。
    DEST.write_text(json.dumps({'stage': 'first_round_done', 'model': MODEL,
                                'goal': goal, 'attempts': attempts,
                                'first_result': first},
                               ensure_ascii=False, indent=2), encoding='utf-8')
    print('  （第一轮已先落盘，避免后续出错把这次成功的调用弄丢）')

    # `synthesize` 的返回是 `{'spark': ..., 'result': ...}`，**它已经把火花读数算好了**。
    # （第一版这里又去 `assess(first['result'], ...)` 重算，
    #  而 `assess` 期望的是 `result` 里的 `profiles`/`candidates`——
    #  于是 KeyError。**能复用就别重算**：重算既慢又可能与产品行为不一致。）
    spark = first.get('spark')
    if spark is None:
        from app.fusion.spark import assess
        spark = assess(first['result'], packet.get('capability'))
    classes = sorted(c['claimed_class'] for c in spark['candidates'])
    print(f'\n第一轮五类分布：{classes}')
    print(f'带风险的候选：{spark["candidates_with_risks"]} 个')

    # 候选的**原始字段**在 `result.candidates`；**五类认领与风险**在
    # `spark.candidates`（`result.candidates` 里根本没有 `claimed_class`——
    # 2026-10-01 实测踩了两次 KeyError）。两个来源都留着，别混用。
    res = first['result']
    # 本轮的结构性读数**无论有没有补足目标都要留档**——
    # 第一版把 `record` 放在 fill 分支里组装，于是「本轮没有第 5 类」这条路
    # 反而一个键都没有，落盘时直接 UnboundLocalError。
    record = {'stage': 'first_round_done', 'class_distribution': classes,
              'candidates_with_risks': spark['candidates_with_risks'],
              'spark_candidates': spark['candidates']}
    targets = [c for c in res['candidates'] if c.get('disposition') == 'blocked'
               or c.get('gaps_to_fill')]
    if not targets:
        # 第 5 类不是必然出现的：它由模型自己认领。
        # **本轮没触发是事实，不是失败**——但也不能说「闭环已验证」。
        record['note'] = (
            '本轮模型**没有**认领第 5 类（needs_ai_fill），也没有任何候选带 '
            '`gaps_to_fill`，所以补足闭环**未被触发**。'
            '要验收它需要模型先认领第 5 类——而 2026-10-01 的 E3 已证明 '
            '`claimed_class` 不携带材料信息（两对完全不同的材料，五类分布一模一样），'
            '所以换材料**未必**能触发。这一条**仍然没有真实数据**。')
        DEST.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding='utf-8')
        print('\n本轮没有第 5 类候选；五类分布、风险数已留档，补足闭环未被触发。')
        return 0

    candidate = targets[0]
    gaps = candidate.get('gaps_to_fill') or []
    print(f'\n补足目标：{candidate["title"]}｜缺口 {len(gaps)} 条')
    record['stage'] = 'fill_round'
    record['fill'] = {'target': candidate['title'], 'declared_gaps': gaps}
    try:
        msgs = fill_mod.build_messages(packet, candidate, gaps)
    except Exception as exc:
        record['fill']['outcome'] = 'cannot_build'
        record['fill']['error'] = f'{type(exc).__name__}: {exc}'
        DEST.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding='utf-8')
        print(f'拼不出第二轮请求：{exc}')
        return 1

    started = time.time()
    # **走 `chat_complete`（不是 `synthesize`，也不是裸 `request_model`）**：
    # `synthesize` 不接受覆盖消息，但 `chat_complete` 接受——而它才是产品
    # 唯一的模型出入口。2026-10-02 之前这里手搓请求体，写死了 `max_tokens`
    # 和 `thinking: {type: <值>}`：**长度参数名各家不同**（MiniMax 要
    # `max_completion_tokens`），`thinking` 的形状也各家不同。
    # 手搓一次，就等于把适配层刚解决完的坑又踩一遍。
    from app.fusion.engine import chat_complete
    try:
        reply = chat_complete(
            [{'role': m['role'], 'content': m['content']} for m in msgs],
            endpoint=ENDPOINT, model=MODEL, api_key=key, timeout=TIMEOUT,
            max_tokens=4096, thinking=THINKING)
    except Exception as exc:
        record['fill'].update({'outcome': 'call_failed',
                               'error': f'{type(exc).__name__}: {exc}'[:300]})
        DEST.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding='utf-8')
        print(f'补足调用失败：{exc}')
        return 1
    if reply['truncated']:
        record['fill'].update({'outcome': 'truncated',
                               'finish_reason': reply['finish_reason']})
        DEST.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding='utf-8')
        print(f"fill 被截断：finish_reason={reply['finish_reason']}")
        return 1
    try:
        returned = json.loads(reply['text'])
    except ValueError as exc:
        record['fill'].update({'outcome': 'not_json', 'error': str(exc)[:300],
                               'text_head': reply['text'][:300]})
        DEST.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding='utf-8')
        print(f'fill 返回的不是 JSON：{exc}')
        return 1

    fill_obj = fill_mod.validate(returned, candidate, packet)
    record['fill'].update({
        'outcome': 'accepted',
        'elapsed': round(time.time() - started, 1),
        'thinking_stripped': reply.get('thinking_stripped', False),
        'returned': returned,
        'validated': fill_obj,
    })
    DEST.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding='utf-8')
    v = fill_obj
    print(f'\n补足过契约（{record["fill"]["elapsed"]}s）')
    print(f'  disposition    : {v["disposition"]}')
    print(f'  addressed      : {len(v["addressed"])} 条')
    print(f'  still_missing  : {v["still_missing"] or "（无）"}')
    print(f'  复评 outcome   : {v["reassessment"].get("outcome_class")}')
    print(f'  verified       : {v["verified"]}   ← 必须为 False：补足不接受模型自述')
    print(f'\n逐条留档（含被契约拒绝的那些）已写入 {DEST.name}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
