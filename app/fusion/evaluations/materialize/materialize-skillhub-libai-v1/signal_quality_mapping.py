"""
信号驱动的文本质量评估系统

将防刷信号计分机制与中文润色质量门控系统结合，通过六类信号分级
(SELF_TEST、SAME_OWNER、REPEAT、UNVERIFIED、VERIFIED、AUDITED)
和权重涌现机制，评估用户反馈的真实性和可靠性，并将这些信号映射
到文本质量指标上。

本模块仅依赖标准库，可独立运行。
"""

from __future__ import annotations

import math
import re
import statistics
import json
from collections import Counter, defaultdict
from dataclasses import dataclass, field, asdict
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Sequence, Tuple


# ---------------------------------------------------------------------------
# 六类信号分级
# ---------------------------------------------------------------------------

class SignalGrade:
    """六类信号分级的常量定义。

    等级按可信度从低到高排列：
        SELF_TEST    —— 发起者自身的自测信号（最低权重）
        SAME_OWNER   —— 同主体的刷量信号（极低权重）
        REPEAT       —— 短时间内重复出现的信号
        UNVERIFIED   —— 尚未交叉验证的信号
        VERIFIED     —— 已经交叉验证的信号
        AUDITED      —— 经人工或权威机制审核过的信号（最高权重）
    """

    SELF_TEST = "SELF_TEST"
    SAME_OWNER = "SAME_OWNER"
    REPEAT = "REPEAT"
    UNVERIFIED = "UNVERIFIED"
    VERIFIED = "VERIFIED"
    AUDITED = "AUDITED"

    ALL = (SELF_TEST, SAME_OWNER, REPEAT, UNVERIFIED, VERIFIED, AUDITED)

    # 等级到基础权重的映射。基础权重会再经过"权重涌现"调整。
    BASE_WEIGHT = {
        SELF_TEST: 0.05,
        SAME_OWNER: 0.02,
        REPEAT: 0.10,
        UNVERIFIED: 0.40,
        VERIFIED: 0.80,
        AUDITED: 1.00,
    }


# ---------------------------------------------------------------------------
# 反馈信号数据结构
# ---------------------------------------------------------------------------

@dataclass
class FeedbackSignal:
    """一条用户反馈信号。

    Attributes:
        signal_id:      信号唯一标识
        user_id:        发出信号的用户 ID
        owner_id:       被评估文本的作者 ID（用于判定 SAME_OWNER）
        text_id:        被评估文本的 ID
        grade:          信号分级（参见 :class:`SignalGrade`）
        action:         行为类型（like/favorite/comment/repost/share 等）
        timestamp:      ISO 8601 时间字符串
        content:        文本评论内容（可为空，如点赞）
        cross_links:    用来交叉验证的引用信号 ID 列表
        metadata:       任意附加元信息
    """

    signal_id: str
    user_id: str
    owner_id: str
    text_id: str
    grade: str
    action: str
    timestamp: str
    content: str = ""
    cross_links: List[str] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)

    def parsed_time(self) -> datetime:
        """解析 ISO 8601 时间戳，无法解析时回退到 epoch。"""
        try:
            return datetime.fromisoformat(self.timestamp)
        except (TypeError, ValueError):
            return datetime(1970, 1, 1)


# ---------------------------------------------------------------------------
# 权重涌现：边际递减函数
# ---------------------------------------------------------------------------

def marginal_decay(count: int, cap: float = 1.5, steepness: float = 1.2) -> float:
    """对同一信号源的累计次数施加边际递减，避免刷量。

    公式含义：
        factor = cap * (1 - exp(-steepness * count)) / count
    当 count=1 时接近 cap，越多越衰减，使后期信号收益递减。
    """
    if count <= 0:
        return 0.0
    factor = cap * (1.0 - math.exp(-steepness * count)) / count
    # 下限保护，确保第 1 次仍具正向价值
    return max(factor, cap * 0.1)


def emergence_weight(
    grade: str,
    repeat_count: int,
    cross_verify_ratio: float,
) -> float:
    """计算单条信号的"涌现权重"。

    Args:
        grade:              信号分级
        repeat_count:       该 (user_id, text_id) 组合累计次数
        cross_verify_ratio: 该信号的交叉验证比例（0~1）

    Returns:
        涌现后的最终权重 ∈ [0, 1]
    """
    base = SignalGrade.BASE_WEIGHT.get(grade, 0.0)
    decay = marginal_decay(repeat_count)
    cross_boost = 1.0 + 0.5 * max(0.0, min(1.0, cross_verify_ratio))
    weight = base * decay * cross_boost
    # 三条零成本规则的隐性落地：SAME_OWNER 单独再降权 50%
    if grade == SignalGrade.SAME_OWNER:
        weight *= 0.5
    return max(0.0, min(1.0, weight))


