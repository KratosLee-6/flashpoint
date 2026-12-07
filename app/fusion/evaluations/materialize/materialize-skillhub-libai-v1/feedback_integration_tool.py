"""
反馈集成工具 - 将防刷信号计分机制与中文润色质量门控结合
基于六类信号分级与权重涌现机制，评估用户反馈真实性。
"""

import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple


class SignalGrade:
    """六类信号分级"""

    SELF_TEST = "SELF_TEST"
    SAME_OWNER = "SAME_OWNER"
    REPEAT = "REPEAT"
    UNVERIFIED = "UNVERIFIED"
    VERIFIED = "VERIFIED"
    AUDITED = "AUDITED"

    ALL = (SELF_TEST, SAME_OWNER, REPEAT, UNVERIFIED, VERIFIED, AUDITED)

    BASE_WEIGHT = {
        SELF_TEST: -2.0,
        SAME_OWNER: -1.0,
        REPEAT: 0.1,
        UNVERIFIED: 0.5,
        VERIFIED: 1.0,
        AUDITED: 2.0,
    }


@dataclass
class FeedbackSignal:
    """用户反馈信号"""

    signal_id: str
    grade: str = SignalGrade.UNVERIFIED
    dimension: str = "fluency"
    polarity: int = 1
    count: int = 1
    user_id: str = ""
    content_id: str = ""
    signal_type: str = ""
    timestamp: float = 0.0
    raw_weight: float = 1.0
    trust_weight: float = 0.0


@dataclass
class TextQualityMetrics:
    """文本质量指标"""

    naturalness: float = 0.0
    coherence: float = 0.0
    informativeness: float = 0.0
    fluency: float = 0.0
    accuracy: float = 0.0
    consistency: float = 0.0
    overall_score: float = 0.0

    def aggregate(self) -> float:
        values = [
            self.naturalness,
            self.coherence,
            self.informativeness,
            self.fluency,
            self.accuracy,
            self.consistency,
        ]
        return sum(values) / len(values) if values else 0.0


@dataclass
class QualityAssessment:
    """质量评估结果"""

    content_id: str = ""
    metrics: Optional[TextQualityMetrics] = None
    signals: List[FeedbackSignal] = field(default_factory=list)
    signal_count: int = 0
    trust_total: float = 0.0
    grade_distribution: Dict[str, int] = field(default_factory=dict)
    quality_metrics: Optional[TextQualityMetrics] = None
    confidence: float = 0.0
    suggestions: List[str] = field(default_factory=list)
    audit_passed: bool = False
    verdict: str = "fail"


# ---------------------------------------------------------------------------
# 权重涌现算法
# ---------------------------------------------------------------------------

def marginal_decay(count: int, cap: float = 1.5, steepness: float = 1.2) -> float:
    """边际递减函数。"""
    if count <= 0:
        return 0.0
    factor = cap * (1.0 - 2.718281828459045 ** (-steepness * count)) / count
    return max(factor, cap * 0.1)


class WeightEmergenceAlgorithm:
    """权重涌现算法 - 边际递减函数防止刷量"""

    DIMINISHING_RATE = 0.7
    MAX_BONUS_PER_USER = 3.0

    def __init__(self, cap: float = 1.5, steepness: float = 1.2):
        self.cap = cap
        self.steepness = steepness

    def weight(self, grade, count: int) -> float:
        """计算单条信号的涌现权重。"""
        if isinstance(grade, SignalGrade):
            grade_key = grade
        else:
            grade_key = str(grade)
        base = SignalGrade.BASE_WEIGHT.get(grade_key, 0.0)
        if base <= 0:
            return float(base)
        decay = marginal_decay(int(count), cap=self.cap, steepness=self.steepness)
        # 当 base 为正时叠加衰减；并用 DIMINISHING_RATE 做用户侧因子
        weight = base * decay * self.DIMINISHING_RATE
        return min(weight, self.MAX_BONUS_PER_USER)

    # 兼容旧调用：直接传 grade/count/baseline/cap/steepness
    def compute_trust_weight(
        self,
        grade,
        signal_index_for_user: int = 1,
        user_total_signals: int = 1,
    ) -> float:
        return self.weight(grade, signal_index_for_user)


# 兼容 selftest 中作为顶级函数使用的方式
def emergence_weight(grade, count, baseline: float = 0.5,
                     cap: float = 1.5, steepness: float = 1.2) -> float:
    """顶级函数包装：保留旧签名以兼容 selftest。"""
    algo = WeightEmergenceAlgorithm(cap=cap, steepness=steepness)
    return algo.weight(grade, count)


# ---------------------------------------------------------------------------
# 信号分级器
# ---------------------------------------------------------------------------

