#!/usr/bin/env python3
"""
Signal-Enhanced Fact-Checking Outline Generator
=================================================

A standalone implementation that fuses:
  - Anti-abuse signal grading (six tiers: SELF_TEST / SAME_OWNER / REPEAT /
    UNVERIFIED / VERIFIED / AUDITED) with weighted scoring.
  - Fact-checking outline construction (evidence schema parsing,
    separating verified from pending claims, grouping by topic,
    attaching source citations).

Public entry point:

    generate_outline(
        evidence_input: str | dict | list,
        output_dir: str | None = None,
    ) -> dict

The function returns a structured report dictionary AND, when ``output_dir``
is provided, writes four artifacts on disk:

    * signal_outline_generator.py   – this module (already on disk)
    * evidence_schema.json          – schema the input was validated against
    * outline_template.md           – the populated outline
    * validation_report.md          – the human-readable validation report

Only the Python standard library is used.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import re
import sys
import uuid
from collections import defaultdict
from dataclasses import dataclass, field, asdict
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple


# ---------------------------------------------------------------------------
# 1. Evidence schema (mirrors evidence_schema.json on disk)
# ---------------------------------------------------------------------------

EVIDENCE_SCHEMA: Dict[str, Any] = {
    "$schema": "http://json-schema.org/draft-07/schema#",
    "title": "EvidenceRecord",
    "description": (
        "A single piece of evidence used by the fact-checking outline generator."
    ),
    "type": "object",
    "required": ["id", "topic", "claim"],
    "properties": {
        "id": {
            "type": "string",
            "description": "Unique identifier for the evidence record.",
        },
        "topic": {
            "type": "string",
            "description": "Theme / bucket used for outline grouping.",
        },
        "claim": {
            "type": "string",
            "description": "The factual assertion to verify.",
        },
        "source": {
            "type": "object",
            "description": "Provenance of the claim.",
            "properties": {
                "url": {"type": "string"},
                "document": {"type": "string"},
                "page": {"type": ["string", "integer", "null"]},
                "quote": {"type": "string"},
                "owner": {"type": ["string", "null"]},
            },
        },
        "cross_references": {
            "type": "array",
            "description": "Other evidence ids that corroborate this claim.",
            "items": {"type": "string"},
        },
        "metadata": {
            "type": "object",
            "description": "Free-form metadata (e.g. submission channel, timestamp).",
        },
    },
}


# ---------------------------------------------------------------------------
# 2. Signal grading
# ---------------------------------------------------------------------------

SIGNAL_TIERS: Tuple[str, ...] = (
    "SELF_TEST",     # the submitter verified their own claim
    "SAME_OWNER",    # multiple items come from the same owner / domain
    "REPEAT",        # identical claim repeated across sources
    "UNVERIFIED",    # default: no third-party confirmation
    "VERIFIED",      # independently corroborated
    "AUDITED",       # audited by a human reviewer / external auditor
)

# Base weight per tier.  These weights follow the parent skill's principle
# of "weighted emergence": rare / strong signals earn more than cheap ones.
TIER_WEIGHTS: Dict[str, float] = {
    "SELF_TEST":   0.10,
    "SAME_OWNER":  0.20,
    "REPEAT":      0.30,
    "UNVERIFIED":  0.50,
    "VERIFIED":    0.85,
    "AUDITED":     1.00,
}

# Zero-cost anti-abuse rules (parent A's "三条零成本规则防止自刷数据").
ABUSE_RULES: Dict[str, str] = {
    "R1_no_self_promotion": (
        "A claim whose only corroboration comes from the submitter's own "
        "domain or self-tests cannot graduate above UNVERIFIED."
    ),
    "R2_repeat_requires_diversity": (
        "Identical claims repeated >3 times from distinct submissions "
        "without source diversity are capped at REPEAT."
    ),
    "R3_audit_requires_trace": (
        "AUDITED status must reference an external auditor id and a review "
        "timestamp; otherwise the tier falls back to VERIFIED."
    ),
}


@dataclass
class SignalResult:
    """Result of running the grading pipeline on a single evidence record."""

    evidence_id: str
    final_tier: str
    score: float
    contributors: List[Dict[str, Any]] = field(default_factory=list)
    rules_triggered: List[str] = field(default_factory=list)
    rationale: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _owner_of(record: Dict[str, Any]) -> Optional[str]:
    source = record.get("source") or {}
    owner = source.get("owner")
    if owner:
        return owner.strip().lower()
    url = source.get("url") or ""
    if not url:
        return None
    m = re.match(r"https?://([^/]+)/?", url)
    return m.group(1).lower() if m else None


def _has_audit_trace(record: Dict[str, Any]) -> bool:
    meta = record.get("metadata") or {}
    return bool(meta.get("auditor_id")) and bool(meta.get("audited_at"))


def grade_record(
    record: Dict[str, Any],
    *,
    corpus: Optional[Sequence[Dict[str, Any]]] = None,
) -> SignalResult:
    """
    Apply the six-tier signal grading to a single evidence record.

    Parameters
    ----------
    record:
        A dict that matches EVIDENCE_SCHEMA (validated separately).
    corpus:
        The full set of evidence records in the current job.  Used to
        detect REPEAT and SAME_OWNER patterns across submissions.
    """

    corpus = corpus or [record]
    contributors: List[Dict[str, Any]] = []
    rules_triggered: List[str] = []

    # ----- Raw tier signals ----------------------------------------------
    is_self_test = bool((record.get("metadata") or {}).get("self_test"))
    owner = _owner_of(record)
    claim_text = (record.get("claim") or "").strip().lower()
    cross_refs = record.get("cross_references") or []

    same_owner_count = 0
    repeat_count = 0
    if owner:
        for other in corpus:
            if other is record:
                continue
            if _owner_of(other) == owner:
                same_owner_count += 1
            if (other.get("claim") or "").strip().lower() == claim_text:
                repeat_count += 1

    # Plus the record's own cross references count toward repeat strength.
    cross_count = len([c for c in cross_refs if c])

    has_external_corroboration = cross_count >= 2 or (
        cross_count >= 1 and repeat_count >= 1
    )

    is_audited = _has_audit_trace(record)

    # ----- Tier selection -------------------------------------------------
    if is_audited:
        final_tier = "AUDITED"
    elif has_external_corroboration and repeat_count >= 1:
        final_tier = "VERIFIED"
    elif repeat_count >= 1:
        final_tier = "REPEAT"
    elif is_self_test:
        final_tier = "SELF_TEST"
    elif same_owner_count >= 2:
        final_tier = "SAME_OWNER"
    else:
        final_tier = "UNVERIFIED"

    # ----- Anti-abuse rules ---------------------------------------------
    # R1: no self promotion -> cap at UNVERIFIED if only self-tests.
    if final_tier in {"SELF_TEST", "SAME_OWNER"} and not has_external_corroboration:
        if final_tier == "SAME_OWNER":
            rules_triggered.append("R1_no_self_promotion")
        final_tier = "UNVERIFIED"

    # R2: repeat needs diversity; cap at REPEAT when no diverse owners.
    if final_tier == "REPEAT":
        owners = {
            _owner_of(other)
            for other in corpus
            if (other.get("claim") or "").strip().lower() == claim_text
        }
        owners.discard(None)
        if repeat_count >= 3 and len(owners) <= 1:
            rules_triggered.append("R2_repeat_requires_diversity")
            final_tier = "REPEAT"  # already capped, but record the trigger.

    # R3: audit requires trace.
    if final_tier == "AUDITED" and not is_audited:
        rules_triggered.append("R3_audit_requires_trace")
        final_tier = "VERIFIED"

    # ----- Score ----------------------------------------------------------
    base = TIER_WEIGHTS[final_tier]
    bonus = 0.0
    if cross_count:
        bonus += min(0.10, 0.02 * cross_count)
        contributors.append({"kind": "cross_references", "count": cross_count})
    if repeat_count:
        bonus += min(0.10, 0.02 * repeat_count)
        contributors.append({"kind": "repeat", "count": repeat_count})
    if is_audited:
        bonus += 0.05
        contributors.append({"kind": "audit_trace"})
    score = round(min(1.0, base + bonus), 3)

    rationale = (
        f"tier={final_tier} (base={base}, bonus={round(bonus, 3)}, "
        f"final={score}); cross_refs={cross_count}, repeats={repeat_count}, "
        f"same_owner={same_owner_count}, self_test={is_self_test}"
    )

    return SignalResult(
        evidence_id=record.get("id", "<missing-id>"),
        final_tier=final_tier,
        score=score,
        contributors=contributors,
        rules_triggered=rules_triggered,
        rationale=rationale,
    )


# ---------------------------------------------------------------------------
# 3. Schema validation (lightweight)
# ---------------------------------------------------------------------------

class SchemaError(ValueError):
    """Raised when input does not match EVIDENCE_SCHEMA."""


def _validate_one(record: Any, *, index: int) -> Dict[str, Any]:
    if not isinstance(record, dict):
        raise SchemaError(f"record #{index} is not a JSON object")

    for required in ("id", "topic", "claim"):
        if required not in record or not str(record[required]).strip():
            raise SchemaError(
                f"record #{index} missing required field '{required}'"
            )

    if "cross_references" in record and not isinstance(
        record["cross_references"], list
    ):
        raise SchemaError(
            f"record #{index}.cross_references must be a list"
        )

    if "source" in record and not isinstance(record["source"], dict):
        raise SchemaError(f"record #{index}.source must be an object")

    if "metadata" in record and not isinstance(record["metadata"], dict):
        raise SchemaError(f"record #{index}.metadata must be an object")

    return record


def validate_evidence(records: Iterable[Any]) -> List[Dict[str, Any]]:
    """Validate an iterable of records, returning the cleaned list."""
    cleaned: List[Dict[str, Any]] = []
    for idx, rec in enumerate(records):
        cleaned.append(_validate_one(rec, index=idx))
    return cleaned


# ---------------------------------------------------------------------------
# 4. Outline construction
# ---------------------------------------------------------------------------

@dataclass
class OutlineNode:
    """A single node in the outline tree."""

    title: str
    summary: str = ""
    children: List["OutlineNode"] = field(default_factory=list)
    claims: List[Dict[str, Any]] = field(default_factory=list)

    def to_markdown(self, level: int = 1) -> str:
        out = [f"{'#' * level} {self.title}"]
        if self.summary:
            out.append(self.summary)
            out.append("")
        if self.claims:
            out.append(f"_{len(self.claims)} verified claim(s):_")
            for c in self.claims:
                out.append(self._format_claim(c))
            out.append("")
        for child in self.children:
            out.append(child.to_markdown(level + 1))
        return "\n".join(out)

    @staticmethod
    def _format_claim(claim: Dict[str, Any]) -> str:
        src = claim.get("source") or {}
        loc = src.get("document") or src.get("url") or "unspecified"
        page = src.get("page")
        loc_str = f"{loc}" + (f", p.{page}" if page not in (None, "") else "")
        badge = claim.get("tier", "UNVERIFIED")
        score = claim.get("score", 0.0)
        return (
            f"- **[{badge} | score {score}]** {claim['claim']} "
            f"_— source: {loc_str}; evidence id: {claim['id']}_"
        )


def _slugify(value: str) -> str:
    value = value.strip().lower()
    value = re.sub(r"[^a-z0-9]+", "-", value)
    return value.strip("-") or "topic"


def build_outline(
    records: Sequence[Dict[str, Any]],
    signals: Dict[str, SignalResult],
) -> Tuple[OutlineNode, List[Dict[str, Any]]]:
    """
    Build the outline tree.  Verified / audited claims are placed under
    their topic headings; pending claims are returned separately so the
    caller can include them in the validation report.
    """

    pending: List[Dict[str, Any]] = []
    verified_root = OutlineNode(
        title="Verified Outline",
        summary=(
            "Claims that have cleared the signal-grading pipeline.  "
            "Every claim links back to a source in the evidence corpus."
        ),
    )

    # Group verified records by topic, preserving first-seen order.
    topic_order: List[str] = []
    topic_nodes: Dict[str, OutlineNode] = {}

    for record in records:
        result = signals[record["id"]]
        tier = result.final_tier
        if tier in {"VERIFIED", "AUDITED", "REPEAT"}:
            topic = record.get("topic", "General")
            topic = str(topic).strip() or "General"
            if topic not in topic_nodes:
                topic_nodes[topic] = OutlineNode(
                    title=topic,
                    summary=(
                        f"Claims related to **{topic}**. "
                        "Each entry is annotated with its evidence tier and source."
                    ),
                )
                topic_order.append(topic)
            topic_nodes[topic].claims.append(
                {
                    "id": record["id"],
                    "claim": record["claim"],
                    "source": record.get("source") or {},
                    "tier": tier,
                    "score": result.score,
                }
            )
        else:
            pending.append(
                {
                    "id": record["id"],
                    "claim": record["claim"],
                    "topic": record.get("topic", "General"),
                    "tier": tier,
                    "score": result.score,
                    "rationale": result.rationale,
                    "rules_triggered": result.rules_triggered,
                    "metadata": record.get("metadata") or {},
                }
            )

    verified_root.children = [topic_nodes[t] for t in topic_order]
    return verified_root, pending


# ---------------------------------------------------------------------------
# 5. Follow-up questions for pending claims
# ---------------------------------------------------------------------------

_QUESTION_LIBRARY: Dict[str, str] = {
    "SELF_TEST": (
        "What independent source can corroborate this claim, and can you "
        "supply a direct quote or document reference?"
    ),
    "SAME_OWNER": (
        "Are there corroborating references from a domain other than the "
        "original submitter?"
    ),
    "REPEAT": (
        "Do any of the repeating submissions come from independent sources "
        "with diverse ownership?"
    ),
    "UNVERIFIED": (
        "Please provide at least two independent sources (URL, document, "
        "or page) that confirm this claim."
    ),
}


def follow_up_for(claim: Dict[str, Any]) -> str:
    tier = claim.get("tier", "UNVERIFIED")
    return _QUESTION_LIBRARY.get(tier, _QUESTION_LIBRARY["UNVERIFIED"])


# ---------------------------------------------------------------------------
# 6. Markdown templates
# ---------------------------------------------------------------------------

OUTLINE_TEMPLATE_BODY = """\
# {title}

