#!/usr/bin/env python3
"""E3 第四套任务形态：**产物侧**——直接问机主真正在意的那个问题。

    两个可能毫不相关的 Skill 撞出来的新 Skill，到底新不新、有没有用？

## 与前三套的差别

前三套测的都是「把 Skill 材料喂给模型写检查器」——那是**中间产物**。
这一套让模型直接产出**新 Skill 包的设计**（机制 / 步骤 / 产物清单），
和产品的真实产物形状对齐。

**公平性不变**：五个臂**只有方法材料不同**，任务说明、输出格式、调用参数逐字相同。

## 产物形态

声明式 JSON，**不执行模型给的任何代码**（仓库纪律）。评分只做字符串与正则运算。

## 评分

`app/fusion/evaluations/e3_novelty.py`，三个指标：
  · `novelty`       机制里的标识符有多少是母包**没有**的
  · `parent_grounding` 有多少**来自**母包 —— 照抄=100%，空谈=0%
  · `specificity`   具体名词密度 − 空洞词密度

**新颖与落地必须同时成立**：全是母包的=照改，全是新的=空谈。
所以主指标是 `novel_and_grounded` 的比例，不是单独的 novelty。

## 这套实验的可测性已离线验证

`test_e3_arms.py::ProductSideScorerTests` 用仓库里现成的材料（真实融合产物 +
母包原文 + 空话 + 换皮文本）证明评分器**分得开**这四类，**零 API 调用**。
先证明尺子准，再拿尺子量——这是 2026-10-01 用 15 次真调用换来的教训。
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))  # 同目录的 _key
from _key import load_key

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

ROOT = Path(__file__).resolve().parents[1]
ARMS = ('model_only', 'a_only', 'b_only', 'concatenation', 'fusion', 'fusion_open', 'both_bridge', 'pairing', 'failures')
MIN_DIRECTIONS = 2

from app.fusion.evaluations.e3_novelty import (  # noqa: E402
    markers, provenance, rate_artifact_paths, specificity,
)
ENDPOINT = 'https://open.bigmodel.cn/api/paas/v4/chat/completions'
MODEL = 'glm-4.7'
THINKING = 'disabled'
# 这几个小工具**刻意复制**而不是从 e3-run.py 抽公共库：
# 那个文件的续跑/留档行为已经过实测与守卫，抽库会把两处都搅在一起。
# 代价是十几行重复，收益是这一套实验的失败不会牵连前三套。
MANAGED_KEYS = ('model', 'runs_per_arm', 'pair', 'records', 'material_fingerprint',
                 'arms_run')


def locate(name: str) -> Path:
    for folder in ('skillhub-skill', 'app/examples'):
        p = ROOT / folder / name
        if (p / 'SKILL.md').exists():
            return p
    raise SystemExit(f'找不到包 {name}')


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


def render_open_interface(skill_a: Path, skill_b: Path) -> str:
    """**开放碰撞接口**：给能力轴与桥接条件，**不给方向**。

    ## 为什么要有这个臂

    域4 实测：`fusion` 臂（材料是 `candidates` 三个**已定方向**）9 个方向
    **100% 与材料标题重合**——它在复述，不是在碰撞。而 `a_only`/`b_only`
    （材料是「一个包的方法」）每次方向都不一样，是真的在迁移创造。

    差别不在模型，在材料形状：**给清单，模型就三选一；给能力元素，模型才可能自己找落点。**

    ## 全部来自产品已有的计算

    `capability`（A/B 按轴分类的可用机制，带引文）与 `bridge`
    （共享轴 / 只有一边有的 / 跨域落点 surfaces）都是 `inspect_packages` 算出来的，
    这里只做渲染——**没有新增任何启发式**。
    """
    from app.fusion.engine import inspect_packages
    packet = inspect_packages(skill_a, skill_b,
                              goal='把静态分析里的证据链方法用到设备密钥证明上')
    cap = packet['capability']
    lines = ['# 方法材料（两个包的能力轴与桥接条件）',
             '',
             '**下面没有给定任何方向。** 请自己从这些能力元素里找碰撞落点，',
             '不要在任何清单里挑现成的。',
             '']
    for side, label in (('A', '包 A 提供'), ('B', '包 B 提供')):
        lines.append(f'## {label}的可迁移机制')
        items = (cap.get(side) or {}).get('items') or {}
        for axis, entries in items.items():
            for entry in entries[:4]:
                text = str((entry or {}).get('text', '')).strip().replace('\n', ' ')
                if text:
                    lines.append(f'- [{axis}] {text[:140]}')
        lines.append('')
    bridge = cap.get('bridge') or {}
    lines.append('## 桥接条件（决定能不能撞上、以及撞在哪）')
    lines.append(f'- 共享轴：{", ".join(bridge.get("shared_axes") or [])}')
    lines.append(f'- 只有 A 有：{", ".join(bridge.get("only_in_a") or []) or "无"}')
    lines.append(f'- 只有 B 有：{", ".join(bridge.get("only_in_b") or []) or "无"}')
    lines.append(f'- 结构重叠：{bridge.get("structural_overlap")}'
                 f'（{bridge.get("status")}）')
    for i, surface in enumerate(bridge.get('surfaces') or [], 1):
        lines.append(f'- 跨域落点{i}：{str(surface)[:180]}')
    lines.append('')
    return '\n'.join(lines)


def render_both_full_bridge(skill_a: Path, skill_b: Path) -> str:
    """**两份全文 + 桥接条件**——用来验一个假说。

    ## 假说（2026-10-01 由域4 推出，尚无数据）

    「切片限制创新」：`b_only` 拿到**整个包**能造出整合性命名
    （28% 新颖 / 72% 落地，五臂里最平衡）；`fusion_open` 拿到**切好的能力条目**
    只能复述（6% 新颖 / 83% 落地）。若成立，融合接口不该给切片，
    该给「两个包的方法 + 怎么撞的线索」。

    ## 与 `concatenation` 的**唯一**区别

    多了一段桥接条件（共享轴 / 独占轴 / 跨域落点）。
    两份 SKILL.md 正文**逐字相同**——所以臂间差异只能归因于「有没有桥接线索」，
    这正是 `concatenation` 一直缺的东西。
    """
    from app.fusion.engine import inspect_packages
    packet = inspect_packages(skill_a, skill_b,
                              goal='把静态分析里的证据链方法用到设备密钥证明上')
    bridge = (packet.get('capability') or {}).get('bridge') or {}
    a = (skill_a / 'SKILL.md').read_text(encoding='utf-8')
    b = (skill_b / 'SKILL.md').read_text(encoding='utf-8')
    hint = ['\n\n--- 桥接线索（不是方向，是「能不能撞、撞在哪」的判据）---',
            f'- 共享轴：{", ".join(bridge.get("shared_axes") or [])}',
            f'- 只有 A 有：{", ".join(bridge.get("only_in_a") or []) or "无"}',
            f'- 只有 B 有：{", ".join(bridge.get("only_in_b") or []) or "无"}',
            f'- 结构重叠：{bridge.get("structural_overlap")}（{bridge.get("status")}）']
    for i, surface in enumerate(bridge.get('surfaces') or [], 1):
        hint.append(f'- 跨域落点{i}：{str(surface)[:180]}')
    hint.append('**请自己找落点，不要在上面挑现成的方向。**')
    return f'# 方法材料（两个包的全文）\n{a}\n\n---\n\n{b}' + '\n'.join(hint)


def render_pairing_candidates(skill_a: Path, skill_b: Path) -> str:
    """**只给机制配对，不给咬合结论**——试「清单」与「开放」之间的中间形态。

    ## 为什么是这个形态

    四套实验把两种极端都试过了：
      · 给**已定方向清单**（`fusion`）→ 模型 100% 复述，零创造；
      · 给**轴与切片**（`fusion_open`）→ 复述条目，6% 新颖。

    两端都复读，中间是什么没人试过。这个臂给的是**机制级的候选配对**
    （A 的一个具体机制 × B 的一个具体机制），但**明确不告诉模型能不能咬合、怎么咬**——
    结论必须它自己下。

    ## 与 `surfaces` 的区别

    产品现有的 `bridge.surfaces` 是**文本并列**：「A「…」/ B「…」—— 同一套动作换一批人…」。
    它描述了「哪里像」，但从没说「这两个机制怎么咬合」。
    而 `spark.py` 里真正能指导创造的是**证据分级 + 缺口**，
    所以配对时优先用 `conditions` / `constraints` 这类**可操作**的轴，
    不用 `audience`（两个包的 description 都写着「面向后端工程师」，配出来没信息）。

    全部数据来自 `inspect_packages`，**没有新增启发式**。
    """
    from app.fusion.engine import inspect_packages
    packet = inspect_packages(skill_a, skill_b,
                              goal='把静态分析里的证据链方法用到设备密钥证明上')
    cap = packet['capability']
    a_items = (cap.get('A') or {}).get('items') or {}
    b_items = (cap.get('B') or {}).get('items') or {}
    # 只配「可操作」的轴。audience/description 类配对没有信息量。
    usable = ['conditions', 'constraints', 'checks', 'steps', 'evidence_refs']
    pairs = []
    for axis in usable:
        left = [e for e in (a_items.get(axis) or []) if (e or {}).get('text')]
        right = [e for e in (b_items.get(axis) or []) if (e or {}).get('text')]
        for i, le in enumerate(left[:3]):
            for j, re_ in enumerate(right[:3]):
                if (i + j) % 2 == (0 if axis in ('conditions', 'constraints') else 1):
                    pairs.append((axis, le, re_))
        if len(pairs) >= 9:
            break
    lines = ['# 方法材料（候选机制配对）',
             '',
             '下面是 A 的一个机制与 B 的一个机制的**候选配对**。',
             '**这些只是配对，不是答案**：哪些真能咬合、咬在哪里、怎么咬合，需要你自己判断。',
             '不要默认每一对都能撞上——判不上的就说明判不上的理由。',
             '']
    for n, (axis, le, re_) in enumerate(pairs[:9], 1):
        lines.append(f'## 配对{n}（{axis}）')
        lines.append(f'- A：{str(le["text"]).strip()[:170]}')
        lines.append(f'- B：{str(re_["text"]).strip()[:170]}')
    bridge = cap.get('bridge') or {}
    lines.append('')
    lines.append(f'（结构参考：共享轴 {", ".join(bridge.get("shared_axes") or [])}；'
                 f'只有 A 有 {", ".join(bridge.get("only_in_a") or []) or "无"}；'
                 f'只有 B 有 {", ".join(bridge.get("only_in_b") or []) or "无"}）')
    return '\n'.join(lines)


def render_both_full_failures(skill_a: Path, skill_b: Path) -> str:
    """**两份全文 + 桥接条件 + 机制级失效面**——路 A 的对照臂。

    与 `both_bridge` 的**唯一**区别：末尾多了一段「哪一侧在哪个场景下没被覆盖」。
    前面两段逐字相同，所以臂间差异只能归因于失效面这一段。

    失效面来自 `capability.bridge_failures()`，**纯本地确定性计算、零模型调用**。
    它是「可核的结构事实」：A 的哪条硬性约束没提到 B 的某个环境场景。

    假设：如果解释 C（桥接算子太弱）成立，那么把**具体缺口**告诉模型
    （而不是只给「哪里像」）应当改善产出——表现为新颖率上升、
    且借用声明仍可核验（落地 v2 不塌）。
    """
    from app.fusion.capability import bridge_failures
    base = render_both_full_bridge(skill_a, skill_b)
    packet = inspect(skill_a, skill_b)
    cap = packet['capability']
    f = bridge_failures(cap['A'], cap['B'])
    block = ['\n\n--- 未覆盖面（本地算出来的结构事实，不是建议）---',
             f'（检查了 {f["checked"]} 个环境场景词，覆盖 {f["covered"]} 个，'
             f'未覆盖 {f["gap_count"]} 个）']
    for g in f['gaps']:
        block.append(f'- {g["side"]} 的场景 `{g["scenario_term"]}`：'
                     f'{g["from_side"]["text"][:90]}')
        block.append(f'  → {g["why"]}')
    if not f['gaps']:
        block.append('- （本层算不出未覆盖面；这不等于没有缺口）')
    block.append('**这些是缺口，不是答案。** 要不要补、补什么、怎么补，由你判断。')
    return base + '\n'.join(block)


def inspect(skill_a: Path, skill_b: Path) -> dict:
    from app.fusion.engine import inspect_packages
    return inspect_packages(skill_a, skill_b,
                            goal='把静态分析里的证据链方法用到设备密钥证明上')


def materialize(arm: str, source_a: str, source_b: str, fusion_text: str) -> str:
    """五臂**只有方法材料不同**，其余逐字相同。"""
    if arm == 'a_only':
        return f'# 方法材料（Skill A 的做法）\n{source_a}'
    if arm == 'b_only':
        return f'# 方法材料（Skill B 的做法）\n{source_b}'
    if arm == 'concatenation':
        return f'# 方法材料（两份正文机械拼接，未做任何融合）\n{source_a}\n\n---\n\n{source_b}'
    if arm == 'model_only':
        return '# 方法材料\n（无）'
    if arm == 'fusion':
        return f'# 方法材料（两包融合后产出的方案）\n{fusion_text}'
    if arm in ('fusion_open', 'both_bridge', 'pairing', 'failures'):
        return fusion_text          # 已经是渲染好的材料，main 里单独算
    raise SystemExit(f'未知臂 {arm}')


def fingerprint(payload: dict) -> str:
    import hashlib
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False,
                                     sort_keys=True).encode('utf-8')).hexdigest()


def archive_doc(kept: dict, **managed) -> dict:
    return {**kept, **{k: managed[k] for k in MANAGED_KEYS if k in managed}}

TASK = (
    '下面给你一些**方法材料**。请据此设计一个**新的 Skill 包**。\n\n'
    '只输出一个 JSON 对象，不要任何解释文字：\n'
    '{"skill": {"name": "<新包的名字>", "purpose": "<它解决什么问题>"}, '
    '"directions": [{"title": "<方向名>", '
    '"new_mechanism": "<新机制是什么：具体到函数名/字段名/配置键，以及它怎么用上两个包里的具体机制>", '
    '"from_a": "<用了材料里的哪一处机制；材料没给就说没有>", '
    '"from_b": "<同上>", '
    '"steps": ["<可执行步骤>"], '
    '"artifacts": [{"path": "<产物文件名>", "purpose": "<产物干什么>"}]}]}\n\n'
    f'要求：directions 至少 {MIN_DIRECTIONS} 个；'
    'artifacts 的 path 必须是像 `scan_with_notice.py` 这样**具体的文件名**；'
    'new_mechanism 里若引用了材料中的具体机制，请把它的名字写出来。'
)


def source_texts(skill_a: Path, skill_b: Path) -> tuple:
    return ((skill_a / 'SKILL.md').read_text(encoding='utf-8'),
            (skill_b / 'SKILL.md').read_text(encoding='utf-8'))


def score_declaration(declared: dict, source_a: str, source_b: str) -> dict:
    """给一份「新 Skill 设计」打分。**确定性，不执行任何模型代码。**"""
    problems = []
    if not isinstance(declared, dict):
        return {'ok': False, 'problems': ['顶层不是 JSON 对象'], 'directions': []}
    directions = declared.get('directions')
    if not isinstance(directions, list) or len(directions) < MIN_DIRECTIONS:
        problems.append(f'directions 至少要 {MIN_DIRECTIONS} 个，实际 '
                        f'{len(directions) if isinstance(directions, list) else "不是列表"}')

    scored = []
    for i, cand in enumerate(directions if isinstance(directions, list) else []):
        if not isinstance(cand, dict):
            problems.append(f'方向{i} 不是对象')
            continue
        mechanism = str(cand.get('new_mechanism', ''))
        prov = provenance(mechanism, source_a, source_b)
        spec = specificity(mechanism)
        art = rate_artifact_paths(cand.get('artifacts'))
        steps = cand.get('steps')
        if not isinstance(steps, list) or not steps:
            problems.append(f'方向{i} 没有可执行步骤')
        scored.append({
            'title': str(cand.get('title', ''))[:60],
            'new_ratio': prov['new_ratio'],
            'parent_ratio': prov['parent_ratio'],
            'markers': prov['markers'],
            'specificity': spec['score'],
            'artifacts_ok': art['ok'],
            'artifact_count': art['count'],
            # **主指标：新颖与落地同时成立**
            'novel_and_grounded': prov['new_ratio'] > 0.2 and prov['parent_ratio'] > 0.2,
            'new_examples': prov['new_examples'],
        })

    total = len(scored)
    grounded = sum(1 for s in scored if s['novel_and_grounded'])
    return {
        'ok': not problems and total > 0,
        'problems': problems,
        'directions': scored,
        'direction_count': total,
        'novel_and_grounded': grounded,
        # **比例，不是绝对数**——方向多的臂不该靠数量取胜。
        'grounded_rate': round(grounded / total, 3) if total else 0.0,
        'mean_new_ratio': round(sum(s['new_ratio'] for s in scored) / total, 3) if total else 0.0,
        'mean_parent_ratio': round(sum(s['parent_ratio'] for s in scored) / total, 3) if total else 0.0,
        'mean_specificity': round(sum(s['specificity'] for s in scored) / total, 2) if total else 0.0,
        'artifacts_ok_rate': (round(sum(1 for s in scored if s['artifacts_ok']) / total, 3)
                              if total else 0.0),
        'name': str((declared.get('skill') or {}).get('name', ''))[:60],
    }


def main() -> int:
    key = load_key()
    if not key:
        print('缺少 FLASHPOINT_API_KEY（不要作为命令行参数传入）')
        return 1

    pair = os.environ.get('FLASHPOINT_PAIR', 'ast-static-scan-arch:device-key-attestation')
    name_a, name_b = pair.split(':')
    skill_a, skill_b = locate(name_a), locate(name_b)
    source_a, source_b = source_texts(skill_a, skill_b)
    target = int(os.environ.get('FLASHPOINT_TARGET', '3'))
    wanted = tuple(a.strip() for a in
                   os.environ.get('FLASHPOINT_ARMS', ','.join(ARMS)).split(',') if a.strip())
    unknown = [a for a in wanted if a not in ARMS]
    if unknown:
        raise SystemExit(f'未知臂 {unknown}；可选：{list(ARMS)}')
    open_material = render_open_interface(skill_a, skill_b) if 'fusion_open' in wanted else ''
    bridge_material = render_both_full_bridge(skill_a, skill_b) if 'both_bridge' in wanted else ''
    pairing_material = render_pairing_candidates(skill_a, skill_b) if 'pairing' in wanted else ''
    failures_material = render_both_full_failures(skill_a, skill_b) if 'failures' in wanted else ''
    print(f'材料对：{name_a} × {name_b}')
    print(f'母包标识符 A={len(markers(source_a))} B={len(markers(source_b))}')
    print(f'要跑的臂：{list(wanted)}｜每臂目标 {target} 次\n', flush=True)

    suffix = os.environ.get('FLASHPOINT_OUT_SUFFIX', '-product')
    out = ROOT / 'app' / 'fusion' / 'evaluations' / f'e3-five-arm{suffix}.json'
    previous, kept = [], {}
    if out.exists():
        doc = json.loads(out.read_text(encoding='utf-8'))
        previous = doc.get('records', [])
        kept = {k: v for k, v in doc.items() if k not in ('model', 'runs_per_arm', 'pair',
                                                          'records', 'material_fingerprint')}
        stored = doc.get('material_fingerprint')
        # 指纹必须包含**开放接口本身**——它也是材料的一部分。
        # 少了这一项，换了材料形态却沿用旧样本，就是域3 那次「零调用」的同款事故。
        # **指纹只覆盖「材料」，不覆盖「跑哪些臂」。** 臂列表不影响送进模型的任何内容，
        # 把它算进指纹会导致「只跑一个臂做放大」时指纹与当初「跑全部臂」时不同，
        # 于是**明明材料一模一样，旧样本却全部作废重跑**——白花钱。
        # （与域3「换了语料却沿用旧样本」是同一类事故的两个方向：
        #   一个该拒绝却沿用，一个不该拒绝却作废。）
        current = fingerprint({'files': {name_a: source_a, name_b: source_b,
                                         'open_interface': open_material,
                                         'bridge_material': bridge_material,
                                         'pairing_material': pairing_material,
                                         'failures_material': failures_material},
                               'rules': {'task': 'product-design-v1'},
                               'defects': []})
        if previous and stored != current:
            print('!! 材料指纹不一致，旧样本一律不沿用。')
            previous = []

    already = {}
    for r in previous:
        if r.get('outcome') == 'scored':
            already.setdefault(r['arm'], []).append(r)

    records = []
    for arm in wanted:
        material = (open_material if arm == 'fusion_open' else
                     bridge_material if arm == 'both_bridge' else
                     pairing_material if arm == 'pairing' else
                     failures_material if arm == 'failures' else materialize(
            arm, source_a, source_b,
            (ROOT / 'app' / 'fusion' / 'evaluations' /
              'e3-fusion-method.md').read_text(encoding='utf-8')))
        runs = list(already.get(arm, []))
        for n in range(len(runs) + 1, target + 1):
            started = time.time()
            rec = {'arm': arm, 'run': n}
            try:
                declared = call(f'{material}\n\n---\n\n{TASK}', key)
                rec['declared'] = declared
                rec['result'] = score_declaration(declared, source_a, source_b)
                rec['outcome'] = 'scored' if rec['result']['ok'] else 'scored_with_problems'
            except Exception as exc:
                rec['outcome'] = 'failed'
                rec['error'] = f'{type(exc).__name__}: {exc}'
            rec['elapsed_seconds'] = round(time.time() - started, 1)
            runs.append(rec)
            r = rec.get('result')
            print(f"  {arm:15s} #{n} {rec['outcome']:18s} "
                  + (f"方向{r['direction_count']} 新颖且落地 {r['novel_and_grounded']} "
                     f"({r['grounded_rate']:.0%}) 新颖 {r['mean_new_ratio']:.0%} "
                     f"落地 {r['mean_parent_ratio']:.0%} 具体性 {r['mean_specificity']:+.2f} "
                     f"产物清单 {r['artifacts_ok_rate']:.0%}"
                     f"（{rec['elapsed_seconds']}s）" if r else rec.get('error', '')[:70]),
                  flush=True)
        records += runs

    out.write_text(json.dumps(archive_doc(
        kept,
        model=MODEL, runs_per_arm=target, pair=[name_a, name_b], records=records,
        # 臂列表**记在留档里但不进指纹**——它不影响材料，只影响本次跑哪些臂。
        arms_run=list(wanted),
        material_fingerprint=fingerprint(
            {'files': {name_a: source_a, name_b: source_b,
                       'open_interface': open_material,
                       'bridge_material': bridge_material,
                       'pairing_material': pairing_material,
                       'failures_material': failures_material},
             'rules': {'task': 'product-design-v1'},
             'defects': []})),
        ensure_ascii=False, indent=2), encoding='utf-8')
    print(f'\n逐次留档已写入 {out}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