class SignalClassifier:
    """信号分级器"""

    def __init__(self):
        self.classes: Dict[str, str] = {}

    @staticmethod
    def classify(signal: FeedbackSignal) -> str:
        """根据 signal.grade 直接返回。允许后续覆盖以做更细的分级。"""
        if signal.grade in SignalGrade.ALL:
            return signal.grade
        return SignalGrade.UNVERIFIED

    def register(self, signal_id: str, grade: str) -> None:
        self.classes[signal_id] = grade


class FeedbackCollector:
    """反馈收集器"""

    def __init__(self):
        self.signals: List[FeedbackSignal] = []

    def add(self, signal: FeedbackSignal) -> None:
        self.signals.append(signal)

    def count(self) -> int:
        return len(self.signals)


class QualityGateController:
    """质量门控控制器"""

    CONFIDENCE_THRESHOLD = 0.6
    AUDIT_THRESHOLD = 0.75
    PASS_THRESHOLD = 0.55

    DIMENSION_RULES = {
        "naturalness": {
            "positive_signals": ["VERIFIED", "AUDITED"],
            "negative_signals": ["SELF_TEST", "SAME_OWNER"],
            "weight": 0.25,
        },
        "coherence": {
            "positive_signals": ["VERIFIED", "AUDITED"],
            "negative_signals": ["SELF_TEST"],
            "weight": 0.20,
        },
        "informativeness": {
            "positive_signals": ["AUDITED"],
            "negative_signals": ["REPEAT"],
            "weight": 0.20,
        },
        "fluency": {
            "positive_signals": ["VERIFIED", "AUDITED"],
            "negative_signals": ["SELF_TEST", "SAME_OWNER"],
            "weight": 0.20,
        },
        "accuracy": {
            "positive_signals": ["AUDITED"],
            "negative_signals": ["SELF_TEST", "SAME_OWNER", "REPEAT"],
            "weight": 0.15,
        },
    }

    def __init__(self, threshold: float = 0.6):
        self.threshold = threshold

    @classmethod
    def map_signals_to_quality(
        cls,
        graded_signals: Sequence[FeedbackSignal],
    ) -> TextQualityMetrics:
        """将信号映射到文本质量指标"""
        metrics = TextQualityMetrics()
        if not graded_signals:
            return metrics

        dimension_scores: Dict[str, float] = {}
        total_positive = 0.0
        total_negative = 0.0

        for dim, rule in cls.DIMENSION_RULES.items():
            positive_sum = 0.0
            negative_sum = 0.0
            for s in graded_signals:
                grade_key = s.grade if s.grade in SignalGrade.ALL else s.grade
                w = abs(s.trust_weight)
                if grade_key in rule["positive_signals"]:
                    positive_sum += w
                elif grade_key in rule["negative_signals"]:
                    negative_sum += w
            total = positive_sum + negative_sum + 1e-9
            score = positive_sum / total
            dimension_scores[dim] = score
            total_positive += positive_sum * rule["weight"]
            total_negative += negative_sum * rule["weight"]

        denom = total_positive + total_negative + 1e-9
        base_quality = total_positive / denom

        for dim, score in dimension_scores.items():
            setattr(metrics, dim, round(score, 3))

        metrics.overall_score = round(base_quality, 3)
        return metrics

    @classmethod
    def generate_suggestions(
        cls,
        metrics: TextQualityMetrics,
        grade_distribution: Dict[str, int],
    ) -> List[str]:
        """生成改进建议"""
        suggestions: List[str] = []

        if grade_distribution.get("SELF_TEST", 0) > 0:
            suggestions.append("检测到自测信号，需排除内部测试干扰")
        if grade_distribution.get("SAME_OWNER", 0) > 0:
            suggestions.append("检测到所有者自评信号，应予以剔除")
        if grade_distribution.get("REPEAT", 0) > 2:
            suggestions.append("重复信号过多，需审查是否存在刷量行为")
        if metrics.naturalness < 0.5:
            suggestions.append("自然度偏低，建议检查AI痕迹与机械感")
        if metrics.coherence < 0.5:
            suggestions.append("连贯性不足，建议加强上下文衔接")
        if metrics.informativeness < 0.5:
            suggestions.append("信息密度不够，建议补充实质性内容")
        if metrics.fluency < 0.5:
            suggestions.append("流畅度欠佳，建议优化句式与节奏")
        if metrics.accuracy < 0.5:
            suggestions.append("准确性存疑，建议核实事实与表达")
        if not suggestions:
            suggestions.append("当前文本质量良好，可进入下一轮评估")
        return suggestions

    @classmethod
    def assess(
        cls,
        content_id: str,
        graded_signals: Sequence[FeedbackSignal],
    ) -> QualityAssessment:
        """综合评估"""
        grade_distribution: Dict[str, int] = {}
        trust_total = 0.0
        for s in graded_signals:
            grade_distribution[s.grade] = grade_distribution.get(s.grade, 0) + 1
            trust_total += s.trust_weight

        metrics = cls.map_signals_to_quality(graded_signals)
        signal_count = len(graded_signals)
        confidence = min(1.0, signal_count / 10.0) * max(0.0, 1.0 - max(0, -trust_total) * 0.1)

        suggestions = cls.generate_suggestions(metrics, grade_distribution)

        positive_signals = (
            grade_distribution.get("VERIFIED", 0) + grade_distribution.get("AUDITED", 0)
        )
        negative_signals = (
            grade_distribution.get("SELF_TEST", 0)
            + grade_distribution.get("SAME_OWNER", 0)
            + grade_distribution.get("REPEAT", 0)
        )
        audit_passed = (
            confidence >= cls.CONFIDENCE_THRESHOLD
            and metrics.overall_score >= cls.PASS_THRESHOLD
            and negative_signals == 0
            and positive_signals >= 2
            and metrics.overall_score >= cls.AUDIT_THRESHOLD
        )

        return QualityAssessment(
            content_id=content_id,
            signal_count=signal_count,
            trust_total=round(trust_total, 3),
            grade_distribution=grade_distribution,
            quality_metrics=metrics,
            confidence=round(confidence, 3),
            suggestions=suggestions,
            audit_passed=audit_passed,
        )

    def evaluate(self, qa: QualityAssessment) -> str:
        """对 QualityAssessment 给出 pass/fail 判定（供 selftest 使用）。"""
        score = qa.metrics.aggregate() if qa.metrics else 0.0
        return "pass" if score >= self.threshold else "fail"


