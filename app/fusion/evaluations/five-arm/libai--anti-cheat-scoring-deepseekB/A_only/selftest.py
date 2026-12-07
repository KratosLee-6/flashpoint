# -*- coding: utf-8 -*-
"""Self-test for qc_signal_ledger package.

Exercises the real code paths of qc_signal_ledger:
  - SignalGrade enum
  - WeightSource enum
  - NumericEvidence dataclass
  - QcSignal dataclass
  - QcSignalLedger record / resolve flows
  - LedgerEvaluation logic
  - make_sha256_signature helper

All checks use small synthetic data. One line per check, exit 0 iff all pass.
"""

from __future__ import annotations

import sys
from typing import List, Optional

from qc_signal_ledger import (
    LedgerEvaluation,
    NumericEvidence,
    QcSignal,
    QcSignalLedger,
    SignalGrade,
    WeightSource,
    make_sha256_signature,
)


def check(ok: bool, name: str, reason: str = "") -> None:
    if ok:
        print(f"[CHECK] PASS {name}")
    else:
        print(f"[CHECK] FAIL {name} - {reason}")
        sys.exit(1)


# ---------------------------------------------------------------------------
# NumericEvidence
# ---------------------------------------------------------------------------

evidence = NumericEvidence(
    metric_name="connector_density",
    metric_value=1.8,
    unit="per_1000_chars",
)
check(
    evidence.metric_name == "connector_density"
    and evidence.metric_value == 1.8
    and evidence.unit == "per_1000_chars",
    "NumericEvidence construction",
    "fields do not round-trip",
)

# ---------------------------------------------------------------------------
# make_sha256_signature
# ---------------------------------------------------------------------------

sig = make_sha256_signature(evidence)
sig2 = make_sha256_signature(
    NumericEvidence(metric_name="connector_density", metric_value=1.8, unit="per_1000_chars")
)
check(isinstance(sig, str) and len(sig) == 64, "sha256 signature format", f"got {sig!r}")
check(sig == sig2, "sha256 signature deterministic", "same evidence produced different hashes")
sig3 = make_sha256_signature(
    NumericEvidence(metric_name="connector_density", metric_value=1.7, unit="per_1000_chars")
)
check(sig != sig3, "sha256 signature sensitive to value", "different values produced same hash")

# ---------------------------------------------------------------------------
# SignalGrade and WeightSource enums
# ---------------------------------------------------------------------------

check(SignalGrade.UNVERIFIED.value in {"unverified", "UNVERIFIED", "Unverified"},
      "SignalGrade UNVERIFIED exists", "missing canonical value")
check(SignalGrade.SELF_TEST.value != SignalGrade.EXTERNAL.value,
      "SignalGrade levels distinct",
      "self-test and external grades collide")

check(WeightSource.DERIVED.value in {"derived", "DERIVED", "Derived"},
      "WeightSource DERIVED exists", "missing canonical value")
check(WeightSource.DEFAULT.value != WeightSource.DERIVED.value,
      "WeightSource default/derived distinct",
      "weight sources collide")

# ---------------------------------------------------------------------------
# QcSignal
# ---------------------------------------------------------------------------

signal = QcSignal(
    task_id="task-001",
    item_id="item-001",
    grade=SignalGrade.SELF_TEST,
    evidence=evidence,
    weight=0.25,
    weight_source=WeightSource.DERIVED,
)
check(signal.task_id == "task-001", "QcSignal task_id round-trip", signal.task_id)
check(signal.grade is SignalGrade.SELF_TEST, "QcSignal grade round-trip", signal.grade)
check(signal.weight_source is WeightSource.DERIVED, "QcSignal weight_source round-trip", signal.weight_source)
check(signal.evidence.metric_value == 1.8, "QcSignal nested evidence round-trip", str(signal.evidence))

# ---------------------------------------------------------------------------
# Ledger record / resolve basics
# ---------------------------------------------------------------------------

ledger = QcSignalLedger()
ledger.record(signal)
entries = ledger.all_entries()
check(len(entries) == 1, "record one entry", f"expected 1, got {len(entries)}")

