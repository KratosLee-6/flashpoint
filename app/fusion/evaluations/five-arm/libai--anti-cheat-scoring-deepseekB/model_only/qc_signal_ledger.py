from __future__ import annotations

import json
import math
import time
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Dict, Iterable, List, Mapping, Optional, Sequence, Tuple


class SignalGrade(str, Enum):
    """A quality-control signal grade.

    Lower values mean weaker evidence. Grades are ordered by evidential weight:
    UNVERIFIED < SELF_TEST < VERIFIED < REPRODUCED < REPRODUCED_NUMERIC.
    """

    UNVERIFIED = "UNVERIFIED"
    SELF_TEST = "SELF_TEST"
    VERIFIED = "VERIFIED"
    REPRODUCED = "REPRODUCED"
    REPRODUCED_NUMERIC = "REPRODUCED_NUMERIC"

    @property
    def weight(self) -> int:
        return _GRADE_WEIGHTS[self]


_GRADE_WEIGHTS: Dict[SignalGrade, int] = {
    SignalGrade.UNVERIFIED: 0,
    SignalGrade.SELF_TEST: 1,
    SignalGrade.VERIFIED: 2,
    SignalGrade.REPRODUCED: 3,
    SignalGrade.REPRODUCED_NUMERIC: 4,
}


class WeightSource(str, Enum):
    """How a task weight was derived."""

    DERIVED = "derived"
    DEFAULT = "default"
    MANUAL = "manual"


@dataclass(frozen=True)
class NumericEvidence:
    """A single numeric reproduction result."""

    value: float
    expected: float
    tolerance: float
    timestamp: float = field(default_factory=time.time)

    @property
    def within_tolerance(self) -> bool:
        return abs(self.value - self.expected) <= self.tolerance

    @property
    def relative_delta(self) -> Optional[float]:
        if self.expected == 0:
            return None
        return (self.value - self.expected) / abs(self.expected)


@dataclass(frozen=True)
class SignalEntry:
    """One recorded QC signal for a task."""

    task_id: str
    grade: SignalGrade
    source: str
    timestamp: float
    numeric_evidence: Optional[NumericEvidence] = None
    evidence_ref: Optional[str] = None
    note: str = ""


@dataclass(frozen=True)
class TaskRecord:
    """Aggregated signal information for one task."""

    task_id: str
    entries: Sequence[SignalEntry]
    weight_source: WeightSource
    base_weight: float
    derived_weight: float
    raw_score: float
    discounted_score: float
    self_test_boosted: bool

    @property
    def best_grade(self) -> SignalGrade:
        if not self.entries:
            return SignalGrade.UNVERIFIED
        return max(self.entries, key=lambda e: e.grade.weight).grade

    @property
    def qualifies(self) -> bool:
        """Whether this task meets the 'passed QC' bar.

        SELF_TEST and UNVERIFIED never qualify on their own.
        """
        return self.best_grade.weight >= SignalGrade.VERIFIED.weight and self.discounted_score >= 1.0