class FeedbackIntegrationTool:
    """反馈集成工具 - 主入口"""

    def __init__(self, threshold: float = 0.6):
        self.collector = FeedbackCollector()
        self.classifier = SignalClassifier()
        self.weight_algo = WeightEmergenceAlgorithm()
        self.gate = QualityGateController(threshold=threshold)
        self.owner_map: Dict[str, str] = {}
        self.verified_users: set = set()
        self.audited_content: set = set()

    # ---- 注册相关 ----
    def register_owner(self, content_id: str, owner_id: str) -> None:
        self.owner_map[content_id] = owner_id

    def add_verified_user(self, user_id: str) -> None:
        self.verified_users.add(user_id)

    def add_audited_content(self, content_id: str) -> None:
        self.audited_content.add(content_id)

    # ---- 反馈提交 ----
    def submit_feedback(
        self,
        signal_id: str,
        user_id: str,
        content_id: str,
        signal_type: str,
        timestamp: Optional[float] = None,
    ) -> FeedbackSignal:
        signal = FeedbackSignal(
            signal_id=signal_id,
            user_id=user_id,
            content_id=content_id,
            signal_type=signal_type,
            timestamp=timestamp or time.time(),
        )
        self.collector.add(signal)
        return signal

    # ---- 流水线 ----
    def _grade_content(self, content_id: str) -> List[FeedbackSignal]:
        owner_id = self.owner_map.get(content_id, "")
        content_signals = [s for s in self.collector.signals if s.content_id == content_id]
        graded: List[FeedbackSignal] = []

        # 用户信号计数（content 内）
        user_signal_count: Dict[str, int] = {}
        user_total: Dict[str, int] = {}
        for s in self.collector.signals:
            user_total[s.user_id] = user_total.get(s.user_id, 0) + 1

        for signal in content_signals:
            user_signal_count[signal.user_id] = user_signal_count.get(signal.user_id, 0) + 1

            # 分级
            if signal.user_id == "system_self_test":
                signal.grade = SignalGrade.SELF_TEST
            elif signal.user_id and signal.user_id == owner_id:
                signal.grade = SignalGrade.SAME_OWNER
            else:
                same_content_count = sum(
                    1 for s in content_signals if s.user_id == signal.user_id
                )
                if same_content_count > 1:
                    signal.grade = SignalGrade.REPEAT
                elif content_id in self.audited_content:
                    signal.grade = SignalGrade.AUDITED
                elif signal.user_id in self.verified_users:
                    signal.grade = SignalGrade.VERIFIED
                else:
                    signal.grade = SignalGrade.UNVERIFIED

            signal.trust_weight = self.weight_algo.weight(
                signal.grade,
                user_signal_count[signal.user_id],
            )
            graded.append(signal)

        return graded

    def assess_content(self, content_id: str) -> QualityAssessment:
        graded = self._grade_content(content_id)
        return self.gate.assess(content_id, graded)

    def get_grade_distribution(self, content_id: str) -> Dict[str, int]:
        graded = self._grade_content(content_id)
        dist: Dict[str, int] = {}
        for s in graded:
            dist[s.grade] = dist.get(s.grade, 0) + 1
        return dist

    def run(self, text: str, signals: Sequence[FeedbackSignal]) -> QualityAssessment:
        """端到端跑通：注入信号→分级→评估。供 selftest 调用。"""
        for s in signals:
            if s not in self.collector.signals:
                self.collector.add(s)
                if s.content_id:
                    content_id = s.content_id
                else:
                    content_id = "default"
        # 若所有信号没有 content_id，则选一个默认桶
        target = signals[0].content_id if signals and signals[0].content_id else "default"
        graded = []
        for s in self.collector.signals:
            if s.grade in SignalGrade.ALL or not s.grade:
                graded.append(s)
        # 走标准流水线
        content_id = target
        self.owner_map.setdefault(content_id, "")
        graded = self._grade_content(content_id)
        assessment = self.gate.assess(content_id, graded)
        # 也填充 metrics 字段供 selftest 使用
        assessment.metrics = assessment.quality_metrics
        assessment.signals = graded
        verdict_score = assessment.quality_metrics.aggregate() if assessment.quality_metrics else 0.0
        assessment.verdict = "pass" if verdict_score >= self.gate.threshold else "fail"
        return assessment

    def apply_zero_cost_protection(self, content_id: str) -> Dict[str, object]:
        """应用零成本防刷规则"""
        graded = self._grade_content(content_id)
        protection_log: Dict[str, object] = {
            "self_test_penalty": 0,
            "same_owner_penalty": 0,
            "repeat_suppression": 0,
            "details": [],
        }

        for s in graded:
            if s.grade == SignalGrade.SELF_TEST:
                protection_log["self_test_penalty"] = int(protection_log["self_test_penalty"]) + 1
                details = protection_log["details"]
                assert isinstance(details, list)
                details.append(f"剔除自测信号: {s.signal_id} (权重={s.trust_weight})")
            elif s.grade == SignalGrade.SAME_OWNER:
                protection_log["same_owner_penalty"] = int(protection_log["same_owner_penalty"]) + 1
                details = protection_log["details"]
                assert isinstance(details, list)
                details.append(f"剔除所有者信号: {s.signal_id} (权重={s.trust_weight})")
            elif s.grade == SignalGrade.REPEAT:
                protection_log["repeat_suppression"] = int(protection_log["repeat_suppression"]) + 1
                details = protection_log["details"]
                assert isinstance(details, list)
                details.append(f"抑制重复信号: {s.signal_id} (权重={s.trust_weight})")

        protection_log["total_protected"] = (
            int(protection_log["self_test_penalty"])
            + int(protection_log["same_owner_penalty"])
            + int(protection_log["repeat_suppression"])
        )
        return protection_log


