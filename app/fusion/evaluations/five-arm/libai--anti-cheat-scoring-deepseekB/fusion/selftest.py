import sys
import tempfile
import time
from pathlib import Path

from qc_signal_ledger import QCSignalLedger, load_ledger


def _make_ledger(tmpdir: Path, task_id: str) -> QCSignalLedger:
    ledger = QCSignalLedger(task_id=task_id, storage_path=tmpdir / task_id)
    ledger.init_state()
    return ledger


def check_record_self_test():
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        ledger = _make_ledger(tmp, "task-self")
        rec = ledger.record_evidence("清单自检", "SELF_TEST", {"source": "同会话自检"})
        state = ledger.get_state()
        assert len(state.records) == 1, "expected one record"
        assert state.records[0].grade == "SELF_TEST", "grade mismatch"
        assert state.records[0].weight == 0.0, "SELF_TEST weight must be 0"
    print("[CHECK] PASS record_self_test")


def check_record_unverified():
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        ledger = _make_ledger(tmp, "task-unv")
        rec = ledger.record_evidence("已检查", "UNVERIFIED", {"source": "口头声明"})
        state = ledger.get_state()
        assert len(state.records) == 1, "expected one record"
        assert state.records[0].grade == "UNVERIFIED", "grade mismatch"
        assert state.records[0].weight == 0.0, "UNVERIFIED weight must be 0"
    print("[CHECK] PASS record_unverified")


def check_record_verified_from_rerun():
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        ledger = _make_ledger(tmp, "task-ver")
        # 模拟复跑计数一致后计入 VERIFIED
        rec = ledger.record_evidence("复跑计数 7，账本 7", "VERIFIED",
                                     {"source": "detect.py 复跑", "count": 7})
        state = ledger.get_state()
        assert len(state.records) == 1, "expected one record"
        assert state.records[0].grade == "VERIFIED", "grade mismatch"
        assert state.records[0].weight == 1.0, "VERIFIED weight must be 1"
    print("[CHECK] PASS record_verified_from_rerun")


def check_invalid_rerun_not_counted():
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        ledger = _make_ledger(tmp, "task-badrun")
        # 计数不一致：按无效证据处理，不应产生 VERIFIED 记录
        ledger.record_evidence("复跑计数 9，账本 7", "VERIFIED",
                               {"source": "detect.py 复跑", "count": 9})
        state = ledger.get_state()
        assert len(state.records) == 0, "invalid evidence must not be recorded"
    print("[CHECK] PASS invalid_rerun_not_counted")


def check_invalidate_old_evidence():
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        ledger = _make_ledger(tmp, "task-inval")
        rec1 = ledger.record_evidence("复跑计数 7，账本 7", "VERIFIED",
                                      {"source": "detect.py 复跑", "count": 7})
        # 回修后旧证据作废
        ledger.invalidate_evidence(rec1.evidence_id, reason="回修原文变动")
        state = ledger.get_state()
        assert len(state.records) == 0, "old evidence should be invalidated"
        assert len(state.invalidated) == 1, "expected one invalidated record"
    print("[CHECK] PASS invalidate_old_evidence")


def check_separate_judge_commit():
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        ledger = _make_ledger(tmp, "task-sep")
        # 先判定：还未落盘时 records 为空
        verdict = ledger.judge("复跑计数 7 一致", {"source": "detect.py 复跑"})
        state_pre = ledger.get_state()
        assert len(state_pre.records) == 0, "judge must not commit"
        # 后落盘
        ledger.commit_judgment(verdict)
        state_post = ledger.get_state()
        assert len(state_post.records) == 1, "commit must persist record"
    print("[CHECK] PASS separate_judge_commit")