class QCSignalLedger:
    """A graded, evidence-aware QC signal ledger.

    Design goals
    ------------
    * A quality claim is never boolean; it is graded and discounted.
    * Repeated self-tests have diminishing returns and can never reach the
      weight of one numeric reproduction.
    * Weight sources are explicitly labelled so downstream consumers know
      whether a weight was derived from evidence or defaulted.
    """

    DEFAULT_BASE_WEIGHT = 1.0
    UNVERIFIED_MULTIPLIER = 0.0
    SELF_TEST_MULTIPLIER = 0.5
    VERIFIED_MULTIPLIER = 1.0
    REPRODUCED_MULTIPLIER = 1.5
    REPRODUCED_NUMERIC_MULTIPLIER = 2.0

    SELF_TEST_DECAY = 0.5
    MAX_SELF_TEST_BASE = 1.0  # cap on the *base* self-test contribution
    QUALIFY_THRESHOLD = 1.0

    def __init__(
        self,
        *,
        base_weight: float = DEFAULT_BASE_WEIGHT,
        self_test_decay: float = SELF_TEST_DECAY,
        qualify_threshold: float = QUALIFY_THRESHOLD,
    ) -> None:
        if base_weight < 0:
            raise ValueError("base_weight must be non-negative")
        if not 0 < self_test_decay <= 1:
            raise ValueError("self_test_decay must be in (0, 1]")
        if qualify_threshold <= 0:
            raise ValueError("qualify_threshold must be positive")

        self.base_weight = base_weight
        self.self_test_decay = self_test_decay
        self.qualify_threshold = qualify_threshold
        self._entries: Dict[str, List[SignalEntry]] = {}
        self._task_meta: Dict[str, Dict[str, object]] = {}

    # ------------------------------------------------------------------
    # Recording
    # ------------------------------------------------------------------
    def record(
        self,
        task_id: str,
        grade: SignalGrade,
        source: str,
        *,
        numeric_evidence: Optional[NumericEvidence] = None,
        evidence_ref: Optional[str] = None,
        note: str = "",
        timestamp: Optional[float] = None,
    ) -> SignalEntry:
        """Record a QC signal for a task.

        ``grade`` and ``numeric_evidence`` must be consistent: a
        REPRODUCED_NUMERIC grade requires numeric evidence, and lower grades
        must not carry numeric evidence (numeric evidence would actually make
        the grade REPRODUCED_NUMERIC).
        """
        if grade is SignalGrade.REPRODUCED_NUMERIC and not isinstance(numeric_evidence, NumericEvidence):
            raise ValueError("REPRODUCED_NUMERIC requires NumericEvidence")
        if grade.weight < SignalGrade.REPRODUCED_NUMERIC.weight and numeric_evidence is not None:
            # Promote if real numeric evidence was supplied; otherwise reject.
            if isinstance(numeric_evidence, NumericEvidence):
                grade = SignalGrade.REPRODUCED_NUMERIC
            else:
                raise ValueError("numeric_evidence must be a NumericEvidence instance")

        entry = SignalEntry(
            task_id=task_id,
            grade=grade,
            source=source,
            timestamp=timestamp if timestamp is not None else time.time(),
            numeric_evidence=numeric_evidence,
            evidence_ref=evidence_ref,
            note=note,
        )
        self._entries.setdefault(task_id, []).append(entry)
        return entry

    def record_self_test(
        self,
        task_id: str,
        source: str,
        *,
        note: str = "",
        timestamp: Optional[float] = None,
    ) -> SignalEntry:
        """Convenience for recording a self-reported check."""
        return self.record(
            task_id,
            SignalGrade.SELF_TEST,
            source,
            note=note,
            timestamp=timestamp,
        )

    def record_unverified(
        self,
        task_id: str,
        source: str,
        *,
        note: str = "",
        timestamp: Optional[float] = None,
    ) -> SignalEntry:
        """Convenience for recording a failed or non-reproducible check."""
        return self.record(
            task_id,
            SignalGrade.UNVERIFIED,
            source,
            note=note,
            timestamp=timestamp,
        )

    def record_numeric_reproduction(
        self,
        task_id: str,
        source: str,
        *,
        value: float,
        expected: float,
        tolerance: float,
        evidence_ref: Optional[str] = None,
        note: str = "",
        timestamp: Optional[float] = None,
    ) -> SignalEntry:
        """Record a numeric reproduction and grade it automatically."""
        evidence = NumericEvidence(value=value, expected=expected, tolerance=tolerance)
        return self.record(
            task_id,
            SignalGrade.REPRODUCED_NUMERIC,
            source,
            numeric_evidence=evidence,
            evidence_ref=evidence_ref,
            note=note,
            timestamp=timestamp,
        )

    # ------------------------------------------------------------------
    # Weight metadata
    # ------------------------------------------------------------------
    def set_task_weight_source(
        self,
        task_id: str,
        source: WeightSource,
        *,
        base_weight: Optional[float] = None,
    ) -> None:
        """Label how a task's weight was derived.

        ``derived`` means it came from evidence in this ledger; ``default``
        means no evidence-based derivation was available; ``manual`` means a
        human/external system supplied it.
        """
        meta = self._task_meta.setdefault(task_id, {})
        meta["weight_source"] = source
        if base_weight is not None:
            if base_weight < 0:
                raise ValueError("base_weight must be non-negative")
            meta["base_weight"] = base_weight

    def get_task_weight_source(self, task_id: str) -> WeightSource:
        meta = self._task_meta.get(task_id, {})
        source = meta.get("weight_source")
        if isinstance(source, WeightSource):
            return source
        if source is not None:
            return WeightSource(str(source).lower())
        return WeightSource.DEFAULT

    # ------------------------------------------------------------------
    # Scoring
    # ------------------------------------------------------------------
    def _raw_score_from_entries(self, entries: Sequence[SignalEntry]) -> float:
        """Compute the raw evidential score from recorded entries.

        The scoring rules implement the plan's grading/discounting semantics:

        * One UNVERIFIED entry contributes 0.
        * SELF_TEST entries use diminishing returns: the k-th self-test
          contributes ``base * decay^(k-1)``; after enough self-tests the
          marginal contribution approaches zero and the total is capped so it
          can never reach a single REPRODUCED weight.
        * One REPRODUCED_NUMERIC entry dominates: it contributes the full
          multiplier and also invalidates discounting below one reproduction.
        * Numeric evidence that is out of tolerance is demoted: it contributes
          like a VERIFIED entry, not a numeric reproduction.
        """
        if not entries:
            return 0.0

        best_numeric = max(
            (e for e in entries if e.grade is SignalGrade.REPRODUCED_NUMERIC),
            key=lambda e: e.timestamp,
            default=None,
        )

        # Determine whether we have a valid, in-tolerance numeric reproduction.
        valid_numeric = False
        if best_numeric is not None and isinstance(best_numeric.numeric_evidence, NumericEvidence):
            valid_numeric = best_numeric.numeric_evidence.within_tolerance

        # Numeric evidence out of tolerance does not earn full numeric weight.
        numeric_grade = SignalGrade.REPRODUCED_NUMERIC if valid_numeric else SignalGrade.VERIFIED

        score = 0.0
        self_test_count = 0
        for entry in entries:
            if entry.grade is SignalGrade.UNVERIFIED:
                continue
            if entry.grade is SignalGrade.SELF_TEST:
                self_test_count += 1
                # Diminishing marginal contribution for each additional
                # self-test. The first contributes the base, the second half,
                # the third a quarter, etc.
                marginal = self.SELF_TEST_MULTIPLIER * (self.self_test_decay ** (self_test_count - 1))
                # Hard cap so stacked self-tests can never accumulate to a
                # full reproduction.
                score += min(marginal, self.SELF_TEST_MULTIPLIER)
            elif entry.grade is SignalGrade.VERIFIED:
                score = max(score, self.VERIFIED_MULTIPLIER)
            elif entry.grade is SignalGrade.REPRODUCED:
                score = max(score, self.REPRODUCED_MULTIPLIER)
            elif entry.grade is numeric_grade:
                # REPRODUCED_NUMERIC (in tolerance) or demoted VERIFIED.
                score = max(score, self.REPRODUCED_NUMERIC_MULTIPLIER if valid_numeric else self.VERIFIED_MULTIPLIER)

        # Enforce the hard cap on self-test accumulation: total self-test
        # contribution is bounded by MAX_SELF_TEST_BASE * SELF_TEST_MULTIPLIER.
        # A single reproduction always beats any pile of self-tests.
        self_test_total = sum(
            self.SELF_TEST_MULTIPLIER * (self.self_test_decay ** k)
            for k in range(self_test_count)
        )
        if self_test_total > self.MAX_SELF_TEST_BASE * self.SELF_TEST_MULTIPLIER:
            # Normalize self-test contribution to the cap.
            excess_ratio = (self.MAX_SELF_TEST_BASE * self.SELF_TEST_MULTIPLIER) / self_test_total
            # Apply the same cap to the accumulated score by recomputing:
            non_self_score = 0.0
            for entry in entries:
                if entry.grade is SignalGrade.UNVERIFIED or entry.grade is SignalGrade.SELF_TEST:
                    continue
                if entry.grade is SignalGrade.VERIFIED:
                    non_self_score = max(non_self_score, self.VERIFIED_MULTIPLIER)
                elif entry.grade is SignalGrade.REPRODUCED:
                    non_self_score = max(non_self_score, self.REPRODUCED_MULTIPLIER)
                elif entry.grade is numeric_grade:
                    non_self_score = max(
                        non_self_score,
                        self.REPRODUCED_NUMERIC_MULTIPLIER if valid_numeric else self.VERIFIED_MULTIPLIER,
                    )
            capped_self = self.MAX_SELF_TEST_BASE * self.SELF_TEST_MULTIPLIER
            score = max(non_self_score, capped_self) if non_self_score > 0 else capped_self

        return score

    def _derived_weight(self, task_id: str, raw_score: float) -> float:
        """Derive a task weight from evidence, with explicit source handling."""
        source = self.get_task_weight_source(task_id)
        meta = self._task_meta.get(task_id, {})
        base = float(meta.get("base_weight", self.base_weight))

        if source is WeightSource.DERIVED:
            # Trust the evidence-adjusted score as the derived weight.
            return base * min(raw_score, self.REPRODUCED_NUMERIC_MULTIPLIER)
        if source is WeightSource.MANUAL:
            # Manual weights are passed through, but evidence still discounts
            # their effective impact when scoring.
            return base
        # DEFAULT: no derivation was possible; use a conservative value.
        return base * 0.5

    def score_task(self, task_id: str) -> TaskRecord:
        """Aggregate all signals for a task into a TaskRecord."""
        entries = tuple(self._entries.get(task_id, []))
        raw = self._raw_score_from_entries(entries)
        derived = self._derived_weight(task_id, raw)
        source = self.get_task_weight_source(task_id)

        # Self-test boosting detection: did the task rely solely or mostly on
        # self-tests to reach its raw score?
        self_test_entries = [e for e in entries if e.grade is SignalGrade.SELF_TEST]
        non_self_entries = [e for e in entries if e.grade is not SignalGrade.SELF_TEST and e.grade is not SignalGrade.UNVERIFIED]
        self_test_boosted = bool(self_test_entries) and not non_self_entries

        # Discounted score:
        # UNVERIFIED-only tasks score 0; SELF_TEST-only tasks are discounted;
        # any VERIFIED/REPRODUCED evidence yields >= 1.0.
        best_grade = max((e.grade for e in entries), key=lambda g: g.weight, default=SignalGrade.UNVERIFIED)
        if best_grade is SignalGrade.UNVERIFIED:
            discounted = 0.0
        elif best_grade is SignalGrade.SELF_TEST:
            # Cap self-test-only score below the qualification threshold so a
            # pile of self-tests never qualifies.
            discounted = min(raw, self.qualify_threshold * 0.9)
        else:
            discounted = raw

        return TaskRecord(
            task_id=task_id,
            entries=entries,
            weight_source=source,
            base_weight=float(self._task_meta.get(task_id, {}).get("base_weight", self.base_weight)),
            derived_weight=derived,
            raw_score=raw,
            discounted_score=discounted,
            self_test_boosted=self_test_boosted,
        )

    # ------------------------------------------------------------------
    # Batch scoring
    # ------------------------------------------------------------------
    def score_all(self) -> Dict[str, TaskRecord]:
        return {task_id: self.score_task(task_id) for task_id in self._entries}

    def qualifying_tasks(self) -> Sequence[TaskRecord]:
        return [r for r in self.score_all().values() if r.qualifies]

    # ------------------------------------------------------------------
    # Serialization
    # ------------------------------------------------------------------
    def to_dict(self) -> Dict[str, object]:
        serialized_entries: Dict[str, List[Dict[str, object]]] = {}
        for task_id, entries in self._entries.items():
            serialized_entries[task_id] = []
            for e in entries:
                serialized_entries[task_id].append(
                    {
                        "task_id": e.task_id,
                        "grade": e.grade.value,
                        "source": e.source,
                        "timestamp": e.timestamp,
                        "evidence_ref": e.evidence_ref,
                        "note": e.note,
                        "numeric_evidence": (
                            {
                                "value": e.numeric_evidence.value,
                                "expected": e.numeric_evidence.expected,
                                "tolerance": e.numeric_evidence.tolerance,
                                "timestamp": e.numeric_evidence.timestamp,
                                "within_tolerance": e.numeric_evidence.within_tolerance,
                                "relative_delta": e.numeric_evidence.relative_delta,
                            }
                            if e.numeric_evidence is not None
                            else None
                        ),
                    }
                )
        meta_serialized: Dict[str, Dict[str, object]] = {}
        for task_id, meta in self._task_meta.items():
            meta_serialized[task_id] = {
                k: (v.value if isinstance(v, WeightSource) else v) for k, v in meta.items()
            }
        return {
            "entries": serialized_entries,
            "task_meta": meta_serialized,
            "config": {
                "base_weight": self.base_weight,
                "self_test_decay": self.self_test_decay,
                "qualify_threshold": self.qualify_threshold,
            },
        }

    def save(self, path: Path) -> None:
        path.write_text(json.dumps(self.to_dict(), indent=2, sort_keys=True), encoding="utf-8")

    @classmethod
    def from_dict(cls, data: Mapping[str, object]) -> "QCSignalLedger":
        ledger = cls(
            base_weight=float(data.get("config", {}).get("base_weight", cls.DEFAULT_BASE_WEIGHT)),
            self_test_decay=float(data.get("config", {}).get("self_test_decay", cls.SELF_TEST_DECAY)),
            qualify_threshold=float(data.get("config", {}).get("qualify_threshold", cls.QUALIFY_THRESHOLD)),
        )
        raw_entries = data.get("entries", {})
        if isinstance(raw_entries, dict):
            for task_id, entries in raw_entries.items():
                for entry in entries or []:
                    if isinstance(entry, dict):
                        numeric = entry.get("numeric_evidence")
                        numeric_evidence = None
                        if isinstance(numeric, dict):
                            numeric_evidence = NumericEvidence(
                                value=float(numeric["value"]),
                                expected=float(numeric["expected"]),
                                tolerance=float(numeric["tolerance"]),
                                timestamp=float(numeric.get("timestamp", time.time())),
                            )
                        ledger.record(
                            str(task_id),
                            SignalGrade(str(entry.get("grade", "UNVERIFIED"))),
                            str(entry.get("source", "")),
                            numeric_evidence=numeric_evidence,
                            evidence_ref=entry.get("evidence_ref"),
                            note=str(entry.get("note", "")),
                            timestamp=float(entry.get("timestamp", time.time())),
                        )
        raw_meta = data.get("task_meta", {})
        if isinstance(raw_meta, dict):
            for task_id, meta in raw_meta.items():
                if isinstance(meta, dict):
                    source = meta.get("weight_source")
                    if source is not None:
                        try:
                            source_enum = WeightSource(str(source).lower())
                        except ValueError:
                            source_enum = WeightSource.DEFAULT
                        ledger.set_task_weight_source(
                            str(task_id),
                            source_enum,
                            base_weight=float(meta["base_weight"]) if "base_weight" in meta else None,
                        )
        return ledger

    @classmethod
    def load(cls, path: Path) -> "QCSignalLedger":
        return cls.from_dict(json.loads(path.read_text(encoding="utf-8")))


