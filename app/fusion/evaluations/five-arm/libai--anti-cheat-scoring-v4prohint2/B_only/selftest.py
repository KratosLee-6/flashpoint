import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from qc_signal_ledger import (
    QcSignalLedger,
    QcRecord,
    SELF_TEST,
    UNVERIFIED,
    VERIFIED,
    AUDITED,
    _self_check,
)


def check_sat():
    """边际递减：重复自检累积记分低于一次带数值复跑"""
    with tempfile.TemporaryDirectory() as tmp:
        ledger = QcSignalLedger(Path(tmp) / "signals.json")
        # 两次 SELF_TEST 自检
        ledger.record(
            task_id="pkg_a",
            terminal_id="term_1",
            owner="o",
            level=SELF_TEST,
        )
        ledger.record(
            task_id="pkg_a",
            terminal_id="term_1",
            owner="o",
            level=SELF_TEST,
        )
        # 一次 VERIFIED 带数值复跑
        ledger.record(
            task_id="pkg_a",
            terminal_id="term_2",
            owner="other",
            level=VERIFIED,
            numeric_value=100.0,
            content_hash="hash",
            value_match=True,
        )
        ledger.commit()
        scores = ledger.score_task("pkg_a")
        total_self = scores[SELF_TEST]
        verified_score = scores[VERIFIED]
        if total_self >= verified_score:
            return False, f"self {total_self} >= verified {verified_score}"
        return True, ""


def check_unverified_not_passed():
    """伪验证样本被记 UNVERIFIED 或 SELF_TEST 级且不产生已达标结论"""
    with tempfile.TemporaryDirectory() as tmp:
        ledger = QcSignalLedger(Path(tmp) / "signals.json")
        ledger.record(
            task_id="pkg_fake",
            terminal_id="term_1",
            owner="o",
            level=UNVERIFIED,
        )
        ledger.commit()
        if ledger.has_qualifying_signal("pkg_fake"):
            return False, "UNVERIFIED 被当成已达标"
        ledger.record(
            task_id="pkg_self",
            terminal_id="term_1",
            owner="o",
            level=SELF_TEST,
        )
        ledger.commit()
        if ledger.has_qualifying_signal("pkg_self"):
            return False, "SELF_TEST 被当成已达标"
        return True, ""


def check_weight_source_label():
    """权重来源字段如实标注 derived 或 default"""
    with tempfile.TemporaryDirectory() as tmp:
        ledger = QcSignalLedger(Path(tmp) / "signals.json")
        weights, source, meta = ledger.derive_weights(min_samples=100)
        if source not in ("derived", "default"):
            return False, f"source={source}"
        return True, ""


def check_self_check_function():
    """调用 _self_check 函数，应该能运行不抛异常"""
    try:
        _self_check()
        return True, ""
    except Exception as e:
        return False, str(e)


CHECKS = [
    ("sat_marginal", check_sat),
    ("unverified_not_verified", check_unverified_not_passed),
    ("weight_source_label", check_weight_source_label),
    ("self_check_runs", check_self_check_function),
]


def main():
    all_ok = True
    for name, func in CHECKS:
        ok, reason = func()
        if ok:
            print(f"[CHECK] PASS {name}")
        else:
            print(f"[CHECK] FAIL {name} - {reason}")
            all_ok = False
    sys.exit(0 if all_ok else 1)


if __name__ == "__main__":
    main()