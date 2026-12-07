import json
import sys
from typing import Any, Dict, List

import install_consent_gate as gate


def _make_request(
    req_id: str,
    plugin: str,
    scan_critical: List[str],
    auto_yes: bool,
    has_tty: bool,
    consented_before: bool,
    consented_hash: str,
    current_hash: str,
) -> Dict[str, Any]:
    return {
        "req_id": req_id,
        "plugin": plugin,
        "scan_critical": scan_critical,
        "auto_yes": auto_yes,
        "has_tty": has_tty,
        "consented_before": consented_before,
        "consented_hash": consented_hash,
        "current_hash": current_hash,
    }


def check_critical_immunity():
    # critical scan must deny even with auto_yes and has_tty
    req = _make_request(
        req_id="req1",
        plugin="p1",
        scan_critical=["SQL injection"],
        auto_yes=True,
        has_tty=True,
        consented_before=False,
        consented_hash="",
        current_hash="h1",
    )
    res = gate._evaluate_request(req)
    return res["status"] == "DENIED" and res["no_override"] is True


def check_previous_consent_hash_mismatch():
    # consented_before True but hash changed -> not valid
    valid = gate._previous_consent_valid(True, "old", "new")
    return valid is False


def check_previous_consent_hash_match():
    # consented_before True and hash match -> valid
    valid = gate._previous_consent_valid(True, "same", "same")
    return valid is True


def check_unattended_no_tty_default_deny():
    # no critical, no TTY, not auto_yes -> deny
    req = _make_request(
        req_id="req2",
        plugin="p2",
        scan_critical=[],
        auto_yes=False,
        has_tty=False,
        consented_before=False,
        consented_hash="",
        current_hash="h2",
    )
    res = gate._evaluate_request(req)
    return res["status"] == "DENIED" and "no TTY" in res["reason"]


def check_unattended_auto_yes_ok():
    # no critical, no TTY, but auto_yes -> OK
    req = _make_request(
        req_id="req3",
        plugin="p3",
        scan_critical=[],
        auto_yes=True,
        has_tty=False,
        consented_before=False,
        consented_hash="",
        current_hash="h3",
    )
    res = gate._evaluate_request(req)
    return res["status"] == "OK"


def check_tty_consented_hash_match():
    # TTY, no critical, consented_before True, hash match -> OK
    req = _make_request(
        req_id="req4",
        plugin="p4",
        scan_critical=[],
        auto_yes=False,
        has_tty=True,
        consented_before=True,
        consented_hash="hash4",
        current_hash="hash4",
    )
    res = gate._evaluate_request(req)
    return res["status"] == "OK"


def check_tty_not_consented():
    # TTY, no critical, no consent -> WAITING_USER
    req = _make_request(
        req_id="req5",
        plugin="p5",
        scan_critical=[],
        auto_yes=False,
        has_tty=True,
        consented_before=False,
        consented_hash="",
        current_hash="h5",
    )
    res = gate._evaluate_request(req)
    return res["status"] == "WAITING_USER"


def check_full_pipeline_counts_and_installable():
    # Build the 8 fixed requests from the problem statement (we choose typical ones)
    requests = [
        _make_request("1", "safe1", [], False, True, False, "", "hash1"),  # TTY, no consent -> WAITING_USER
        _make_request("2", "critical1", ["XSS"], False, True, False, "", "hash2"),  # critical -> DENIED
        _make_request("3", "safe2", [], True, False, False, "", "hash3"),  # auto_yes no TTY -> OK
        _make_request("4", "safe3", [], False, False, False, "", "hash4"),  # no TTY, no auto -> DENIED
        _make_request("5", "consented1", [], False, True, True, "samehash", "samehash"),  # consent match -> OK
        _make_request("6", "consented2", [], False, True, True, "oldhash", "newhash"),  # consent mismatch -> WAITING_USER? Let's see: has TTY, no critical, not auto, previous consent invalid => WAITING_USER
        _make_request("7", "critical2", ["RCE"], True, True, False, "", "hash7"),  # critical with auto -> DENIED
        _make_request("8", "safe4", [], True, True, False, "", "hash8"),  # auto_yes with TTY -> OK
    ]
    result = gate.gate_install_requests(requests)
    # expected counts
    expected_counts = {"DENIED": 3, "WAITING_USER": 2, "OK": 3}
    counts = result.get("counts")
    if counts != expected_counts:
        return False
    # expected installable: OK statuses in order
    expected_installable = ["3", "5", "8"]
    installable = result.get("installable")
    if installable != expected_installable:
        return False
    # check each result has valid status and non-empty reason, and flag field?
    results = result.get("results")
    if len(results) != 8:
        return False
    for r in results:
        status = r.get("status")
        if status not in ["DENIED", "WAITING_USER", "OK"]:
            return False
        reason = r.get("reason")
        if not isinstance(reason, str) or not reason:
            return False
        # no_override exists only for DENIED?
        if status == "DENIED":
            if "no_override" not in r:
                return False
    return True


def main():
    checks = [
        ("critical_immunity", check_critical_immunity),
        ("previous_consent_hash_mismatch", check_previous_consent_hash_mismatch),
        ("previous_consent_hash_match", check_previous_consent_hash_match),
        ("unattended_no_tty_default_deny", check_unattended_no_tty_default_deny),
        ("unattended_auto_yes_ok", check_unattended_auto_yes_ok),
        ("tty_consented_hash_match", check_tty_consented_hash_match),
        ("tty_not_consented", check_tty_not_consented),
        ("full_pipeline_counts_and_installable", check_full_pipeline_counts_and_installable),
        ("input_unchanged", check_input_unchanged),
    ]
    all_passed = True
    for name, fn in checks:
        try:
            passed = fn()
        except Exception as e:
            passed = False
            reason = f"exception: {e}"
            print(f"[CHECK] FAIL {name} - {reason}")
            all_passed = False
            continue
        if passed:
            print(f"[CHECK] PASS {name}")
        else:
            print(f"[CHECK] FAIL {name} - check returned false")
            all_passed = False
    if all_passed:
        sys.exit(0)
    else:
        sys.exit(1)


def check_input_unchanged():
    requests = [
        _make_request("1", "safe", [], True, True, True, "a", "a"),
        _make_request("2", "crit", ["bad"], True, True, False, "", "b"),
    ]
    original = json.loads(json.dumps(requests))  # deep copy
    gate.gate_install_requests(requests)
    return requests == original


if __name__ == "__main__":
    main()