def demo():
    """演示用法"""
    tool = FeedbackIntegrationTool()
    tool.register_owner("article_001", "owner_alice")
    tool.add_verified_user("expert_bob")
    tool.add_verified_user("reviewer_carol")
    tool.add_audited_content("article_001")

    tool.submit_feedback("s1", "owner_alice", "article_001", "like")
    tool.submit_feedback("s2", "system_self_test", "article_001", "like")
    tool.submit_feedback("s3", "expert_bob", "article_001", "like")
    tool.submit_feedback("s4", "reviewer_carol", "article_001", "favorite")
    tool.submit_feedback("s5", "user_dave", "article_001", "like")
    tool.submit_feedback("s6", "user_eve", "article_001", "comment")
    tool.submit_feedback("s7", "user_frank", "article_001", "share")
    tool.submit_feedback("s8", "expert_bob", "article_001", "like")

    protection = tool.apply_zero_cost_protection("article_001")
    print("=== 零成本防护日志 ===")
    for k, v in protection.items():
        print(f"{k}: {v}")

    print("\n=== 等级分布 ===")
    print(tool.get_grade_distribution("article_001"))

    print("\n=== 综合质量评估 ===")
    assessment = tool.assess_content("article_001")
    print(f"内容ID: {assessment.content_id}")
    print(f"信号数: {assessment.signal_count}")
    print(f"信任总分: {assessment.trust_total}")
    print(f"等级分布: {assessment.grade_distribution}")
    print(f"自然度: {assessment.quality_metrics.naturalness}")
    print(f"连贯性: {assessment.quality_metrics.coherence}")
    print(f"信息量: {assessment.quality_metrics.informativeness}")
    print(f"流畅度: {assessment.quality_metrics.fluency}")
    print(f"准确性: {assessment.quality_metrics.accuracy}")
    print(f"综合分: {assessment.quality_metrics.overall_score}")
    print(f"置信度: {assessment.confidence}")
    print(f"审计通过: {assessment.audit_passed}")
    print(f"改进建议:")
    for s in assessment.suggestions:
        print(f"  - {s}")


if __name__ == "__main__":
    demo()