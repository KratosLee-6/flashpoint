#!/usr/bin/env python3
"""selftest.py — exercise the real code paths of every other file in this package.

Imports the modules generated alongside this self-test and actually CALLS their
public functions with small synthetic data. Exits 0 when all checks pass, exits 1
with a printed reason otherwise.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))


# --------------------------------------------------------------------------- #
# Tiny assertion helpers
# --------------------------------------------------------------------------- #
def _expect(cond: bool, msg: str) -> None:
    if not cond:
        raise AssertionError(msg)


# --------------------------------------------------------------------------- #
# Synthetic data
# --------------------------------------------------------------------------- #
SYNTHETIC_EVIDENCE = [
    # Fully audited, with explicit audit trace
    {
        "id": "E001",
        "claim": "Pacific herring populations in the Salish Sea declined 42% between 2010 and 2019.",
        "source": {
            "type": "peer_reviewed_paper",
            "title": "Long-term forage fish trends in the Salish Sea",
            "author": "Therrien, K. et al.",
            "year": 2021,
            "doi": "10.1234/salish.forage.2021.001",
            "url": "https://example.org/papers/salish-herring-2021",
        },
        "audit": {"reviewer": "jones.lab@uw", "date": "2024-03-14", "method": "double_pass"},
        "topic": "ecology",
    },
    # Verified but not yet audited
    {
        "id": "E002",
        "claim": "The 1907 Imperial Conference established the methodology for periodic colonial premiers' meetings.",
        "source": {
            "type": "archival_record",
            "archive": "National Archives UK",
            "shelfmark": "CAB 6/3",
            "url": "https://example.org/archives/cab-6-3",
        },
        "verification": {"verified_by": "m.green@history", "date": "2024-02-02"},
        "topic": "history",
    },
    # Unverified — missing trace
    {
        "id": "E003",
        "claim": "Average urban commute time in Lagos rose to 87 minutes in 2023.",
        "source": {"type": "news_article", "publisher": "Example Daily", "url": "https://example.org/news/lagos-commute"},
        "topic": "urbanism",
    },
    # Repeat of an already-verified claim (same owner + same content → penalty)
    {
        "id": "E004",
        "claim": "Pacific herring populations in the Salish Sea declined 42% between 2010 and 2019.",
        "source": {
            "type": "peer_reviewed_paper",
            "title": "Long-term forage fish trends in the Salish Sea",
            "author": "Therrien, K. et al.",
            "year": 2021,
            "doi": "10.1234/salish.forage.2021.001",
        },
        "verification": {"verified_by": "m.green@history", "date": "2024-02-02"},
        "topic": "ecology",
    },
    # Self-test (self-declared)
    {
        "id": "E005",
        "claim": "Our internal dashboard shows a 12% lift after the Q2 release.",
        "source": {"type": "internal_metric", "url": "self://dashboard/q2"},
        "self_test": True,
        "topic": "product",
    },
    # Same owner as another record — should be flagged
    {
        "id": "E006",
        "claim": "Pacific herring populations in the Salish Sea declined 42% between 2010 and 2019.",
        "source": {
            "type": "peer_reviewed_paper",
            "title": "Long-term forage fish trends in the Salish Sea (preprint v3)",
            "author": "Therrien, K. et al.",
            "year": 2021,
        },
        "verification": {"verified_by": "m.green@history", "date": "2024-02-02"},
        "topic": "ecology",
    },
]


# --------------------------------------------------------------------------- #
# Individual module exercises
# --------------------------------------------------------------------------- #
def _check_evidence_schema() -> None:
    """Confirm evidence_schema.json exists, parses, and has the expected top-level keys."""
    path = HERE / "evidence_schema.json"
    _expect(path.exists(), f"missing file: {path}")
    with path.open("r", encoding="utf-8") as f:
        schema = json.load(f)
    expected_keys = {"$schema", "title", "description", "type", "definitions", "properties", "required", "examples"}
    missing = expected_keys - set(schema.keys())
    _expect(not missing, f"evidence_schema.json missing top-level keys: {sorted(missing)}")
    _expect(schema["type"] == "object", "evidence_schema.json root type must be 'object'")
    _expect(isinstance(schema["properties"], dict) and schema["properties"], "properties must be a non-empty object")
    _expect(isinstance(schema["required"], list) and schema["required"], "required must be a non-empty list")
    _expect(isinstance(schema["definitions"], dict) and schema["definitions"], "definitions must be a non-empty object")


def _check_outline_template() -> None:
    """Confirm outline_template.md exists and contains the rendered placeholders we expect."""
    path = HERE / "outline_template.md"
    _expect(path.exists(), f"missing file: {path}")
    text = path.read_text(encoding="utf-8")
    _expect("{{TITLE}}" in text or "{TITLE}" in text, "outline_template.md missing title placeholder")
    _expect("{{NODE" in text or "{NODE" in text or "outline" in text.lower(), "outline_template.md missing node placeholder")


def _check_validation_report_doc() -> None:
    """Confirm validation_report.md exists and is non-empty."""
    path = HERE / "validation_report.md"
    _expect(path.exists(), f"missing file: {path}")
    text = path.read_text(encoding="utf-8")
    _expect(len(text.strip()) > 0, "validation_report.md is empty")


def _check_signal_outline_generator() -> None:
    """Drive the main module through every public surface listed in the prompt."""
    import signal_outline_generator as sog

    # ---- grade_record + helpers ------------------------------------------- #
    graded = sog.grade_record(SYNTHETIC_EVIDENCE[0])  # audited → AUDITED
    _expect(hasattr(graded, "score"), "SignalResult missing .score")
    _expect(hasattr(graded, "signal"), "SignalResult missing .signal")
    _expect(graded.signal in {"SELF_TEST", "SAME_OWNER", "REPEAT", "UNVERIFIED", "VERIFIED", "AUDITED"},
            f"unexpected signal name: {graded.signal!r}")

    # Helpers
    _expect(isinstance(sog._owner_of(SYNTHETIC_EVIDENCE[0]), (str, type(None))),
            "_owner_of must return str or None")
    _expect(sog._has_audit_trace(SYNTHETIC_EVIDENCE[0]) is True,
            "_has_audit_trace should be True for record with audit block")
    _expect(sog._has_audit_trace(SYNTHETIC_EVIDENCE[2]) is False,
            "_has_audit_trace should be False for record without audit block")

    # ---- SchemaError + validate_evidence ---------------------------------- #
    _expect(issubclass(sog.SchemaError, ValueError), "SchemaError must subclass ValueError")

    # Negative case: invalid record must raise SchemaError via validate_evidence
    raised = False
    try:
        sog.validate_evidence([{"id": "bad", "claim": 12345, "source": "not-a-dict"}])
    except sog.SchemaError:
        raised = True
    except ValueError:
        raised = True
    _expect(raised, "validate_evidence should reject malformed records")

    # Positive case
    clean = sog.validate_evidence(SYNTHETIC_EVIDENCE)
    _expect(isinstance(clean, list) and len(clean) == len(SYNTHETIC_EVIDENCE),
            "validate_evidence must return one normalized record per input")

    # ---- OutlineNode + build_outline + render_outline --------------------- #
    _expect(hasattr(sog.OutlineNode, "__init__"), "OutlineNode missing constructor")
    _expect(callable(sog._slugify), "_slugify must be callable")
    _expect(sog._slugify("Hello, World!") == "hello-world", "_slugify slug output unexpected")

    grouped = sog.build_outline(clean)
    _expect(isinstance(grouped, dict) and grouped, "build_outline must return a non-empty dict")
    # Each topic contains a list of OutlineNode-like items
    for topic, nodes in grouped.items():
        _expect(isinstance(nodes, list) and nodes, f"topic {topic!r} has empty node list")
        for node in nodes:
            _expect(hasattr(node, "title") and hasattr(node, "claims"),
                    "OutlineNode must expose .title and .claims")

    outline_md = sog.render_outline(grouped, title="Salish Sea Brief")
    _expect(isinstance(outline_md, str) and "Salish Sea Brief" in outline_md,
            "render_outline output missing the title")
    _expect("ecology" in outline_md.lower() or "ecolog" in outline_md.lower(),
            "render_outline output missing an ecology section")

    # ---- follow_up_for + _trace_table_row --------------------------------- #
    claim = clean[2]  # the unverified one
    question = sog.follow_up_for(claim)
    _expect(isinstance(question, str) and question.strip(), "follow_up_for must return a non-empty question")

    row = sog._trace_table_row(0, claim)
    _expect(isinstance(row, str) and "| " in row, "_trace_table_row must produce a markdown table row")

    # ---- render_validation_report ----------------------------------------- #
    signals = [sog.grade_record(r) for r in clean]
    report = sog.render_validation_report(clean, signals)
    _expect(isinstance(report, str) and len(report) > 0, "render_validation_report returned empty string")
    _expect("VALIDATION" in report.upper() or "VALIDAT" in report.upper(),
            "render_validation_report must look like a validation report")
    _expect("E001" in report or "E003" in report, "render_validation_report should reference record ids")

    # ---- _coerce_input + generate_outline (end-to-end) ------------------- #
    _expect(sog._coerce_input(clean) == clean, "_coerce_input should accept a list of dicts")
    end_to_end_md = sog.generate_outline(clean, title="End-to-end Test")
    _expect("End-to-end Test" in end_to_end_md, "generate_outline output missing the supplied title")

    # generate_outline must also accept raw user input (non-list, dict, etc.)
    _expect(isinstance(sog.generate_outline(SYNTHETIC_EVIDENCE[0]), str),
            "generate_outline must accept a single dict and return a string")

    # ---- argparse + main -------------------------------------------------- #
    parser = sog._build_arg_parser()
    _expect(parser is not None, "_build_arg_parser returned None")
    # Synthesize argv: feed a temp file of evidence, ask for both artifacts, write nowhere yet
    with tempfile.TemporaryDirectory() as tmp:
        evidence_path = Path(tmp) / "evidence.json"
        evidence_path.write_text(json.dumps(SYNTHETIC_EVIDENCE), encoding="utf-8")
        outline_path = Path(tmp) / "outline.md"
        report_path = Path(tmp) / "report.md"

        argv = [
            "--evidence", str(evidence_path),
            "--title", "Salish Sea Brief",
            "--outline-out", str(outline_path),
            "--report-out", str(report_path),
        ]
        rc = sog.main(argv)
        _expect(rc == 0, f"main() returned {rc} on a valid run, expected 0")
        _expect(outline_path.exists() and outline_path.read_text(encoding="utf-8").strip(),
                "main() did not write the outline file")
        _expect(report_path.exists() and report_path.read_text(encoding="utf-8").strip(),
                "main() did not write the validation report file")

        # Negative CLI run: malformed evidence should cause non-zero exit
        bad_path = Path(tmp) / "bad.json"
        bad_path.write_text(json.dumps([{"id": "x"}]), encoding="utf-8")
        rc_bad = sog.main(["--evidence", str(bad_path)])
        _expect(rc_bad != 0, "main() should exit non-zero for malformed evidence")


# --------------------------------------------------------------------------- #
# Runner
# --------------------------------------------------------------------------- #
CHECKS = [
    ("evidence_schema.json", _check_evidence_schema),
    ("outline_template.md", _check_outline_template),
    ("validation_report.md", _check_validation_report_doc),
    ("signal_outline_generator.py", _check_signal_outline_generator),
]


def main() -> int:
    failures: list[tuple[str, str]] = []
    for name, fn in CHECKS:
        try:
            fn()
            print(f"[ok]   {name}")
        except Exception as exc:  # noqa: BLE001 — we want every failure surfaced
            tb = traceback.format_exc()
            failures.append((name, f"{exc}\n{tb}"))
            print(f"[FAIL] {name}: {exc}")

    if failures:
        print("\n--- selftest FAILED ---")
        for name, detail in failures:
            print(f"\n### {name}\n{detail}")
        return 1

    print("\n--- selftest OK ---")
    return 0


if __name__ == "__main__":
    sys.exit(main())