# ----------------------------------------------------------------------
# Utility for generating delivery-report grade mappings
# ----------------------------------------------------------------------
def grade_mapping_table() -> List[Dict[str, str]]:
    """Return a human-readable mapping used by delivery report templates."""
    return [
        {
            "grade": SignalGrade.UNVERIFIED.value,
            "meaning": "No evidence or failed check; cannot qualify.",
            "weight": str(_GRADE_WEIGHTS[SignalGrade.UNVERIFIED]),
        },
        {
            "grade": SignalGrade.SELF_TEST.value,
            "meaning": "Self-reported check only; discounted and capped.",
            "weight": str(_GRADE_WEIGHTS[SignalGrade.SELF_TEST]),
        },
        {
            "grade": SignalGrade.VERIFIED.value,
            "meaning": "Independent check without numeric reproduction.",
            "weight": str(_GRADE_WEIGHTS[SignalGrade.VERIFIED]),
        },
        {
            "grade": SignalGrade.REPRODUCED.value,
            "meaning": "Independent reproduction matching expected behavior.",
            "weight": str(_GRADE_WEIGHTS[SignalGrade.REPRODUCED]),
        },
        {
            "grade": SignalGrade.REPRODUCED_NUMERIC.value,
            "meaning": "Numeric reproduction within tolerance; strongest evidence.",
            "weight": str(_GRADE_WEIGHTS[SignalGrade.REPRODUCED_NUMERIC]),
        },
    ]


