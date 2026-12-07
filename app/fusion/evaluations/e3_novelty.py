"""产物侧评分器（实验侧）：**一个新 Skill 方案到底新不新、扎不扎实**。

## 真源在产品侧，判据不要改这里

2026-10-02 起，`markers` / `provenance` / `echo_ratio` / `claimed_source_verified` /
`MIN_DENOMINATOR` 的**唯一实现**在 `app/fusion/collide.py`，并已进产品的契约与核对器。
本文件从那里 re-export，**实验侧不自己留一份**——两份实现必然漂移。

新代码请直接：

```python
from app.fusion.collide import (markers, echo_ratio, provenance,
                                claimed_source_verified, MIN_DENOMINATOR)
```

本文件保留的是：① **被弃用的相似度判据**（`bigrams` / `similarity` / `novelty`），
它们仍在 `test_e3_arms.py` 里当**反例**用——钉住「相似度会把空话排最前」这个教训；
② 实验独有的具体性、产物清单、引文可核验、方向评分。

## 判据演进史（每一步都是被实测推翻的）

| 版本 | 实测结果 | 结论 |
|---|---|---|
| 词/字符二元组 Jaccard | 一句空话拿 **0.998**，比真实融合产物（0.943）还高 | **弃用**——把空话排成最「新颖」 |
| 同上，在长文本上 | 产物对母包相似度 0.05，**比两个母包之间的 0.22 还低** | **弃用**——交集被母包长度稀释 |
| **标识符归属**（现行） | 换皮（只改中文动词、标识符一个没改）新颖率 **0%** | 现行——抓得住「换个说法重述母包」 |
| 但比率本身 | 标识符 3 个时报 100%、5 个时报 0% | 比率**必须**配最小分母，否则分母不足时报「不可测」而不是 0 |

## 为什么新颖性永远不能做拒绝条件

同一批产出，**模型用英文命名 vs 中文命名，新颖率差 5 倍**——
`1 - 相似度` 甚至奖励**命名风格**。所以它只用来报告，永不用来拒绝。
"""
from __future__ import annotations

import re
from difflib import SequenceMatcher

from app.fusion.collide import (  # noqa: F401  (re-export：真源在产品侧)
    MIN_DENOMINATOR, claimed_source_verified, echo_ratio, markers, provenance,
)

# 具体性词典：这些词出现，说明在讲可指认的东西，而不是在讲形容词。
_CONCRETE = re.compile(
    r'[A-Za-z_][A-Za-z0-9_]{2,}'      # 标识符：函数名、字段名、配置键
    r'|\d+(?:\.\d+)?\s*(?:ms|s|m|h|kb|mb|gb|%)'   # 带单位的量
    r'|/[\w./-]+'                      # 路径
)

# 空洞词：出现得多就是在讲套话。
_HOLLOW = re.compile(
    r'提升|增强|优化|改进|完善|更好地|更加|显著|有效|全面|系统性|'
    r'健壮|可靠|可维护|可扩展|一致性|最佳实践'
)

# 中文停用的连接成分，切出来后不算信息。
_STOP_BIGRAMS = {'的一', '的一', '一个', '这个', '可以', '进行', '以及', '并且',
                 '通过', '对于', '能够', '需要', '使用', '提供', '实现'}


def bigrams(text: str) -> set:
    """字符二元组。中文没有空格分词，二元组比词更稳且不需要词典。"""
    cleaned = re.sub(r'\s+', '', text or '')
    return {cleaned[i:i + 2] for i in range(len(cleaned) - 1)}


def similarity(a: str, b: str) -> float:
    """两段文本的 Jaccard 相似度，0–1。"""
    sa, sb = bigrams(a), bigrams(b)
    if not sa or not sb:
        return 0.0
    sa = sa - _STOP_BIGRAMS
    sb = sb - _STOP_BIGRAMS
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


_STOP_WORDS = {
    'the', 'and', 'for', 'with', 'this', 'that', 'from', 'then', 'than',
    'are', 'was', 'were', 'has', 'have', 'had', 'not', 'but', 'you',
    'all', 'any', 'can', 'will', 'would', 'should', 'its', 'our', 'use',
}


def novelty(mechanism: str, source_a: str, source_b: str) -> dict:
    """新机制相对于两个母包有多新。

    相似度取**两者的较大值**：要「新」，就必须**对两个母包都新**。
    只对 B 新、其实就是 A 改写的，不算新。
    """
    sim_a = similarity(mechanism, source_a)
    sim_b = similarity(mechanism, source_b)
    return {'similarity_to_a': round(sim_a, 3),
            'similarity_to_b': round(sim_b, 3),
            'novelty': round(1.0 - max(sim_a, sim_b), 3)}