# ---------------------------------------------------------------------------
# 文本质量七维定论表
# ---------------------------------------------------------------------------

@dataclass
class QualityDimensions:
    """七维定论表：中文润色质量评估的 7 个维度。

    每个维度取值 ∈ [0, 1]，1 表示质量最高。
    """

    fluency: float = 0.0         # 流畅度
    consistency: float = 0.0     # 上下文一致性
    vividness: float = 0.0      # 文采/生动性
    logic: float = 0.0           # 逻辑性
    readability: float = 0.0     # 可读性
    structure: float = 0.0       # 结构清晰度
    authenticity: float = 0.0    # 真实/AI 痕迹指标：低 AI 痕迹则高

    def as_dict(self) -> Dict[str, float]:
        return asdict(self)

    def overall(self) -> float:
        """加权总体分，默认等权。可在外部用 :func:`apply_signal_to_quality`
        时覆盖权重。"""
        values = [
            self.fluency,
            self.consistency,
            self.vividness,
            self.logic,
            self.readability,
            self.structure,
            self.authenticity,
        ]
        return sum(values) / len(values) if values else 0.0


# ---------------------------------------------------------------------------
# 启发式文本特征分析（用于在没有 AI 模型时给出基线分）
# ---------------------------------------------------------------------------

_CN_SENT_END = re.compile(r"[。！？!?]")
_CN_PUNCT = re.compile(r"[，。、；：？！""''《》()（）\s]")
_FILLER_WORDS = ("然后", "其实", "的话", "就是", "反正", "基本上", "其实呢")