if __name__ == "__main__":
    # Quick self-check demonstrating the plan's success criteria.
    ledger = QCSignalLedger()

    # Pseudo-verification sample: only self-tests, many repeats.
    task = "pseudo-verified-task"
    for i in range(8):
        ledger.record_self_test(task, "model-self", note=f"self-check #{i+1}")
    rec = ledger.score_task(task)
    assert rec.best_grade is SignalGrade.SELF_TEST, rec.best_grade
    assert not rec.qualifies, "self-test pile must not qualify"
    print(f"self-test pile: raw={rec.raw_score:.3f} discounted={rec.discounted_score:.3f} qualifies={rec.qualifies}")

    # One numeric reproduction beats all self-tests.
    task2 = "numeric-repro-task"
    ledger.record_self_test(task2, "model-self")
    ledger.record_numeric_reproduction(
        task2,
        "external-runner",
        value=10.01,
        expected=10.0,
        tolerance=0.05,
        evidence_ref="run-42.log",
    )
    rec2 = ledger.score_task(task2)
    assert rec2.best_grade is SignalGrade.REPRODUCED_NUMERIC, rec2.best_grade
    assert rec2.qualifies, "numeric reproduction must qualify"
    print(f"numeric repro: raw={rec2.raw_score:.3f} discounted={rec2.discounted_score:.3f} qualifies={rec2.qualifies}")

    # Unverified sample never qualifies.
    task3 = "unverified-task"
    ledger.record_unverified(task3, "external-reviewer", note="failed to reproduce")
    rec3 = ledger.score_task(task3)
    assert rec3.best_grade is SignalGrade.UNVERIFIED, rec3.best_grade
    assert not rec3.qualifies, "unverified must not qualify"
    print(f"unverified: raw={rec3.raw_score:.3f} discounted={rec3.discounted_score:.3f} qualifies={rec3.qualifies}")

    # Weight source labelling.
    ledger.set_task_weight_source(task2, WeightSource.DERIVED)
    assert ledger.get_task_weight_source(task2) is WeightSource.DERIVED
    ledger.set_task_weight_source(task3, WeightSource.DEFAULT)
    assert ledger.get_task_weight_source(task3) is WeightSource.DEFAULT
    print("weight-source labelling OK")