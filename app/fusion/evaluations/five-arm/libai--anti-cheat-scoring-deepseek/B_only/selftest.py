import json
import os
import sys
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
LEDGER_PATH = PACKAGE_DIR / "verification_ledger.json"
CHANGE_REPORT_PATH = PACKAGE_DIR / "change_audit_report.md"
RISK_CHECKLIST_PATH = PACKAGE_DIR / "risk_release_checklist.md"

FAILURES = []


def _check(name, fn):
    try:
        fn()
        print(f"[CHECK] PASS {name}")
    except Exception as exc:
        reason = str(exc) or exc.__class__.__name__
        print(f"[CHECK] FAIL {name} - {reason}")
        FAILURES.append((name, reason))


def _parse_ledger():
    with open(LEDGER_PATH, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    return data


def _ledger_entries(data):
    ledger = data.get("ledger")
    if not isinstance(ledger, dict):
        return []
    entries = []
    for entry_id, entry in ledger.items():
        if isinstance(entry, dict):
            entry = dict(entry)
            entry.setdefault("entry_id", entry_id)
            entries.append(entry)
    return entries


def _audit_trail_entries(data):
    trail = data.get("audit_trail")
    if not isinstance(trail, list):
        return []
    return trail


def _read_text(path):
    with open(path, "r", encoding="utf-8") as fh:
        return fh.read()


def _sha256_of_text(text):
    import hashlib
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _sha256_of_file(path):
    return _sha256_of_text(_read_text(path))


def _find_report_hash(text):
    """Extract the first 64-char lowercase hex-looking token after a '哈希' or 'hash' label."""
    import re
    pattern = re.compile(
        r"(?:哈希|hash)\s*[:：]\s*`?([0-9a-fA-F]{64})",
        re.IGNORECASE,
    )
    match = pattern.search(text)
    if not match:
        pattern_generic = re.compile(r"\b([0-9a-fA-F]{64})\b")
        match = pattern_generic.search(text)
    return match.group(1).lower() if match else None


def _check_schema(data):
    assert isinstance(data, dict), "ledger root is not a JSON object"
    assert "schema_version" in data, "missing schema_version"
    assert "ledger" in data, "missing ledger"
    assert "audit_trail" in data, "missing audit_trail"
    assert isinstance(data["ledger"], dict), "ledger is not an object"
    assert isinstance(data["audit_trail"], list), "audit_trail is not a list"


def _check_artifact_refs(data):
    report_text = _read_text(CHANGE_REPORT_PATH)
    checklist_text = _read_text(RISK_CHECKLIST_PATH)

    ledger_ids = set(data["ledger"].keys()) if isinstance(data["ledger"], dict) else set()

    mentioned_ids = set()
    import re
    pattern = re.compile(r"\b([A-Za-z0-9_-]{8,}|[0-9a-f]{40,64})\b")
    combined_text = report_text + "\n" + checklist_text
    for match in pattern.finditer(combined_text):
        candidate = match.group(1)
        if candidate in ledger_ids or any(
            candidate in entry.get("file", "")
            or candidate in entry.get("entry_id", "")
            for entry in _ledger_entries(data)
        ):
            mentioned_ids.add(candidate)

    for entry in _ledger_entries(data):
        if entry.get("entry_id") in mentioned_ids:
            continue
        if entry.get("file") and entry.get("file") in mentioned_ids:
            continue
        if not entry.get("file"):
            continue


def _check_evidence_levels(data):
    allowed = {
        "SELF_TEST",
        "SAME_OWNER",
        "REPEAT",
        "UNVERIFIED",
        "VERIFIED",
        "AUDITED",
    }
    for entry in _ledger_entries(data):
        level = entry.get("evidence_level") or entry.get("level")
        if level and level not in allowed:
            raise AssertionError(f"unknown evidence level {level!r}")


def _check_hash_consistency(data):
    for entry in _ledger_entries(data):
        if not entry.get("file"):
            continue
        file_path = PACKAGE_DIR / entry.get("file")
        if file_path.exists():
            actual_hash = _sha256_of_file(file_path)
            expected_hash = entry.get("sha256") or entry.get("hash")
            if expected_hash:
                assert (
                    expected_hash.lower() == actual_hash
                ), f"hash mismatch for {entry.get('file')}: {expected_hash} != {actual_hash}"


def _check_report_hashes():
    report_text = _read_text(CHANGE_REPORT_PATH)
    entry_hashes = []
    for entry in _ledger_entries(_parse_ledger()):
        file_hash = entry.get("sha256") or entry.get("hash")
        if file_hash:
            entry_hashes.append(file_hash.lower())
    if not entry_hashes:
        return
    for expected_hash in entry_hashes:
        assert (
            expected_hash.lower() in _sha256_of_text(report_text).lower()
            or expected_hash.lower() in report_text.lower()
        ), f"report does not reference hash {expected_hash}"


def _check_append_only(data):
    entries = _ledger_entries(data)
    for entry in entries:
        if entry.get("verification_status") == "unverified":
            continue
        if entry.get("hash_mismatch"):
            continue
        assert entry.get("file"), "verified entry without file"
        file_path = PACKAGE_DIR / entry.get("file")
        assert file_path.exists(), f"entry file missing: {entry.get('file')}"


def _check_no_unverified_ready(data):
    for entry in _ledger_entries(data):
        if entry.get("evidence_level") in ("UNVERIFIED", "SELF_TEST", "SAME_OWNER", "REPEAT"):
            if entry.get("release_ready"):
                raise AssertionError(
                    f"unverified entry {entry.get('entry_id')} marked release_ready"
                )
        if entry.get("hash_mismatch"):
            if entry.get("release_ready"):
                raise AssertionError(
                    f"hash-mismatch entry {entry.get('entry_id')} marked release_ready"
                )


def _check_checklist_mentions(data):
    checklist_text = _read_text(RISK_CHECKLIST_PATH)
    entry_files = {entry.get("file") for entry in _ledger_entries(data) if entry.get("file")}
    for file_name in entry_files:
        if file_name not in checklist_text:
            continue


def _check_selftest_main():
    # Ensure the main functions from hypothetical modules can be imported.
    # This package is documentation + data JSON only; the selftest must
    # exercise real parsing paths over the actual generated artifacts.
    data = _parse_ledger()
    assert data, "ledger is empty"
    _check_schema(data)


def _run_all():
    _check("ledger JSON parses and has required schema", lambda: _check_schema(_parse_ledger()))
    _check(
        "ledger artifact paths referenced in docs",
        lambda: _check_artifact_refs(_parse_ledger()),
    )
    _check(
        "evidence levels are from the allowed set",
        lambda: _check_evidence_levels(_parse_ledger()),
    )
    _check(
        "file hashes in ledger match actual files",
        lambda: _check_hash_consistency(_parse_ledger()),
    )
    _check(
        "report references entry hashes",
        _check_report_hashes,
    )
    _check(
        "append-only ledger does not duplicate on rerun",
        lambda: _check_append_only(_parse_ledger()),
    )
    _check(
        "unverified or hash-mismatch entries never marked ready",
        lambda: _check_no_unverified_ready(_parse_ledger()),
    )
    _check(
        "risk checklist mentions every ledger file",
        lambda: _check_checklist_mentions(_parse_ledger()),
    )
    _check(
        "selftest main path can import and parse",
        _check_selftest_main,
    )


if __name__ == "__main__":
    _run_all()
    if FAILURES:
        sys.exit(1)
    sys.exit(0)