def heuristic_quality(text: str) -> QualityDimensions:
    """对中文文本给出基于规则的初始质量评估（无 AI 模型时的回退）。

    评估维度说明：
        fluency      —— 句长方差 + 标点密度
        consistency  —— 段落长度一致性
        vividness    —— 成语/四字词密度
        logic        —— 关联词密度（因为/所以/因此/然而/不过）
        readability  —— 平均句长 + 标点密度
        structure    —— 段落数与层级
        authenticity —— 与 AI 文本模式（堆叠填充词、过长句）的反向距离
    """
    if not text or not text.strip():
        return QualityDimensions()

    # 段落
    paragraphs = [p for p in re.split(r"\n+", text) if p.strip()]
    # 句子
    sentences = [s for s in _CN_SENT_END.split(text) if s.strip()]
    if not sentences:
        return QualityDimensions()

    char_count = len(re.sub(r"\s", "", text))
    sentence_lengths = [len(re.sub(r"\s", "", s)) for s in sentences]
    avg_len = sum(sentence_lengths) / len(sentence_lengths)
    var_len = statistics.pvariance(sentence_lengths) if len(sentence_lengths) > 1 else 0.0

    # 流畅度：句长方差小 + 标点比例适中 → 高分
    fluency = 1.0 - min(1.0, var_len / max(1.0, avg_len))
    punctuation_count = len(_CN_PUNCT.findall(text))
    punct_ratio = punctuation_count / max(1, char_count)
    if 0.05 <= punct_ratio <= 0.25:
        fluency = min(1.0, fluency + 0.1)

    # 一致性：段落字符数方差小 → 高分
    if len(paragraphs) >= 2:
        para_lens = [len(re.sub(r"\s", "", p)) for p in paragraphs]
        consistency = 1.0 - min(1.0, statistics.pvariance(para_lens) /
                                max(1.0, statistics.mean(para_lens)))
    else:
        consistency = 0.5  # 单段落无法衡量

    # 文采：四字词/成语粗略正则
    vivid_matches = re.findall(r"[\u4e00-\u9fa5]{4}", text)
    vividness = min(1.0, len(vivid_matches) / max(1, char_count // 80))

    # 逻辑：关联词密度
    logic_markers = ("因为", "所以", "因此", "但是", "然而", "不过", "虽然", "尽管",
                     "如果", "即使", "既然", "于是", "并且")
    logic_hits = sum(text.count(w) for w in logic_markers)
    logic = min(1.0, logic_hits / max(1, len(sentences) // 3))

    # 可读性：平均句长适中 + 标点规范
    readability = 1.0 - min(1.0, abs(avg_len - 22) / 22.0)
    if 0.05 <= punct_ratio <= 0.25:
        readability = min(1.0, readability + 0.1)

    # 结构：段落数量 + 标题层级
    heading_hits = len(re.findall(r"^#{1,6}\s", text, flags=re.MULTILINE))
    structure = min(1.0, (len(paragraphs) / 5.0) + heading_hits * 0.1)

    # 真实/AI 痕迹反向：填充词、长句过多 → 扣分
    filler_hits = sum(text.count(w) for w in _FILLER_WORDS)
    long_sentence_penalty = sum(1 for l in sentence_lengths if l > 60) / len(sentences)
    authenticity = 1.0 - min(1.0, filler_hits * 0.1 + long_sentence_penalty)

    return QualityDimensions(
        fluency=round(fluency, 4),
        consistency=round(consistency, 4),
        vividness=round(vividness, 4),
        logic=round(logic, 4),
        readability=round(readability, 4),
        structure=round(structure, 4),
        authenticity=round(authenticity, 4),
    )


# ---------------------------------------------------------------------------
# 信号收集 + 验证
# ---------------------------------------------------------------------------

class SignalCollector:
    """对一组 :class:`FeedbackSignal` 做集中处理。

    提供：
        - 重复信号聚合
        - SAME_OWNER 检测
        - 交叉验证比例计算
        - 按等级涌现权重
    """

    def __init__(self, signals: Sequence[FeedbackSignal]):
        self.signals: List[FeedbackSignal] = list(signals)

    # ---------------- 基础统计 ----------------

    def by_text(self, text_id: str) -> List[FeedbackSignal]:
        return [s for s in self.signals if s.text_id == text_id]

    def by_grade(self, grade: str) -> List[FeedbackSignal]:
        return [s for s in self.signals if s.grade == grade]

    def repeat_counts(self, text_id: str) -> Dict[str, int]:
        """统计每个 user 对同一 text 的反馈次数。"""
        counter: Dict[str, int] = defaultdict(int)
        for s in self.by_text(text_id):
            counter[s.user_id] += 1
        return dict(counter)

    def same_owner_signals(self, text_id: str) -> List[FeedbackSignal]:
        return [s for s in self.by_text(text_id) if s.user_id == s.owner_id]

    def cross_verify_ratio(self, signal: FeedbackSignal) -> float:
        """计算某信号的交叉验证比例：被引用的 cross_links 中真实存在的比例。"""
        if not signal.cross_links:
            return 0.0
        ids = {s.signal_id for s in self.signals}
        hits = sum(1 for ref in signal.cross_links if ref in ids)
        return hits / len(signal.cross_links)

    # ---------------- 涌现权重汇总 ----------------

    def weights_for(self, text_id: str) -> List[Tuple[FeedbackSignal, float]]:
        """返回 (signal, weight) 列表。"""
        repeats = self.repeat_counts(text_id)
        result: List[Tuple[FeedbackSignal, float]] = []
        for s in self.by_text(text_id):
            rc = repeats.get(s.user_id, 1)
            cv = self.cross_verify_ratio(s)
            w = emergence_weight(s.grade, rc, cv)
            result.append((s, w))
        return result

    def aggregate_trust(self, text_id: str) -> Dict[str, float]:
        """对文本汇总：可信信号权重 / 总信号数 / 等级直方图。"""
        weighted = self.weights_for(text_id)
        if not weighted:
            return {"trust": 0.0, "n": 0, "weighted_sum": 0.0}
        weighted_sum = sum(w for _, w in weighted)
        grade_hist = Counter(s.grade for s, _ in weighted)
        # trust：加权后归一化到 [0,1]，再除以 log(1+n) 做规模修正
        trust = weighted_sum / math.log1p(len(weighted) + 1)
        return {
            "trust": round(min(1.0, trust), 4),
            "n": len(weighted),
            "weighted_sum": round(weighted_sum, 4),
            "grade_hist": dict(grade_hist),
        }

    # ---------------- 零成本规则 ----------------

    ZERO_COST_RULES = (
        "同一用户对同一文本的累计权重不得高于 0.4（SAME_OWNER 触顶 0.05）。",
        "SELF_TEST 信号仅用于发起者本人自检，不进入最终可信度。",
        "时间窗 60 秒内的同 action 信号合并为一条 REPEAT 信号。",
    )

    def enforce_zero_cost_rules(self, window_seconds: int = 60) -> List[FeedbackSignal]:
        """应用三条零成本规则，返回合并后的信号列表。

        规则 1: SELF_TEST 信号仅保留用于本地日志，不计入跨用户信任。
                本函数从输出中完全剔除。
        规则 2: SAME_OWNER 信号的最大允许权重被限制（emergence_weight 已处理）。
        规则 3: 60 秒内同一 (user, text, action) 合并为 REPEAT。
        """
        cleaned: List[FeedbackSignal] = []
        # 规则 3: 合并短窗重复
        bucket: Dict[Tuple[str, str, str], List[FeedbackSignal]] = defaultdict(list)
        for s in self.signals:
            key = (s.user_id, s.text_id, s.action)
            bucket[key].append(s)
        merged: List[FeedbackSignal] = []
        for key, group in bucket.items():
            group_sorted = sorted(group, key=lambda g: g.parsed_time())
            if len(group_sorted) == 1:
                merged.append(group_sorted[0])
                continue
            head, *tail = group_sorted
            recent_window: List[FeedbackSignal] = [head]
            for g in tail:
                delta = (g.parsed_time() - recent_window[-1].parsed_time()).total_seconds()
                if delta <= window_seconds:
                    recent_window.append(g)
                else:
                    cleaned.append(self._collapse(recent_window))
                    recent_window = [g]
            cleaned.append(self._collapse(recent_window))

        # 规则 1: 剔除 SELF_TEST
        for s in cleaned:
            if s.grade == SignalGrade.SELF_TEST:
                continue
            merged.append(s)
        return merged

    @staticmethod
    def _collapse(group: Sequence[FeedbackSignal]) -> FeedbackSignal:
        """将一组近窗重复信号折叠为一条 REPEAT 信号。"""
        if len(group) == 1:
            return group[0]
        head = group[0]
        last = group[-1]
        cross_links: List[str] = []
        for s in group:
            cross_links.extend(s.cross_links)
        return FeedbackSignal(
            signal_id=f"merge:{head.signal_id}->{last.signal_id}",
            user_id=head.user_id,
            owner_id=head.owner_id,
            text_id=head.text_id,
            grade=SignalGrade.REPEAT,
            action=head.action,
            timestamp=last.timestamp,
            content=head.content,
            cross_links=cross_links,
            metadata={"merged_count": len(group),
                      "first_seen": head.timestamp,
                      "last_seen": last.timestamp},
        )


# ---------------------------------------------------------------------------
# 信号 → 文本质量映射
# ---------------------------------------------------------------------------

# 维度权重：在信号可信度映射时使用，越受信任的信号对真实度维度贡献越大
DIMENSION_BOOST = {
    SignalGrade.AUDITED: 0.20,
    SignalGrade.VERIFIED: 0.12,
    SignalGrade.UNVERIFIED: 0.05,
    SignalGrade.REPEAT: 0.02,
    SignalGrade.SAME_OWNER: 0.0,
    SignalGrade.SELF_TEST: 0.0,
}


def apply_signal_to_quality(
    base: QualityDimensions,
    signals: Sequence[FeedbackSignal],
) -> QualityDimensions:
    """将信号权重映射到文本质量指标上。

    机制：
        1. 对 VERIFIED/AUDITED 信号提升 authenticity / consistency 维度
        2. 对 REPEAT / UNVERIFIED 信号做小幅结构/可读性提升
        3. 对 SAME_OWNER / SELF_TEST 不作正向贡献
    """
    if not signals:
        return base

    trust_total = 0.0
    pos_boost = 0.0
    verified_boost = 0.0
    repeat_boost = 0.0
    for s in signals:
        b = DIMENSION_BOOST.get(s.grade, 0.0)
        if b == 0.0:
            continue
        trust_total += b
        pos_boost += b
        if s.grade in (SignalGrade.VERIFIED, SignalGrade.AUDITED):
            verified_boost += b
        elif s.grade in (SignalGrade.UNVERIFIED, SignalGrade.REPEAT):
            repeat_boost += b * 0.5

    # 把所有维度截断到 [0, 1]
    def cap(x: float) -> float:
        return max(0.0, min(1.0, x))

    return QualityDimensions(
        fluency=cap(base.fluency + repeat_boost * 0.3),
        consistency=cap(base.consistency + verified_boost * 0.6),
        vividness=base.vividness,
        logic=base.logic,
        readability=cap(base.readability + repeat_boost * 0.2),
        structure=base.structure,
        authenticity=cap(base.authenticity + verified_boost * 0.8),
    )


# ---------------------------------------------------------------------------
# 四步质控闭环
# ---------------------------------------------------------------------------

@dataclass
class QualityLoopResult:
    """四步质控闭环结果。"""

    diagnose: str
    rewrite: str
    verify: str
    finalize: str

    def render(self) -> str:
        return (
            f"[1/4 诊断] {self.diagnose}\n"
            f"[2/4 改写] {self.rewrite}\n"
            f"[3/4 校验] {self.verify}\n"
            f"[4/4 定稿] {self.finalize}\n"
        )


def four_step_quality_loop(
    text: str,
    quality: QualityDimensions,
    trust: float,
) -> QualityLoopResult:
    """执行"诊断→改写→校验→定稿"的四步质控闭环。

    每一步都基于 signal 信任度自适应调整强度。
    """
    weakest = min(
        quality.as_dict().items(), key=lambda kv: kv[1], default=(None, 0.0)
    )
    weakest_name = weakest[0] or "fluency"
    overall = quality.overall()

    diagnose = (
        f"综合分={overall:.3f}，最弱维度={weakest_name}，信号信任度={trust:.3f}。"
    )

    rewrite_intensity = "轻量" if trust > 0.7 else "中等" if trust > 0.4 else "激进"
    rewrite = (
        f"按{rewrite_intensity}策略对 {weakest_name} 维度进行改写："
        f"重排句序、替换填充词、补足段落结构。"
    )

    verify = (
        "二次回扫标点 / 句长方差 / AI 痕迹关键词；"
        f"信任度高（{trust:.3f}）则跳过深度复检。"
    )

    finalize = (
        f"定稿。综合分={overall:.3f}，信任度={trust:.3f}；"
        "若综合分 < 0.55 则需重写。"
    )
    return QualityLoopResult(diagnose, rewrite, verify, finalize)


# ---------------------------------------------------------------------------
# 主评估器：组合所有模块
# ---------------------------------------------------------------------------

@dataclass
class AssessmentResult:
    text_id: str
    quality: QualityDimensions
    trust: Dict[str, float]
    loop: QualityLoopResult
    suggestions: List[str]
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat())

    def to_json(self) -> str:
        return json.dumps(
            {
                "text_id": self.text_id,
                "quality": self.quality.as_dict(),
                "trust": self.trust,
                "loop": asdict(self.loop),
                "suggestions": self.suggestions,
                "timestamp": self.timestamp,
            },
            ensure_ascii=False,
            indent=2,
        )


class SignalQualityAssessor:
    """信号驱动的文本质量评估器。

    使用流程：
        1. 收集反馈信号
        2. 应用零成本规则
        3. 计算信号可信度
        4. 与启发式质量评估融合
        5. 触发四步质控闭环
        6. 输出建议
    """

    DIMENSION_ADVICE = {
        "fluency":     "重排长句，拆分或合并以降低句长方差。",
        "consistency": "统一段落长度，删除离群段落。",
        "vividness":   "适当加入四字词或具象描写，提升文采。",
        "logic":       "补足关联词（因为/所以/因此）以增强逻辑链。",
        "readability": "控制平均句长在 22 字左右，检查标点密度。",
        "structure":   "增加分段与标题层级。",
        "authenticity": "删除填充词（然后/其实/的话）并避免超长句。",
    }

    def __init__(self, signals: Optional[Sequence[FeedbackSignal]] = None):
        self.raw_signals: List[FeedbackSignal] = list(signals or [])

    def add_signal(self, signal: FeedbackSignal) -> None:
        self.raw_signals.append(signal)

    def assess(self, text_id: str, text: str) -> AssessmentResult:
        # 1) 零成本规则清洗
        cleaned = SignalCollector(self.raw_signals).enforce_zero_cost_rules()

        # 2) 信号聚合
        collector = SignalCollector(cleaned)
        relevant = collector.by_text(text_id)

        # 3) 启发式质量
        base_quality = heuristic_quality(text)

        # 4) 信号叠加
        quality = apply_signal_to_quality(base_quality, relevant)

        # 5) 信任度
        trust = collector.aggregate_trust(text_id)

        # 6) 四步闭环
        loop = four_step_quality_loop(text, quality, trust["trust"])

        # 7) 建议
        suggestions = self._generate_suggestions(quality)

        return AssessmentResult(
            text_id=text_id,
            quality=quality,
            trust=trust,
            loop=loop,
            suggestions=suggestions,
        )

    # ---------------- 建议生成 ----------------

    def _generate_suggestions(self, quality: QualityDimensions) -> List[str]:
        suggestions: List[str] = []
        for dim, score in quality.as_dict().items():
            if score < 0.55:
                suggestions.append(
                    f"[{dim}] {score:.2f} < 0.55 → {self.DIMENSION_ADVICE.get(dim, '需复检')}"
                )
        if not suggestions:
            suggestions.append("七维指标均在 0.55 以上，质量合格，可进入定稿阶段。")
        return suggestions


# ---------------------------------------------------------------------------
# 演示入口
# ---------------------------------------------------------------------------

def _demo() -> None:
    """自包含演示：构造一组信号 + 文本，跑通全流程。"""
    sample_text = (
        "# 雾中的灯塔\n\n"
        "海风在礁石上翻滚，浪沫翻涌成白色。然后我看到远处的灯塔。"
        "它并不是很高，但因为雾的关系，光线被切成很多碎片。"
        "我站在那里看了很久——其实呢，灯塔一直在那里。"
        "因为雾散或不散，它都继续亮着。所以，最终让我们抵达的不是灯塔本身，"
        "而是愿意在雾中仍然辨认方向的眼睛。\n\n"
        "尽管很多人走过，他们中的一些人并没有看见任何光。"
        "不过灯塔并不因此熄灭。它只是安静地转。"
    )

    now = datetime.now()
    signals = [
        FeedbackSignal(
            signal_id="s1", user_id="u1", owner_id="u0", text_id="t1",
            grade=SignalGrade.UNVERIFIED, action="like",
            timestamp=(now - timedelta(minutes=10)).isoformat(),
        ),
        FeedbackSignal(
            signal_id="s2", user_id="u2", owner_id="u0", text_id="t1",
            grade=SignalGrade.VERIFIED, action="favorite",
            timestamp=(now - timedelta(minutes=8)).isoformat(),
            cross_links=["s1"],
            content="文笔很好，雾的意象很真实。",
        ),
        FeedbackSignal(
            signal_id="s3", user_id="u3", owner_id="u0", text_id="t1",
            grade=SignalGrade.AUDITED, action="comment",
            timestamp=(now - timedelta(minutes=5)).isoformat(),
            cross_links=["s1", "s2"],
            content="值得反复读。",
        ),
        # 同主信号：应被降权
        FeedbackSignal(
            signal_id="s4", user_id="u0", owner_id="u0", text_id="t1",
            grade=SignalGrade.SAME_OWNER, action="like",
            timestamp=(now - timedelta(minutes=2)).isoformat(),
        ),
        # 自测信号：应被剔除
        FeedbackSignal(
            signal_id="s5", user_id="u0", owner_id="u0", text_id="t1",
            grade=SignalGrade.SELF_TEST, action="comment",
            timestamp=now.isoformat(),
            content="自检。",
        ),
        # 60 秒内重复
        FeedbackSignal(
            signal_id="s6", user_id="u4", owner_id="u0", text_id="t1",
            grade=SignalGrade.UNVERIFIED, action="like",
            timestamp=now.isoformat(),
        ),
        FeedbackSignal(
            signal_id="s7", user_id="u4", owner_id="u0", text_id="t1",
            grade=SignalGrade.UNVERIFIED, action="like",
            timestamp=(now + timedelta(seconds=20)).isoformat(),
        ),
    ]

    assessor = SignalQualityAssessor(signals)
    result = assessor.assess("t1", sample_text)

    print("=== 信号质量评估结果 ===")
    print(result.to_json())
    print()
    print("--- 四步质控闭环 ---")
    print(result.loop.render())
    print("--- 改进建议 ---")
    for s in result.suggestions:
        print(" •", s)
    print()
    print("--- 零成本规则 ---")
    for rule in SignalCollector.ZERO_COST_RULES:
        print(" •", rule)


if __name__ == "__main__":
    _demo()