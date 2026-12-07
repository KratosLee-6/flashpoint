from __future__ import annotations

import hashlib
import json
import math
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple


# ---------------------------------------------------------------------------
# Grade model
# ---------------------------------------------------------------------------

# Signal grades ordered from weakest to strongest.  Weaker forms may still
# contribute *some* signal, but never enough to produce a passing conclusion
# on their own.
GRADE_ORDER = [
    "UNVERIFIED",     # claim without any supporting evidence
    "SELF_TEST",      # self-reported check by the producing model
    "REPLAY",         # deterministic replay of the same execution
    "CROSS_CHECK",    # independent/model-different checking
    "EVIDENCE_RERUN", # numerical re-run with recorded values
]

# Grades required to reach a "passed" conclusion for a quality criterion.
PASS_GRADES = {"REPLAY", "CROSS_CHECK", "EVIDENCE_RERUN"}

# Per-grade base weight.  These are deliberately non-linear: marginal value
# of repeated self-tests is small.
GRADE_WEIGHT = {
    "UNVERIFIED": 0.0,
    "SELF_TEST": 0.05,
    "REPLAY": 0.25,
    "CROSS_CHECK": 0.55,
    "EVIDENCE_RERUN": 1.0,
}

# Decay exponent used for repeated evidence of the same grade.
# Repeated SELF_TEST entries converge to roughly half of one base weight.
DECAY_EXPONENT = 1.6


def _grade_index(grade: str) -> int:
    try:
        return GRADE_ORDER.index(grade)
    except ValueError as exc:
        raise ValueError(f"unknown grade: {grade!r}") from exc


# ---------------------------------------------------------------------------
# Evidence records
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Evidence:
    """One piece of evidence attached to a quality criterion.

    Parameters
    ----------
    grade:
        Signal grade.  ``SELF_TEST`` is allowed but heavily discounted.
    weight_source:
        One of ``derived`` (computed from evidence), ``default`` (fallback
        weight), or ``manual``.  The ledger records this verbatim so a later
        audit can tell whether a high score came from substantive evidence or
        from a default assumption.
    recorded_value:
        Optional numeric value produced by a re-run.  Supplying this turns an
        otherwise weak self-report into a stronger ``EVIDENCE_RERUN`` signal
        only when the evidence generator explicitly marks the grade.
    payload:
        Arbitrary JSON-serialisable detail (checklist item, command hash,
        output digest, etc.).
    timestamp:
        Unix time when the evidence was recorded.
    """

    grade: str
    weight_source: str = "default"
    recorded_value: Optional[float] = None
    payload: Dict[str, Any] = field(default_factory=dict)
    timestamp: float = field(default_factory=time.time)

    def __post_init__(self) -> None:
        if self.grade not in GRADE_ORDER:
            raise ValueError(f"unknown grade: {self.grade!r}")
        if self.weight_source not in {"derived", "default", "manual"}:
            raise ValueError(f"unknown weight_source: {self.weight_source!r}")
        if self.recorded_value is not None and not math.isfinite(self.recorded_value):
            raise ValueError("recorded_value must be finite")
        # Payloads must remain JSON-serialisable so the ledger can be audited.
        json.dumps(self.payload)


@dataclass
class CriterionState:
    """Accumulated signal for one quality criterion."""

    criterion: str
    evidence: List[Evidence] = field(default_factory=list)

    def score(self) -> float:
        """Return the discounted score for this criterion.

        Repeated evidence of the same grade is discounted with a convex
        decay.  In particular, repeatedly self-testing converges to a value
        strictly below a single ``EVIDENCE_RERUN`` entry.
        """

        total = 0.0
        counts: Dict[str, int] = {}
        for ev in self.evidence:
            counts[ev.grade] = counts.get(ev.grade, 0) + 1
            n = counts[ev.grade]
            base = GRADE_WEIGHT.get(ev.grade, 0.0)
            discount = 1.0 / (n ** DECAY_EXPONENT)
            total += base * discount
        return total

    def best_grade(self) -> str:
        """Return the strongest grade present, or ``UNVERIFIED`` if empty."""

        if not self.evidence:
            return "UNVERIFIED"
        return max(self.evidence, key=lambda ev: _grade_index(ev.grade)).grade

    def conclusion(self) -> str:
        """Return ``PASS``/``FAIL`` for this criterion.

        A criterion passes only when at least one piece of evidence has a
        grade in ``PASS_GRADES`` and the discounted score is non-trivial.
        Self-tests alone never satisfy this condition.
        """

        if not self.evidence:
            return "FAIL"
        if self.best_grade() not in PASS_GRADES:
            return "FAIL"
        if self.score() < GRADE_WEIGHT["REPLAY"]:
            return "FAIL"
        return "PASS"


# ---------------------------------------------------------------------------
# Ledger
# ---------------------------------------------------------------------------

