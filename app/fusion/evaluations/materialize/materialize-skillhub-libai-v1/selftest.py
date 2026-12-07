"""selftest.py — exercises every public entry-point in this package.

Calls 真实 code paths with small synthetic data; exits 0 on success, 1 on failure.
"""

import sys
import traceback
from typing import List, Tuple


def _check(name, fn):
    try:
        fn()
        print(f"[OK]   {name}")
        return True
    except Exception as e:  # noqa: BLE001
        print(f"[FAIL] {name}: {e}")
        traceback.print_exc()
        return False


# ---------------------------------------------------------------------------
# signal_quality_mapping.py
# ---------------------------------------------------------------------------
def _check_signal_quality_mapping():
    from signal_quality_mapping import (
        SignalGrade,
        FeedbackSignal,
        marginal_decay,
        emergence_weight,
        QualityDimensions,
        heuristic_quality,
        SignalCollector,
        apply_signal_to_quality,
        QualityLoopResult,
        four_step_quality_loop,
        AssessmentResult,
        SignalQualityAssessor,
        _demo,
    )

    # marginal_decay exercise
    for c in (0, 1, 3, 10, 100):
        d = marginal_decay(count=c, cap=1.5, steepness=1.2)
        assert 0.0 <= d <= 1.5, d

    # emergence_weight exercise (real signature: grade, repeat_count, cross_verify_ratio)
    for c in (0, 1, 3, 10, 100):
        w = emergence_weight(
            grade=SignalGrade.VERIFIED,
            repeat_count=c,
            cross_verify_ratio=0.0,
        )
        assert 0.0 <= w <= 1.5, w

    # heuristic_quality
    dims = heuristic_quality("这是一个测试句子。它包含多种标点！还有数字42。")
    assert isinstance(dims, QualityDimensions)

    # SignalCollector + FeedbackSignal
    coll = SignalCollector(
        [
            FeedbackSignal(
                signal_id="s1",
                user_id="u1",
                owner_id="u0",
                text_id="t1",
                grade=SignalGrade.VERIFIED,
                action="like",
                timestamp="2026-01-15T10:00:00",
            )
        ]
    )
    # apply_signal_to_quality(base, signals) — base must come first as positional,
    # otherwise passing base= kwarg together with coll.signals positional triggers
    # "got multiple values for argument 'base'".
    res = apply_signal_to_quality(
        heuristic_quality("中文润色样本。需要检查流畅度与可读性。"),
        coll.signals,
    )
    assert res is not None

    # four_step_quality_loop (real signature: text, quality, trust)
    qlr = four_step_quality_loop(
        text="原始文本。也许需要改进？包含数字7。",
        quality=heuristic_quality("原始文本。也许需要改进？包含数字7。"),
        trust=0.5,
    )
    assert isinstance(qlr, QualityLoopResult)

    # SignalQualityAssessor (real signature: text_id, text)
    assessor = SignalQualityAssessor()
    out = assessor.assess(
        text_id="t1",
        text="评估文本。这是一段待测文本，包含中文标点：你好。",
    )
    assert isinstance(out, AssessmentResult)

    # _demo must be callable and side-effect free
    _demo()


# ---------------------------------------------------------------------------
# feedback_integration_tool.py
# ---------------------------------------------------------------------------
def _check_feedback_integration_tool():
    from feedback_integration_tool import (
        SignalGrade as FISignalGrade,
        FeedbackSignal as FIFeedbackSignal,
        TextQualityMetrics,
        QualityAssessment,
        WeightEmergenceAlgorithm,
        SignalClassifier,
        FeedbackCollector,
        QualityGateController,
        FeedbackIntegrationTool,
        demo,
    )

    # grade sanity (these are plain string constants)
    assert FISignalGrade.SELF_TEST != FISignalGrade.VERIFIED

    # FeedbackSignal construction (grade is a string constant)
    sigs: List[FIFeedbackSignal] = []
    grades = [
        FISignalGrade.SELF_TEST,
        FISignalGrade.SAME_OWNER,
        FISignalGrade.REPEAT,
        FISignalGrade.UNVERIFIED,
        FISignalGrade.VERIFIED,
    ]
    for i in range(5):
        sigs.append(
            FIFeedbackSignal(
                signal_id=f"sig-{i}",
                grade=grades[i],
                dimension="fluency",
                polarity=1 if i % 2 == 0 else -1,
                count=i + 1,
            )
        )

    # WeightEmergenceAlgorithm
    wea = WeightEmergenceAlgorithm(cap=1.5, steepness=1.2)
    for s in sigs:
        w = wea.weight(s.grade, s.count)
        assert isinstance(w, float)

    # SignalClassifier
    sc = SignalClassifier()
    for s in sigs:
        sc.classify(s)

    # FeedbackCollector
    fc = FeedbackCollector()
    for s in sigs:
        fc.add(s)
    assert fc.count() == len(sigs)

    # TextQualityMetrics
    tqm = TextQualityMetrics(
        fluency=0.8, accuracy=0.7, consistency=0.75, naturalness=0.6
    )
    score = tqm.aggregate()
    assert 0.0 <= score <= 1.0

    # QualityAssessment
    qa = QualityAssessment(metrics=tqm, signals=sigs)
    assert qa is not None

    # QualityGateController
    qgc = QualityGateController(threshold=0.6)
    verdict = qgc.evaluate(qa)
    assert verdict in ("pass", "fail")

    # FeedbackIntegrationTool end-to-end
    fit = FeedbackIntegrationTool()
    out = fit.run(text="中文测试。这是润色样本！", signals=sigs)
    assert out is not None

    # demo() — must execute without raising
    demo()


# ---------------------------------------------------------------------------
# quality_assessment_report.md
# ---------------------------------------------------------------------------
def _check_quality_assessment_report():
    import os
    path = os.path.join(os.path.dirname(__file__) or ".", "quality_assessment_report.md")
    assert os.path.isfile(path), f"missing {path}"
    with open(path, "r", encoding="utf-8") as f:
        content = f.read()
    assert len(content) > 0
    # very light structural assertion
    assert "#" in content, "expected at least one markdown heading"


# ---------------------------------------------------------------------------
# runner
# ---------------------------------------------------------------------------
def main() -> int:
    checks: List[Tuple[str, callable]] = [
        ("signal_quality_mapping", _check_signal_quality_mapping),
        ("feedback_integration_tool", _check_feedback_integration_tool),
        ("quality_assessment_report.md", _check_quality_assessment_report),
    ]
    results = [_check(name, fn) for name, fn in checks]
    if all(results):
        print("ALL CHECKS PASSED")
        return 0
    print("SOME CHECKS FAILED")
    return 1


if __name__ == "__main__":
    sys.exit(main())