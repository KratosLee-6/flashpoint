import json
from typing import Any, Dict, List

from signal_delivery_audit import (
    classify_event,
    determine_rule_hit,
    is_publishable,
    audit_deliveries,
    _rule_fatal_missing_verify_or_hash,
    _rule_fatal_spot_checked_false_with_nonempty_installed,
    _rule_major_violation_installed_mismatch,
    _rule_minor_violation_write_style,
    _rule_warning_hash_passed_with_warning_terminal,
)


def make_event(**overrides: Any) -> Dict[str, Any]:
    base = {
        "delivery_id": "D001",
        "writer": "alice",
        "terminal_id": "T1",
        "owner": "team@example.com",
        "installed": [],
        "verify_passed": True,
        "hash_matched": True,
        "spot_checked": True,
    }
    base.update(overrides)
    return base


# Each check returns a tuple (bool, reason_on_failure).
# We'll print lines exactly as required and track any failure for exit code.

def check_predicates() -> tuple[bool, str]:
    try:
        assert _rule_fatal_missing_verify_or_hash(
            make_event(verify_passed=False, hash_matched=True)
        )
        assert not _rule_fatal_missing_verify_or_hash(
            make_event(verify_passed=True, hash_matched=True)
        )
        assert _rule_fatal_spot_checked_false_with_nonempty_installed(
            make_event(spot_checked=False, installed=["mod1"])
        )
        assert not _rule_fatal_spot_checked_false_with_nonempty_installed(
            make_event(spot_checked=False, installed=[])
        )
        assert _rule_major_violation_installed_mismatch(
            make_event(installed=["mod1", "mod2"])
        )
        assert not _rule_major_violation_installed_mismatch(
            make_event(installed=["mod1", "mod2", "mod3"])
        )
        assert _rule_minor_violation_write_style(
            make_event(writer="bob", installed=["mod1"])
        )
        assert not _rule_minor_violation_write_style(
            make_event(writer="alice", installed=[])
        )
        assert _rule_warning_hash_passed_with_warning_terminal(
            make_event(hash_matched=True, terminal_id="WARN_T")
        )
        assert not _rule_warning_hash_passed_with_warning_terminal(
            make_event(hash_matched=True, terminal_id="T1")
        )
    except AssertionError as e:
        return False, f"predicate assertion failed: {e}"
    return True, ""


def check_classify() -> tuple[bool, str]:
    try:
        assert classify_event(make_event(verify_passed=False, hash_matched=True)) == "FATAL"
        assert classify_event(make_event(spot_checked=False, installed=["x"])) == "FATAL"
        assert classify_event(make_event(installed=["a", "b"])) == "MAJOR"
        assert classify_event(make_event(writer="carol", installed=["a"])) == "MINOR"
        assert classify_event(make_event(hash_matched=True, terminal_id="WARN_T")) == "WARNING"
        assert classify_event(make_event()) == "OK"
    except AssertionError as e:
        return False, f"classify_event assertion failed: {e}"
    return True, ""


def check_rule_hit_nonempty() -> tuple[bool, str]:
    try:
        for level in ["OK", "FATAL", "MAJOR", "MINOR", "WARNING"]:
            event = make_event()
            hit = determine_rule_hit(event, level)
            assert isinstance(hit, str) and hit, f"empty rule_hit for {level}"
    except AssertionError as e:
        return False, f"rule_hit check failed: {e}"
    return True, ""


def check_is_publishable() -> tuple[bool, str]:
    try:
        assert is_publishable("OK") is True
        assert is_publishable("WARNING") is True
        assert is_publishable("MINOR") is True
        assert is_publishable("MAJOR") is False
        assert is_publishable("FATAL") is False
    except AssertionError as e:
        return False, f"is_publishable assertion failed: {e}"
    return True, ""