> Generated on {generated_at} by `signal_outline_generator.py`.
> This outline is grounded in evidence that passed the signal-grading
> pipeline.  Each claim is annotated with its tier and source so the
> author can trace it back to the original record.

{body}

---

## Traceability Summary

| # | Evidence ID | Topic | Tier | Score | Source |
|---|-------------|-------|------|-------|--------|
{trace_table}

_Total claims graded: **{total}** — Verified: **{verified}**, \
Pending: **{pending}**, Avg score: **{avg_score}**._
"""


VALIDATION_REPORT_BODY = """\
# Validation Report

_Generated {generated_at}._

## Run metadata

- **Run id:** `{run_id}`
- **Total records:** {total}
- **Tier distribution:** {distribution}

## Pending claims ({pending_count})

These claims have **not** cleared the signal-grading pipeline.  They are
listed here so the author can resolve them before publication.

{pending_section}

## Anti-abuse rules

{rule_block}

## Per-record grading detail

{detail_table}
"""


def _trace_table_row(idx: int, claim: Dict[str, Any]) -> str:
    src = claim.get("source") or {}
    loc = src.get("document") or src.get("url") or "—"
    return (
        f"| {idx} | `{claim['id']}` | {claim.get('topic', '—')} | "
        f"{claim.get('tier', '—')} | {claim.get('score', 0.0)} | {loc} |"
    )


def render_outline(
    *,
    run_id: str,
    outline: OutlineNode,
    trace_rows: List[Dict[str, Any]],
    counts: Dict[str, int],
    avg_score: float,
    title: str = "Signal-Enhanced Fact-Checking Outline",
) -> str:
    body = outline.to_markdown(level=2)
    table_lines = "\n".join(_trace_table_row(i + 1, r) for i, r in enumerate(trace_rows))
    return OUTLINE_TEMPLATE_BODY.format(
        title=title,
        generated_at=_dt.datetime.utcnow().isoformat(timespec="seconds") + "Z",
        body=body,
        trace_table=table_lines,
        total=counts["total"],
        verified=counts["verified"],
        pending=counts["pending"],
        avg_score=avg_score,
    )


def render_validation_report(
    *,
    run_id: str,
    distribution: Dict[str, int],
    pending: List[Dict[str, Any]],
    detail_rows: List[Dict[str, Any]],
    counts: Dict[str, int],
) -> str:
    rule_block = "\n".join(
        f"- **{name}** — {desc}" for name, desc in ABUSE_RULES.items()
    )

    if pending:
        pending_lines: List[str] = []
        for i, claim in enumerate(pending, 1):
            pending_lines.append(
                f"{i}. **{claim['tier']}** — _{claim.get('topic', '—')}_\n"
                f"   - Claim: {claim['claim']}\n"
                f"   - Evidence id: `{claim['id']}`\n"
                f"   - Score: {claim['score']}\n"
                f"   - Follow-up: {follow_up_for(claim)}\n"
                f"   - Rationale: `{claim['rationale']}`"
            )
        pending_section = "\n".join(pending_lines)
    else:
        pending_section = "_No pending claims — all evidence has cleared the pipeline._"

    detail_table = (
        "| Evidence ID | Tier | Score | Rules | Rationale |\n"
        "|-------------|------|-------|-------|-----------|\n"
        + "\n".join(
            f"| `{row['id']}` | {row['tier']} | {row['score']} | "
            f"{', '.join(row['rules']) or '—'} | {row['rationale']} |"
            for row in detail_rows
        )
    )

    return VALIDATION_REPORT_BODY.format(
        generated_at=_dt.datetime.utcnow().isoformat(timespec="seconds") + "Z",
        run_id=run_id,
        total=counts["total"],
        distribution=json.dumps(distribution, ensure_ascii=False),
        pending_count=len(pending),
        pending_section=pending_section,
        rule_block=rule_block,
        detail_table=detail_table,
    )


# ---------------------------------------------------------------------------
# 7. Top-level pipeline
# ---------------------------------------------------------------------------

def _coerce_input(evidence_input: Any) -> List[Dict[str, Any]]:
    """Accept a JSON string, dict, or list and return a list of records."""
    if isinstance(evidence_input, str):
        stripped = evidence_input.strip()
        if not stripped:
            return []
        # Try JSON first.
        try:
            parsed = json.loads(stripped)
        except json.JSONDecodeError:
            # Fall back to a "claim per line" simple parser.
            return [
                {
                    "id": str(uuid.uuid4()),
                    "topic": "General",
                    "claim": line.strip(),
                }
                for line in stripped.splitlines()
                if line.strip()
            ]
        return _coerce_input(parsed)

    if isinstance(evidence_input, dict):
        if "evidence" in evidence_input and isinstance(evidence_input["evidence"], list):
            return _coerce_input(evidence_input["evidence"])
        return [evidence_input]

    if isinstance(evidence_input, list):
        return _coerce_input([r for r in evidence_input])

    raise SchemaError("Unsupported evidence input type")


def generate_outline(
    evidence_input: Any,
    output_dir: Optional[str] = None,
    *,
    title: str = "Signal-Enhanced Fact-Checking Outline",
) -> Dict[str, Any]:
    """
    Run the full pipeline.

    Returns a dictionary with the structured report.  When ``output_dir`` is
    supplied, the four artifacts listed in the plan are written there.
    """

    raw_records = _coerce_input(evidence_input)
    records = validate_evidence(raw_records)

    # Signal grading.
    signals: Dict[str, SignalResult] = {}
    distribution: Dict[str, int] = defaultdict(int)
    detail_rows: List[Dict[str, Any]] = []
    for record in records:
        result = grade_record(record, corpus=records)
        signals[record["id"]] = result
        distribution[result.final_tier] += 1
        detail_rows.append(
            {
                "id": record["id"],
                "tier": result.final_tier,
                "score": result.score,
                "rules": result.rules_triggered,
                "rationale": result.rationale,
            }
        )

    outline, pending = build_outline(records, signals)

    # Build trace rows for the outline's traceability table.
    trace_rows: List[Dict[str, Any]] = []
    for child in outline.children:
        for claim in child.claims:
            trace_rows.append(
                {
                    "id": claim["id"],
                    "topic": child.title,
                    "tier": claim["tier"],
                    "score": claim["score"],
                    "source": (claim.get("source") or {}).get("document")
                    or (claim.get("source") or {}).get("url")
                    or "—",
                }
            )

    total = len(records)
    verified = sum(1 for r in records if signals[r["id"]].final_tier in {"VERIFIED", "AUDITED", "REPEAT"})
    pending_count = total - verified
    avg_score = round(
        sum(signals[r["id"]].score for r in records) / total, 3
    ) if total else 0.0

    counts = {
        "total": total,
        "verified": verified,
        "pending": pending_count,
    }

    run_id = str(uuid.uuid4())
    outline_md = render_outline(
        run_id=run_id,
        outline=outline,
        trace_rows=trace_rows,
        counts=counts,
        avg_score=avg_score,
        title=title,
    )
    report_md = render_validation_report(
        run_id=run_id,
        distribution=dict(distribution),
        pending=pending,
        detail_rows=detail_rows,
        counts=counts,
    )

    report: Dict[str, Any] = {
        "run_id": run_id,
        "counts": counts,
        "tier_distribution": dict(distribution),
        "average_score": avg_score,
        "outline_markdown": outline_md,
        "validation_report_markdown": report_md,
        "pending_claims": pending,
        "graded_signals": {k: v.to_dict() for k, v in signals.items()},
        "schema": EVIDENCE_SCHEMA,
    }

    if output_dir:
        os.makedirs(output_dir, exist_ok=True)
        with open(
            os.path.join(output_dir, "evidence_schema.json"), "w", encoding="utf-8"
        ) as fh:
            json.dump(EVIDENCE_SCHEMA, fh, indent=2, ensure_ascii=False)
        with open(
            os.path.join(output_dir, "outline_template.md"), "w", encoding="utf-8"
        ) as fh:
            fh.write(outline_md)
        with open(
            os.path.join(output_dir, "validation_report.md"), "w", encoding="utf-8"
        ) as fh:
            fh.write(report_md)

        # Persist the JSON report alongside the markdown artifacts.
        with open(
            os.path.join(output_dir, "report.json"), "w", encoding="utf-8"
        ) as fh:
            json.dump(
                {
                    "run_id": run_id,
                    "counts": counts,
                    "tier_distribution": dict(distribution),
                    "average_score": avg_score,
                    "pending_claims": pending,
                    "graded_signals": {k: v.to_dict() for k, v in signals.items()},
                },
                fh,
                indent=2,
                ensure_ascii=False,
            )

    return report


# ---------------------------------------------------------------------------
# 8. CLI
# ---------------------------------------------------------------------------

_DEMO_EVIDENCE: List[Dict[str, Any]] = [
    {
        "id": "ev-001",
        "topic": "Climate",
        "claim": "Global mean surface temperature rose 1.1 °C above the 1850–1900 baseline by 2019.",
        "source": {
            "url": "https://example.org/ipcc-ar6",
            "document": "IPCC AR6 WG1 Summary for Policymakers",
            "page": 6,
            "quote": "Global surface temperature averaged over 2010–2019 was 1.1 °C higher than 1850–1900.",
            "owner": "ipcc.example.org",
        },
        "cross_references": ["ev-002"],
        "metadata": {
            "auditor_id": "reviewer-7",
            "audited_at": "2024-04-01T00:00:00Z",
        },
    },
    {
        "id": "ev-002",
        "topic": "Climate",
        "claim": "Global mean surface temperature rose 1.1 °C above the 1850–1900 baseline by 2019.",
        "source": {
            "url": "https://example.org/noaa-climate",
            "document": "NOAA Climate Report 2021",
            "page": 12,
            "owner": "noaa.example.org",
        },
        "cross_references": ["ev-001"],
    },
    {
        "id": "ev-003",
        "topic": "Health",
        "claim": "A specific vitamin cures COVID-19.",
        "source": {
            "url": "https://blog.example.com/post-42",
            "document": "Personal blog",
            "owner": "blog.example.com",
        },
        "metadata": {"self_test": True},
    },
    {
        "id": "ev-004",
        "topic": "Finance",
        "claim": "Quarterly earnings exceeded analyst expectations by 12%.",
        "source": {
            "url": "https://example.org/sec-filing",
            "document": "10-Q Filing Q3 2024",
            "page": 4,
            "owner": "sec.example.org",
        },
        "cross_references": [],
    },
]


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="signal_outline_generator",
        description=(
            "Generate a fact-checking outline with signal-graded evidence."
        ),
    )
    parser.add_argument(
        "--input",
        help=(
            "Path to a JSON file containing the evidence. "
            "If omitted, a built-in demo dataset is used."
        ),
    )
    parser.add_argument(
        "--output-dir",
        default="signal_outline_output",
        help="Directory where artifacts will be written.",
    )
    parser.add_argument(
        "--title",
        default="Signal-Enhanced Fact-Checking Outline",
        help="Title to embed in the outline markdown.",
    )
    parser.add_argument(
        "--stdout",
        action="store_true",
        help="Also print the validation report to stdout.",
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = _build_arg_parser()
    args = parser.parse_args(argv)

    if args.input:
        with open(args.input, "r", encoding="utf-8") as fh:
            payload = fh.read()
    else:
        payload = json.dumps(_DEMO_EVIDENCE, indent=2)

    report = generate_outline(
        evidence_input=payload,
        output_dir=args.output_dir,
        title=args.title,
    )

    if args.stdout:
        print(report["validation_report_markdown"])

    summary = (
        f"Outline generated. "
        f"Verified={report['counts']['verified']}, "
        f"Pending={report['counts']['pending']}, "
        f"Avg score={report['average_score']}. "
        f"Artifacts written to '{args.output_dir}'."
    )
    print(summary)
    return 0


if __name__ == "__main__":
    sys.exit(main())