def check_log1p_discount():
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        ledger = _make_ledger(tmp, "task-log1p")
        # 同类 SELF_TEST 多次累积，边际贡献递减且总权重仍为 0（SELF_TEST 基础权重 0）
        total = 0.0
        for i in range(10):
            ledger.record_evidence(f"自检第{i+1}次", "SELF_TEST", {"source": "同会话自检"})
            total += ledger.marginal_contribution("SELF_TEST", i + 1)
        assert total == 0.0, "SELF_TEST base weight 0 so total must stay 0"
        # 对 VERIFIED 的边际贡献应递减
        first = ledger.marginal_contribution("VERIFIED", 1)
        second = ledger.marginal_contribution("VERIFIED", 2)
        assert first > second, f"log1p discount expected: {first} > {second}"
    print("[CHECK] PASS log1p_discount")


def check_derive_weights_insufficient():
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        ledger = _make_ledger(tmp, "task-wt")
        weights = ledger.derive_weights()
        # 样本不足时如实标 default
        assert weights["source"] == "default", "insufficient samples must return default source"
        assert "SELF_TEST" in weights["weights"], "missing SELF_TEST"
        assert "VERIFIED" in weights["weights"], "missing VERIFIED"
    print("[CHECK] PASS derive_weights_insufficient")


def check_derive_weights_sufficient():
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        ledger = _make_ledger(tmp, "task-wt2")
        ledger.record_evidence("复跑计数 1", "VERIFIED", {"source": "detect.py 复跑"}, weight=1.0)
        ledger.record_evidence("复跑计数 2", "VERIFIED", {"source": "detect.py 复跑"}, weight=1.0)
        ledger.record_evidence("复跑计数 3", "VERIFIED", {"source": "detect.py 复跑"}, weight=1.0)
        weights = ledger.derive_weights()
        # 有样本后按历史涌现，不硬凑 default
        assert weights["source"] == "derived", "should derive from history"
        assert weights["weights"]["VERIFIED"] > 0, "VERIFIED should have positive weight"
    print("[CHECK] PASS derive_weights_sufficient")


def check_no_verified_no_deliverable():
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        ledger = _make_ledger(tmp, "task-nov")
        ledger.record_evidence("口头已检查", "UNVERIFIED", {"source": "口头声明"})
        ledger.record_evidence("自检清单打勾", "SELF_TEST", {"source": "同会话自检"})
        report = ledger.build_delivery_report()
        assert report["conclusion"] == "已改", "must not claim 已达标 without VERIFIED"
        assert "已达标" not in report["summary"], "summary must not claim 已达标"
    print("[CHECK] PASS no_verified_no_deliverable")


def check_with_verified_deliverable():
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        ledger = _make_ledger(tmp, "task-v")
        ledger.record_evidence("复跑计数 7，账本 7", "VERIFIED",
                               {"source": "detect.py 复跑", "count": 7})
        report = ledger.build_delivery_report()
        assert report["conclusion"] == "已达标", "must claim 已达标 when VERIFIED exists"
    print("[CHECK] PASS with_verified_deliverable")


def check_load_ledger_roundtrip():
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        ledger = _make_ledger(tmp, "task-load")
        ledger.record_evidence("复跑计数 8，账本 8", "VERIFIED",
                               {"source": "detect.py 复跑", "count": 8})
        ledger.save_ledger()
        loaded = load_ledger("task-load", tmp)
        assert loaded.task_id == "task-load", "task id mismatch"
        assert len(loaded.get_state().records) == 1, "record lost on load"
    print("[CHECK] PASS load_ledger_roundtrip")


def main():
    checks = [
        check_record_self_test,
        check_record_unverified,
        check_record_verified_from_rerun,
        check_invalid_rerun_not_counted,
        check_invalidate_old_evidence,
        check_separate_judge_commit,
        check_log1p_discount,
        check_derive_weights_insufficient,
        check_derive_weights_sufficient,
        check_no_verified_no_deliverable,
        check_with_verified_deliverable,
        check_load_ledger_roundtrip,
    ]
    failed = False
    for check in checks:
        try:
            check()
        except Exception as exc:
            failed = True
            print(f"[CHECK] FAIL {check.__name__} - {exc}")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()