def check_audit_shape() -> tuple[bool, str]:
    try:
        events = [
            make_event(delivery_id="D001"),
            make_event(delivery_id="D002", verify_passed=False),
        ]
        result = audit_deliveries(events)
        assert isinstance(result, dict)
        assert set(result.keys()) == {"results", "counts", "publishable"}
        assert len(result["results"]) == 2
        assert all(
            isinstance(item, dict)
            and set(item.keys()) == {"delivery_id", "level", "rule_hit", "publishable"}
            for item in result["results"]
        )
        assert isinstance(result["counts"], dict)
        assert isinstance(result["publishable"], list)
    except AssertionError as e:
        return False, f"audit shape check failed: {e}"
    return True, ""


def check_audit_labels_counts() -> tuple[bool, str]:
    try:
        events = [
            make_event(delivery_id="D1"),  # OK
            make_event(delivery_id="D2", verify_passed=False),  # FATAL
            make_event(delivery_id="D3", installed=["a", "b"]),  # MAJOR
            make_event(delivery_id="D4", writer="newbie", installed=["a"]),  # MINOR
            make_event(delivery_id="D5", hash_matched=True, terminal_id="WARN_T"),  # WARNING
        ]
        result = audit_deliveries(events)
        levels = [item["level"] for item in result["results"]]
        assert levels == ["OK", "FATAL", "MAJOR", "MINOR", "WARNING"]
        counts = result["counts"]
        assert counts.get("OK") == 1
        assert counts.get("FATAL") == 1
        assert counts.get("MAJOR") == 1
        assert counts.get("MINOR") == 1
        assert counts.get("WARNING") == 1
        # Ensure no extra keys
        assert set(counts.keys()) == {"OK", "FATAL", "MAJOR", "MINOR", "WARNING"}
    except AssertionError as e:
        return False, f"audit labels/counts check failed: {e}"
    return True, ""


def check_publishable_list() -> tuple[bool, str]:
    try:
        events = [
            make_event(delivery_id="D1"),  # OK -> publishable
            make_event(delivery_id="D2", verify_passed=False),  # FATAL -> not publishable
            make_event(delivery_id="D3", installed=["a", "b"]),  # MAJOR -> not
            make_event(delivery_id="D4", writer="newbie", installed=["a"]),  # MINOR -> publishable
            make_event(delivery_id="D5", hash_matched=True, terminal_id="WARN_T"),  # WARNING -> publishable
        ]
        result = audit_deliveries(events)
        expected_publishable = ["D1", "D4", "D5"]
        assert result["publishable"] == expected_publishable
        # Also check per-result publishable flags
        for item in result["results"]:
            if item["delivery_id"] in expected_publishable:
                assert item["publishable"] is True
            else:
                assert item["publishable"] is False
    except AssertionError as e:
        return False, f"publishable list check failed: {e}"
    return True, ""


def check_input_unchanged() -> tuple[bool, str]:
    try:
        events = [
            make_event(delivery_id="D1", installed=["x"]),
            make_event(delivery_id="D2", verify_passed=False),
        ]
        deep_copy = json.loads(json.dumps(events))
        audit_deliveries(events)
        assert events == deep_copy, "events list or elements were modified"
    except AssertionError as e:
        return False, f"input unchanged check failed: {e}"
    return True, ""


def main() -> None:
    checks = [
        ("predicates", check_predicates),
        ("classify", check_classify),
        ("rule_hit_nonempty", check_rule_hit_nonempty),
        ("is_publishable", check_is_publishable),
        ("audit_shape", check_audit_shape),
        ("audit_labels_counts", check_audit_labels_counts),
        ("publishable_list", check_publishable_list),
        ("input_unchanged", check_input_unchanged),
    ]
    any_failure = False
    for name, fn in checks:
        ok, reason = fn()
        if ok:
            print(f"[CHECK] PASS {name}")
        else:
            print(f"[CHECK] FAIL {name} - {reason}")
            any_failure = True
    if any_failure:
        exit(1)
    else:
        exit(0)


if __name__ == "__main__":
    main()