def specificity(text: str) -> dict:
    """具体性：具体名词密度 − 空洞词密度。

    两者都要**归一化**（每 100 字），否则长文本天然占便宜。
    """
    length = max(1, len(re.sub(r'\s+', '', text or '')))
    concrete = len(_CONCRETE.findall(text or ''))
    hollow = len(_HOLLOW.findall(text or ''))
    return {'chars': length,
            'concrete_per_100': round(concrete * 100 / length, 1),
            'hollow_per_100': round(hollow * 100 / length, 1),
            'score': round((concrete - hollow) * 100 / length, 2)}


def traceability(claim: str, source: str) -> dict:
    """「A 的贡献」这段话里的引文，行号是否真实存在。

    只认显式的 `L12` / `L12-L18` / `第 12 行` 形态——**不猜**。
    没写行号的贡献按「未验证」计，不按通过计：无法核实的引用等于没有引用。
    """
    cites = re.findall(r'(?:L|行\s*|第\s*)(\d+)(?:\s*[-–]\s*(?:L|行\s*|第\s*)?(\d+))?',
                       claim or '')
    if not cites:
        return {'cites': 0, 'verified': 0, 'ok': False, 'note': '没有可核的引文行号'}
    total_lines = len([l for l in (source or '').splitlines()])
    verified = 0
    for start, end in cites:
        hi = int(end) if end else int(start)
        if 1 <= int(start) <= hi <= max(1, total_lines):
            verified += 1
    return {'cites': len(cites), 'verified': verified,
            'ok': verified == len(cites) and verified > 0,
            'note': '' if verified == len(cites) else '有引文行号越界'}


def rate_artifact_paths(artifacts) -> dict:
    """产物清单要**具体**：`path` 得像个路径，`purpose` 不能是空话。"""
    items = list(artifacts or [])
    if not items:
        return {'count': 0, 'path_ok': 0, 'purpose_substantive': 0, 'ok': False}
    path_ok = sum(1 for a in items if re.search(r'[\w-]+\.[A-Za-z0-9]{1,6}$', str(a.get('path', ''))))
    purpose_ok = sum(1 for a in items
                     if specificity(str(a.get('purpose', '')))['score'] > 0)
    return {'count': len(items), 'path_ok': path_ok,
            'purpose_substantive': purpose_ok,
            'ok': bool(path_ok == len(items) and purpose_ok == len(items))}


def quoted_from_parents(mechanism: str, source_a: str, source_b: str) -> dict:
    """机制文本里，**有多少中文片段是直接引自母包的**。

    ## 为什么必须加这一条（2026-10-01 域4 `pairing` 臂实测）

    只看标识符时，模型**用中文转述**母包机制 → 文本里没有母包的原始标识符
    → `parent_ratio` 判成 0%。实测有一个方向被判成「新 100% / 落地 0%」，
    可它的 `from_a`/`from_b` 明明写着用了 A 的类型约束和 B 的降级告知。

    **那不是模型的产出好，是尺子在按英文标识符记账。** 同一个产出，
    模型写英文名就「有落地」、写中文就「没落地」——指标奖励的是命名风格。

    判据：机制里所有长度 ≥4 的中文连续片段，有多少能在母包原文里找到。
    只算**逐字出现**的片段，所以这是「引用」而不是「像」。
    """
    import re
    segments = [s for s in re.findall(r'[一-鿿]{4,}', mechanism or '')]
    if not segments:
        return {'fragments': 0, 'quoted': 0, 'ratio': 0.0, 'examples': []}
    pool = (source_a or '') + '\n' + (source_b or '')
    quoted = [s for s in segments if s in pool]
    return {'fragments': len(segments), 'quoted': len(quoted),
            'ratio': round(len(quoted) / len(segments), 3),
            'examples': quoted[:5]}




