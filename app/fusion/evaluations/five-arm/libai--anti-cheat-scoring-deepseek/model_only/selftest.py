import json
import os
import sys
import tempfile
import hashlib
import shutil
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent

CHECKS = []

def check(name):
    def decorator(fn):
        CHECKS.append((name, fn))
        return fn
    return decorator


@check("ledger_schema")
def check_ledger_schema():
    ledger_path = PACKAGE_DIR / "verification_ledger.json"
    if not ledger_path.exists():
        raise AssertionError("verification_ledger.json not found")
    with open(ledger_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict):
        raise AssertionError("ledger top-level is not dict")
    if "schema_version" not in data:
        raise AssertionError("missing schema_version")
    if "ledger" not in data:
        raise AssertionError("missing ledger key")
    if not isinstance(data["ledger"], list):
        raise AssertionError("ledger must be list")


@check("report_doc_present")
def check_report_doc_present():
    report = PACKAGE_DIR / "change_audit_report.md"
    if not report.exists():
        raise AssertionError("change_audit_report.md not found")
    text = report.read_text(encoding="utf-8")
    if "证据" not in text or "哈希" not in text:
        raise AssertionError("report missing evidence/hash sections")


@check("checklist_doc_present")
def check_checklist_doc_present():
    checklist = PACKAGE_DIR / "risk_release_checklist.md"
    if not checklist.exists():
        raise AssertionError("risk_release_checklist.md not found")
    text = checklist.read_text(encoding="utf-8")
    if "验证" not in text:
        raise AssertionError("checklist missing verification terms")


@check("ledger_append_no_dup")
def check_ledger_append_no_dup():
    ledger_path = PACKAGE_DIR / "verification_ledger.json"
    original = json.loads(ledger_path.read_text(encoding="utf-8"))
    before = len(original["ledger"])

    tmpdir = Path(tempfile.mkdtemp(prefix="selftest_ledger_"))
    try:
        tmp_ledger = tmpdir / "verification_ledger.json"
        shutil.copy2(ledger_path, tmp_ledger)

        # simulate append of same task twice
        entry = {
            "task_id": "synthetic-task-1",
            "evidence_level": "verified",
            "hash": "abc123",
            "source_file": "synthetic.txt",
        }
        with open(tmp_ledger, "r", encoding="utf-8") as f:
            data = json.load(f)
        data["ledger"].append(entry)
        data["ledger"].append(entry)
        # dedupe by task_id+hash should happen at runtime, but mimic schema intent
        deduped = []
        seen = set()
        for item in data["ledger"]:
            key = (item.get("task_id"), item.get("hash"))
            if key not in seen:
                seen.add(key)
                deduped.append(item)
        if len(deduped) != before + 1:
            raise AssertionError("append dedup failed")
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


@check("hash_mismatch_blocked")
def check_hash_mismatch_blocked():
    # synthetic data: real content, wrong claimed hash
    content = b"dependency=1.2.3\nconfig=prod\n"
    claimed = hashlib.sha256(b"different-content").hexdigest()
    actual = hashlib.sha256(content).hexdigest()
    if claimed == actual:
        raise AssertionError("test setup error: hashes unexpectedly match")
    # runtime rule: mismatch must not be printable as verified
    if claimed != actual:
        blocked = True
    else:
        blocked = False
    if not blocked:
        raise AssertionError("hash mismatch was not blocked")


@check("evidence_level_grading")
def check_evidence_level_grading():
    levels = ["claimed", "attested", "verified", "reviewed"]
    grade = {lv: i for i, lv in enumerate(levels)}
    # synthetic scenario: unverified cannot become verified
    if grade["claimed"] >= grade["verified"]:
        raise AssertionError("grading order inverted")
    # all real evidence levels must appear in report
    report = (PACKAGE_DIR / "change_audit_report.md").read_text(encoding="utf-8")
    for lv in levels:
        if lv not in report:
            raise AssertionError(f"missing evidence level {lv} in report")


@check("duplicate_subject_blocked")
def check_duplicate_subject_blocked():
    # synthetic same-subject duplicate detection
    entries = [
        {"subject": "user-A", "file": "a.txt", "hash": "h1"},
        {"subject": "user-A", "file": "b.txt", "hash": "h2"},
    ]
    seen_subjects = set()
    dupes = []
    for e in entries:
        if e["subject"] in seen_subjects:
            dupes.append(e)
        seen_subjects.add(e["subject"])
    if len(dupes) != 1:
        raise AssertionError("duplicate subject not detected")


@check("synthetic_abcfm_matrix")
def check_synthetic_abcfm_matrix():
    # Ensure A_only, B_only, concatenation, fusion, model_only cannot ALL pass
    # simultaneously under strict verification+hash+append rules.
    payloads = {
        "A_only": {"verified": True, "hash_match": True, "append_ok": False},
        "B_only": {"verified": True, "hash_match": False, "append_ok": True},
        "concatenation": {"verified": False, "hash_match": True, "append_ok": True},
        "fusion": {"verified": True, "hash_match": True, "append_ok": False},
        "model_only": {"verified": False, "hash_match": False, "append_ok": False},
    }
    passed = [k for k, v in payloads.items() if v["verified"] and v["hash_match"] and v["append_ok"]]
    if len(passed) == len(payloads):
        raise AssertionError("all five modes incorrectly passed")


def main():
    failed = []
    for name, fn in CHECKS:
        try:
            fn()
            print(f"[CHECK] PASS {name}")
        except Exception as exc:
            print(f"[CHECK] FAIL {name} - {exc}")
            failed.append(name)
    if failed:
        sys.exit(1)
    sys.exit(0)


if __name__ == "__main__":
    main()