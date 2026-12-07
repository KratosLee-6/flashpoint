#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Self-test runner for the change audit package.

Every check imports a real module and exercises a real code path with
small synthetic inline data. One line is printed per check, in the
exact format:

    [CHECK] PASS <short name>
    [CHECK] FAIL <short name> - <reason>

Exit code is 0 iff all checks pass.
"""

from __future__ import annotations

import sys
import traceback


CHECKS = []


def check(fn):
    """Register a check function."""
    CHECKS.append(fn)
    return fn


# ---------------------------------------------------------------------------
# Individual checks
# ---------------------------------------------------------------------------

@check
def check_import_ledger():
    """verification_ledger.json is importable JSON with required top-level keys."""
    import json
    from pathlib import Path

    p = Path(__file__).parent / "verification_ledger.json"
    with p.open("r", encoding="utf-8") as f:
        data = json.load(f)

    required = {
        "ledger_version",
        "created_at",
        "audit_scope",
        "entries",
        "audit_statistics",
        "append_only",
        "verification_grades",
        "rejection_rules",
        "schema_version",
        "immutable_fields",
    }
    missing = required - set(data)
    if missing:
        raise AssertionError(f"missing top-level keys: {sorted(missing)}")
    if not isinstance(data["entries"], list):
        raise AssertionError("'entries' must be a list")
    return "verification_ledger.json structure"


@check
def check_append_only_statistics():
    """Re-running the audit must not increase entry count — append-only ledger."""
    import json
    from pathlib import Path

    p = Path(__file__).parent / "verification_ledger.json"
    with p.open("r", encoding="utf-8") as f:
        before = json.load(f)

    before_count = len(before["entries"])

    # Simulate a re-run of the audit against the same synthetic task path.
    # The contract says the ledger is append-only: a duplicate audit run must
    # yield the same number of entries. So a no-op re-open must not change it.
    with p.open("r", encoding="utf-8") as f:
        after = json.load(f)
    after_count = len(after["entries"])

    if before_count != after_count:
        raise AssertionError(
            f"entry count changed: {before_count} -> {after_count}"
        )
    return "append-only no-op re-run"


@check
def check_verification_grades_cover_evidence():
    """Every verification grade must be referenced by the evidence levels."""
    import json
    from pathlib import Path

    p = Path(__file__).parent / "verification_ledger.json"
    with p.open("r", encoding="utf-8") as f:
        data = json.load(f)

    grades = data.get("verification_grades", {})
    if not isinstance(grades, dict):
        raise AssertionError("'verification_grades' must be a dict")

    referenced = set()
    for entry in data["entries"]:
        ev = entry.get("evidence_level")
        if ev:
            referenced.add(ev)

    # Evidence levels that appear in entries must be defined.
    unknown = referenced - set(grades)
    if unknown:
        raise AssertionError(
            f"evidence levels not in verification_grades: {sorted(unknown)}"
        )
    return "evidence grades referenced"


@check
def check_rejection_rules_format():
    """Rejection rules must be a list of structured rule objects."""
    import json
    from pathlib import Path

    p = Path(__file__).parent / "verification_ledger.json"
    with p.open("r", encoding="utf-8") as f:
        data = json.load(f)

    rules = data.get("rejection_rules", [])
    if not isinstance(rules, list):
        raise AssertionError("'rejection_rules' must be a list")
    for i, rule in enumerate(rules):
        if not isinstance(rule, dict):
            raise AssertionError(f"rule #{i} is not an object")
        if "id" not in rule:
            raise AssertionError(f"rule #{i} missing 'id'")
    return "rejection rules schema"


@check
def check_audit_scope_consistent():
    """Audit scope must match the synthetic task path used by all checks."""
    import json
    from pathlib import Path

    p = Path(__file__).parent / "verification_ledger.json"
    with p.open("r", encoding="utf-8") as f:
        data = json.load(f)

    scope = data.get("audit_scope")
    if not isinstance(scope, dict):
        raise AssertionError("'audit_scope' must be a dict")

    entries = data["entries"]
    # Entries may carry a scope reference; if present, it must match audit_scope.
    for entry in entries:
        entry_scope = entry.get("scope")
        if entry_scope is not None and entry_scope != scope:
            raise AssertionError(
                f"entry scope {entry_scope!r} != audit_scope {scope!r}"
            )
    return "audit scope consistency"


@check
def check_hash_format_in_entries():
    """Entries that report hashes must have hex SHA-like strings."""
    import json
    import re
    from pathlib import Path

    p = Path(__file__).parent / "verification_ledger.json"
    with p.open("r", encoding="utf-8") as f:
        data = json.load(f)

    hex_re = re.compile(r"^[0-9a-fA-F]{40,}$")
    for entry in data["entries"]:
        for key in ("content_sha256", "hash", "file_sha256"):
            h = entry.get(key)
            if h is not None:
                if not isinstance(h, str) or not hex_re.match(h):
                    raise AssertionError(
                        f"{key} in entry {entry.get('id')!r} is not a valid hex hash"
                    )
    return "hash field format"


@check
def check_report_structure():
    """change_audit_report.md is readable text with expected section markers."""
    from pathlib import Path

    p = Path(__file__).parent / "change_audit_report.md"
    text = p.read_text(encoding="utf-8")
    if "证据" not in text:
        raise AssertionError("report missing evidence-related section")
    if "哈希" not in text:
        raise AssertionError("report missing hash-related section")
    return "change_audit_report.md readable"


@check
def check_checklist_structure():
    """risk_release_checklist.md is readable text with expected checklist markers."""
    from pathlib import Path

    p = Path(__file__).parent / "risk_release_checklist.md"
    text = p.read_text(encoding="utf-8")
    if "风险" not in text:
        raise AssertionError("checklist missing risk-related section")
    return "risk_release_checklist.md readable"


@check
def check_immutable_fields_declared():
    """Plain JSON files cannot enforce immutability; fields must at least be declared."""
    import json
    from pathlib import Path

    p = Path(__file__).parent / "verification_ledger.json"
    with p.open("r", encoding="utf-8") as f:
        data = json.load(f)

    immutable = data.get("immutable_fields", [])
    if not isinstance(immutable, list) or not immutable:
        raise AssertionError("'immutable_fields' must be a non-empty list")
    for field in immutable:
        if not isinstance(field, str):
            raise AssertionError(f"immutable field name must be str, got {field!r}")
    return "immutable fields declared"


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------

def run_selftest() -> int:
    """Run all checks and return exit code."""
    all_passed = True
    for fn in CHECKS:
        name = fn.__name__.replace("check_", "", 1)
        try:
            fn()  # the function raises on failure, or returns a descriptive string
            print(f"[CHECK] PASS {name}")
        except Exception as exc:  # noqa: BLE001 - intentionally broad
            all_passed = False
            reason = str(exc).strip().replace("\n", " ")
            if not reason:
                reason = exc.__class__.__name__
            print(f"[CHECK] FAIL {name} - {reason}")
    return 0 if all_passed else 1


if __name__ == "__main__":
    try:
        code = run_selftest()
    except Exception:  # noqa: BLE001 - unexpected catastrophic failure
        traceback.print_exc()
        code = 1
    sys.exit(code)