def score_direction_v2(candidate: dict, source_a: str, source_b: str) -> dict:
    """**第二版方向评分**：不按命名语言记账，且**分母不足就说测不出来**。

    ## 第一版错在哪（2026-10-01 实测）

    `pairing` 臂第三次新颖率 62%、第二次 11%——**同一批产出，只因命名语言不同就差 5 倍**。
    根因是第一版把方向**标题**也算进标识符：英文 snake_case 名字（`api_call`、
    `enforce_os_constraints`）在母包里找不到 → 全算「新颖」；中文名则不算。

    那是**奖励命名风格**，不是量创新。

    ## 追下去才发现更根本的是**分母太小**

    同一个方向：标识符只有 3 个时出现 100% 新颖，只有 5 个时出现 0%。
    `novel_ratio = 新数/总数` 在分母 3~5 时**根本不可用**。
    分组统计：分母<8 的标准差 26.5%，分母>=8 的只有 15.2%。

    所以第二版的做法是：**分母不足就返回 `None`（不可测），不给比率**，
    并把**绝对计数**（新造了几个标识符）作为主指标——计数没有分母问题。

    ## 三处改动

    1. **新颖性只看 `new_mechanism`**，不看 `title`——名字是包装，不是机制。
    2. **落地以「借用声明可核验」为主**（`claimed_source_verified`），
       标识符命中只作辅证。理由：实测模型**用自己的话重写**母包机制
       （中文引文命中率≈0），按标识符记账会系统性低估真实借用。
    3. **分母不足时不给比率**，只给计数与 `measurable=False`。

    旧口径**原样保留**作对照（`novelty_v1` / `grounding_v1`），
    避免「换个尺子量出来的结果」被当成改进。
    """
    mechanism = str(candidate.get('new_mechanism', ''))
    title = str(candidate.get('title', ''))

    prov = provenance(mechanism, source_a, source_b)      # 只看机制文本
    quoted = quoted_from_parents(mechanism, source_a, source_b)
    va = claimed_source_verified(str(candidate.get('from_a', '')), source_a)
    vb = claimed_source_verified(str(candidate.get('from_b', '')), source_b)
    spec = specificity(mechanism)

    # 落地 = 借用声明的可核验程度；声明为空/不可核时不按 0 计，而是「无证据」
    claims = [v['ratio'] for v in (va, vb) if v['ratio'] is not None]
    grounding = round(sum(claims) / len(claims), 3) if claims else None

    measurable = prov['markers'] >= MIN_DENOMINATOR
    novel_ratio = prov['ratio'] if measurable else None
    # **旧口径**：不设分母门槛的裸比率。它跟 `novelty_v2` 并排放着，
    # 是为了让「加了门槛之后变了多少」可核对——而不只是听我说「更严谨了」。
    # 分母 3 时它会给出 67% 这种**看着像结论其实不可信**的数字，
    # 这正是要有门槛的原因，所以它只作对照、永不参与判定。
    from app.fusion.collide import markers as _mk
    _own = _mk(candidate.get('new_mechanism', ''))
    _known = _mk(source_a) | _mk(source_b)
    novelty_raw = round(len(_own - _known) / len(_own), 3) if _own else None
    return {
        'title': title[:60],
        # **主指标：绝对计数。** 计数没有分母问题，分母 3 时它仍然是 2，
        # 而比率会把 2/3 说成「67% 新颖」——听着像个结论，其实不可信。
        'new_marker_count': prov['new'],
        'marker_count': prov['markers'],
        'measurable': measurable,
        'min_denominator': MIN_DENOMINATOR,
        # 分母不足时是 `None`，**不是 0**——0 会被当成「测出来是零」，
        # 那与「测不出来」是两件完全不同的事。
        'novelty_v2': novel_ratio,
        'novelty_raw': novelty_raw,
        'grounding_v2': grounding,
        'claim_a': va, 'claim_b': vb,
        'quoted_v2': quoted['ratio'],
        'specificity': spec['score'],
        'novelty_v1': prov['ratio'],
        'grounding_v1': prov['parent_ratio'],
        'name_markers': len(markers(title)),
        'markers_in_mechanism': prov['markers'],
        'new_examples': prov['new_examples'],
        # 「既新又落地」**只在可测且两边都有证据时**才算成立。
        'novel_and_grounded_v2': (
            measurable and novel_ratio > 0.2
            and grounding is not None and grounding > 0.2),
    }


def score_candidate(candidate: dict, source_a: str, source_b: str) -> dict:
    """给一个候选方向打总分。**全部确定性，不执行任何模型给的代码。**"""
    mechanism = str(candidate.get('new_mechanism', ''))
    prov = provenance(mechanism, source_a, source_b)
    spec = specificity(mechanism)
    tr_a = traceability(str(candidate.get('contribution_a', '')), source_a)
    tr_b = traceability(str(candidate.get('contribution_b', '')), source_b)
    art = rate_artifact_paths(candidate.get('artifacts'))
    return {
        'title': candidate.get('title', ''),
        # 新颖性 = 机制里母包没有的标识符占比（**不是** 1 - 文本相似度）
        'novelty': prov['ratio'],
        'parent_grounding': prov['parent_ratio'],
        'markers': prov['markers'],
        'new_examples': prov['new_examples'],
        'specificity': spec['score'],
        'concrete_per_100': spec['concrete_per_100'],
        'hollow_per_100': spec['hollow_per_100'],
        'traceable': tr_a['ok'] and tr_b['ok'],
        'trace_a': tr_a, 'trace_b': tr_b,
        'artifacts': art,
        # **落地与新颖必须同时成立**：全是母包的=照抄，全是新的=空谈。
        'novel_and_grounded': prov['ratio'] > 0.2 and prov['parent_ratio'] > 0.2,
    }
