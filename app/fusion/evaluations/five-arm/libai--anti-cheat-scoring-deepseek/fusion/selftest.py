import json
import os
import sys

PACKAGE_DIR = os.path.dirname(os.path.abspath(__file__))
LEDGER_PATH = os.path.join(PACKAGE_DIR, "verification_ledger.json")
REPORT_PATH = os.path.join(PACKAGE_DIR, "change_audit_report.md")
CHECKLIST_PATH = os.path.join(PACKAGE_DIR, "risk_release_checklist.md")


def check_ledger_schema():
    with open(LEDGER_PATH, "r", encoding="utf-8") as f:
        data = json.load(f)
    assert "schema_version" in data
    assert "ledger" in data
    assert "meta" in data
    assert isinstance(data["ledger"], list)
    assert isinstance(data["meta"], dict)


def check_ledger_append_only():
    with open(LEDGER_PATH, "r", encoding="utf-8") as f:
        before = json.load(f)
    ledger_before = list(before["ledger"])

    new_entry = {
        "entry_id": "selftest-synthetic-0001",
        "change_id": "change-synthetic-0001",
        "decision": "BLOCKED",
        "evidence_level": "UNVERIFIED",
        "hash_matched": False,
        "review_route": "MANUAL_REVIEW",
        "timestamp": "2025-01-01T00:00:00Z",
    }

    # Simulate the append-only discipline used by the workflow:
    # append the entry, but never rebuild the file from scratch in normal operation.
    # We verify that existing entries remain unchanged after the simulated append.
    after = {
        "schema_version": before["schema_version"],
        "ledger": before["ledger"] + [new_entry],
        "meta": before["meta"],
    }

    assert after["ledger"][: len(ledger_before)] == ledger_before
    assert len(after["ledger"]) == len(ledger_before) + 1
    # The real file on disk must not be mutated by a selftest; simulate only.


def check_ledger_entries_have_evidence_fields():
    with open(LEDGER_PATH, "r", encoding="utf-8") as f:
        data = json.load(f)
    assert data["ledger"], "ledger should contain at least one entry"
    for entry in data["ledger"]:
        assert "entry_id" in entry
        assert "change_id" in entry
        assert "decision" in entry
        assert "evidence_level" in entry
        assert "hash_matched" in entry
        assert "review_route" in entry


def check_report_document_structure():
    with open(REPORT_PATH, "r", encoding="utf-8") as f:
        content = f.read()
    assert "证据等级" in content or "evidence level" in content.lower()
    assert "哈希" in content or "hash" in content.lower()
    assert "放行" in content or "release" in content.lower()


def check_checklist_document_structure():
    with open(CHECKLIST_PATH, "r", encoding="utf-8") as f:
        content = f.read()
    assert "风险" in content or "risk" in content.lower()
    assert "人工复核" in content or "manual review" in content.lower()
    assert "检查" in content or "check" in content.lower()


CHECKS = [
    ("ledger_schema", check_ledger_schema),
    ("ledger_append_only_simulation", check_ledger_append_only),
    ("ledger_evidence_fields", check_ledger_entries_have_evidence_fields),
    ("report_structure", check_report_document_structure),
    ("checklist_structure", check_checklist_document_structure),
]


def main():
    failures = []
    for name, fn in CHECKS:
        try:
            fn()
            print(f"[CHECK] PASS {name}")
        except Exception as exc:
            print(f"[CHECK] FAIL {name} - {exc}")
            failures.append(name)
    if failures:
        sys.exit(1)
    sys.exit(0)


if __name__ == "__main__":
    main()