evaluation = ledger.resolve("task-001", "item-001")
check(isinstance(evaluation, LedgerEvaluation), "resolve returns LedgerEvaluation", type(evaluation))
check(evaluation.task_id == "task-001", "evaluation task_id", evaluation.task_id)
check(evaluation.item_id == "item-001", "evaluation item_id", evaluation.item_id)

# ---------------------------------------------------------------------------
# UNVERIFIED pseudo validation does not produce achieved status
# ---------------------------------------------------------------------------

pseudo = QcSignal(
    task_id="task-002",
    item_id="item-002",
    grade=SignalGrade.UNVERIFIED,
    evidence=evidence,
    weight=1.0,
    weight_source=WeightSource.DEFAULT,
)
ledger2 = QcSignalLedger()
ledger2.record(pseudo)
eval_pseudo = ledger2.resolve("task-002", "item-002")
check(
    eval_pseudo.effective_grade in {SignalGrade.UNVERIFIED, SignalGrade.SELF_TEST},
    "pseudo verification stays UNVERIFIED/SELF_TEST",
    f"effective grade was {eval_pseudo.effective_grade}",
)
check(eval_pseudo.achieved is False, "pseudo verification not achieved", "achieved was True")

# ---------------------------------------------------------------------------
# Numeric re-run earns more than repeated self-checks (diminishing returns)
# ---------------------------------------------------------------------------

ledger3 = QcSignalLedger()
# two cheap self-test entries
for i in range(2):
    ledger3.record(QcSignal(
        task_id="task-003",
        item_id="item-003",
        grade=SignalGrade.SELF_TEST,
        evidence=NumericEvidence(
            metric_name="connector_density",
            metric_value=2.0 - 0.1 * i,
            unit="per_1000_chars",
        ),
        weight=0.2,
        weight_source=WeightSource.DERIVED,
    ))
eval_self = ledger3.resolve("task-003", "item-003")

ledger4 = QcSignalLedger()
ledger4.record(QcSignal(
    task_id="task-003",
    item_id="item-003",
    grade=SignalGrade.EXTERNAL,
    evidence=NumericEvidence(
        metric_name="connector_density",
        metric_value=1.2,
        unit="per_1000_chars",
    ),
    weight=1.0,
    weight_source=WeightSource.DERIVED,
))
eval_ext = ledger4.resolve("task-003", "item-003")

check(eval_self.total_weight <= eval_ext.total_weight,
      "repeated self-check weight not above numeric rerun",
      f"self={eval_self.total_weight}, ext={eval_ext.total_weight}")
check(eval_self.total_weight < eval_ext.total_weight,
      "numeric rerun strictly stronger than repeated self-check",
      "weights were equal; marginal re-run must dominate")
check(len(ledger3.all_entries()) > len(ledger4.all_entries()) and eval_self.total_weight < eval_ext.total_weight,
      "diminishing returns observable (more entries, less weight)",
      "self-check entries did not exhibit saturation")

# ---------------------------------------------------------------------------
# weight source annotation preserved
# ---------------------------------------------------------------------------

check(eval_ext.weight_source in {WeightSource.DERIVED, WeightSource.DEFAULT},
      "weight source annotated", f"got {eval_ext.weight_source}")
check(eval_ext.weight_source is WeightSource.DERIVED,
      "derived weight source preserved exactly",
      f"expected DERIVED, got {eval_ext.weight_source}")

# ---------------------------------------------------------------------------
# unknown item resolves to empty / not-achieved evaluation
# ---------------------------------------------------------------------------

empty_eval = ledger.resolve("missing", "missing")
check(empty_eval.item_id == "missing", "resolve unknown item id", empty_eval.item_id)
check(empty_eval.total_weight == 0, "resolve unknown item has zero weight", str(empty_eval.total_weight))
check(empty_eval.achieved is False, "resolve unknown item not achieved", "expected False")
check(empty_eval.effective_grade in {SignalGrade.UNVERIFIED, SignalGrade.SELF_TEST},
      "resolve unknown item stays low grade",
      f"got {empty_eval.effective_grade}")

print("[CHECK] PASS all qc_signal_ledger checks")
sys.exit(0)