class QCSignalLedger:
    """Append-only-ish quality signal ledger.

    The ledger deliberately separates *recording evidence* from *computing
    conclusions*.  Adding a checklist tick or a self-reported "checked" does
    not create a passing conclusion; it merely records a weak signal with a
    transparent ``weight_source``.

    Notes are written to an append-only JSONL file so an auditor can replay
    the exact history and verify that a high score was derived from concrete
    evidence rather than a default assumption.
    """

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._criteria: Dict[str, CriterionState] = {}
        self._load()

    # -- persistence -----------------------------------------------------

    def _load(self) -> None:
        if not self.path.exists():
            return
        for line in self.path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            rec = json.loads(line)
            self._apply_record(rec, persist=False)

    def _append(self, record: Dict[str, Any]) -> None:
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, sort_keys=True) + "\n")

    def _apply_record(self, record: Dict[str, Any], persist: bool = True) -> None:
        if persist:
            self._append(record)
        criterion = record["criterion"]
        state = self._criteria.setdefault(criterion, CriterionState(criterion))
        ev = Evidence(
            grade=record["grade"],
            weight_source=record.get("weight_source", "default"),
            recorded_value=record.get("recorded_value"),
            payload=record.get("payload", {}),
            timestamp=record.get("timestamp", time.time()),
        )
        state.evidence.append(ev)

    # -- public API ------------------------------------------------------

    def record(
        self,
        criterion: str,
        grade: str,
        weight_source: str = "default",
        recorded_value: Optional[float] = None,
        payload: Optional[Dict[str, Any]] = None,
    ) -> Evidence:
        """Record one evidence item.

        ``weight_source`` is stored unchanged.  It defaults to ``"default"``
        to make clear that no derived weight was supplied by the caller.
        """

        record = {
            "criterion": criterion,
            "grade": grade,
            "weight_source": weight_source,
            "recorded_value": recorded_value,
            "payload": payload or {},
            "timestamp": time.time(),
        }
        self._apply_record(record, persist=True)
        return self._criteria[criterion].evidence[-1]

    def record_self_test(
        self,
        criterion: str,
        payload: Optional[Dict[str, Any]] = None,
    ) -> Evidence:
        """Convenience method for a model self-reported check.

        The returned evidence is intentionally weak: its grade is
        ``SELF_TEST`` and its weight source is ``default`` unless the caller
        explicitly upgrades it later.
        """

        return self.record(
            criterion,
            grade="SELF_TEST",
            weight_source="default",
            payload=payload or {},
        )

    def record_rerun(
        self,
        criterion: str,
        recorded_value: float,
        payload: Optional[Dict[str, Any]] = None,
    ) -> Evidence:
        """Record a numerical re-run.

        The caller must provide a finite numeric value.  The ledger marks the
        weight source as ``derived`` because the score that will be computed
        from this entry is based on evidence rather than a default.
        """

        return self.record(
            criterion,
            grade="EVIDENCE_RERUN",
            weight_source="derived",
            recorded_value=recorded_value,
            payload=payload or {},
        )

    # -- queries ---------------------------------------------------------

    def criteria(self) -> List[str]:
        return sorted(self._criteria)

    def score(self, criterion: str) -> float:
        state = self._criteria.get(criterion)
        if state is None:
            return 0.0
        return state.score()

    def best_grade(self, criterion: str) -> str:
        state = self._criteria.get(criterion)
        if state is None:
            return "UNVERIFIED"
        return state.best_grade()

    def conclusion(self, criterion: str) -> str:
        state = self._criteria.get(criterion)
        if state is None:
            return "FAIL"
        return state.conclusion()

    def summary(self) -> Dict[str, Dict[str, Any]]:
        """Return a JSON-serialisable overview.

        The summary includes the raw score, best grade, conclusion, and the
        list of weight sources.  This makes it possible for an external
        auditor to see that a passing conclusion is backed by derived weight
        from evidence, not by a default self-report.
        """

        out: Dict[str, Dict[str, Any]] = {}
        for name in sorted(self._criteria):
            state = self._criteria[name]
            out[name] = {
                "score": state.score(),
                "best_grade": state.best_grade(),
                "conclusion": state.conclusion(),
                "evidence_count": len(state.evidence),
                "weight_sources": sorted({ev.weight_source for ev in state.evidence}),
            }
        return out

    def export_records(self) -> List[Dict[str, Any]]:
        """Export all raw records for auditability."""

        records = []
        if self.path.exists():
            for line in self.path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    records.append(json.loads(line))
        return records


# ---------------------------------------------------------------------------
# Optional small helper for CLI/audit use
# ---------------------------------------------------------------------------

def _demo() -> int:
    """Tiny demo used only for human inspection; not imported elsewhere."""

    import tempfile

    tmp = Path(tempfile.mkdtemp()) / "ledger.jsonl"
    ledger = QCSignalLedger(tmp)

    # Self-check claim: does not pass.
    ledger.record_self_test("data_quality", {"checklist": ["schema_ok"]})
    assert ledger.conclusion("data_quality") == "FAIL"
    assert ledger.best_grade("data_quality") == "SELF_TEST"

    # A second self-test adds only a heavily discounted score.
    ledger.record_self_test("data_quality", {"checklist": ["no_nulls"]})
    s1 = ledger.score("data_quality")
    assert s1 < GRADE_WEIGHT["REPLAY"]

    # A proper evidence rerun passes and outranks accumulated self-tests.
    ledger.record_rerun("data_quality", recorded_value=0.983)
    assert ledger.conclusion("data_quality") == "PASS"
    assert ledger.best_grade("data_quality") == "EVIDENCE_RERUN"
    assert ledger.score("data_quality") > s1

    summary = ledger.summary()["data_quality"]
    assert summary["weight_sources"] == ["default", "derived"]
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(_demo())