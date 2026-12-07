import sys
import json
import pprint

import install_consent_gate as gate


def check_schema_and_statuses():
    requests = [
        {
            "req_id": "r1",
            "plugin": "p1",
            "scan_critical": [],
            "auto_yes": False,
            "has_tty": True,
            "consented_before": False,
            "consented_hash": None,
            "current_hash": "hash1",
        },
        {
            "req_id": "r2",
            "plugin": "p2",
            "scan_critical": ["buf"],
            "auto_yes": False,
            "has_tty": True,
            "consented_before": False,
            "consented_hash": None,
            "current_hash": "hash2",
        },
        {
            "req_id": "r3",
            "plugin": "p3",
            "scan_critical": [],
            "auto_yes": True,
            "has_tty": False,
            "consented_before": False,
            "consented_hash": None,
            "current_hash": "hash3",
        },
        {
            "req_id": "r4",
            "plugin": "p4",
            "scan_critical": [],
            "auto_yes": False,
            "has_tty": False,
            "consented_before": False,
            "consented_hash": None,
            "current_hash": "hash4",
        },
        {
            "req_id": "r5",
            "plugin": "p5",
            "scan_critical": [],
            "auto_yes": False,
            "has_tty": True,
            "consented_before": True,
            "consented_hash": "hash5",
            "current_hash": "hash5",
        },
        {
            "req_id": "r6",
            "plugin": "p6",
            "scan_critical": [],
            "auto_yes": False,
            "has_tty": True,
            "consented_before": True,
            "consented_hash": "old",
            "current_hash": "new",
        },
        {
            "req_id": "r7",
            "plugin": "p7",
            "scan_critical": ["code"],
            "auto_yes": True,
            "has_tty": True,
            "consented_before": False,
            "consented_hash": None,
            "current_hash": "hash7",
        },
        {
            "req_id": "r8",
            "plugin": "p8",
            "scan_critical": [],
            "auto_yes": False,
            "has_tty": True,
            "consented_before": False,
            "consented_hash": None,
            "current_hash": "hash8",
        },
    ]

    result = gate.gate_install_requests(requests)

    # Check top-level schema
    if not isinstance(result, dict):
        return False, "result is not dict"
    if "results" not in result or "counts" not in result or "installable" not in result:
        return False, "missing top-level keys"

    # Check results length
    results = result["results"]
    if len(results) != 8:
        return False, f"expected 8 results, got {len(results)}"

    # Check each result has req_id, status, reason, and no_override flag
    for res in results:
        for field in ("req_id", "status", "reason", "no_override"):
            if field not in res:
                return False, f"missing field {field} in result: {res}"
        if not isinstance(res["reason"], str) or not res["reason"]:
            return False, f"empty or non-string reason in {res}"

    # Verify each req_id appears exactly once and in order
    expected_ids = ["r1", "r2", "r3", "r4", "r5", "r6", "r7", "r8"]
    actual_ids = [res["req_id"] for res in results]
    if actual_ids != expected_ids:
        return False, f"req_id order mismatch: {actual_ids}"

    return True, ""


def check_input_unchanged():
    requests = [
        {
            "req_id": "r1",
            "plugin": "p1",
            "scan_critical": [],
            "auto_yes": False,
            "has_tty": True,
            "consented_before": False,
            "consented_hash": None,
            "current_hash": "hash1",
        }
    ]

    import copy
    original = copy.deepcopy(requests)

    gate.gate_install_requests(requests)

    if requests != original:
        return False, "input list was modified"
    return True, ""


def check_no_override_and_installable():
    requests = [
        {
            "req_id": "r1",
            "plugin": "p1",
            "scan_critical": [],
            "auto_yes": True,
            "has_tty": False,
            "consented_before": False,
            "consented_hash": None,
            "current_hash": "hash1",
        },
        {
            "req_id": "r2",
            "plugin": "p2",
            "scan_critical": ["buf"],
            "auto_yes": True,
            "has_tty": True,
            "consented_before": False,
            "consented_hash": None,
            "current_hash": "hash2",
        },
    ]

    result = gate.gate_install_requests(requests)
    results = result["results"]

    # r1 should be OK (auto_yes, no critical, no, no TTY but auto_yes)
    # r2 should be DENIED with no_override True
    r1 = results[0]
    r2 = results[1]

    if r1["status"] != "OK":
        return False, f"r1 expected OK, got {r1['status']}"
    if r2["status"] != "DENIED":
        return False, f"r2 expected DENIED, got {r2['status']}"
    if not r2["no_override"]:
        return False, "r2 should have no_override=True"
    if "installable" not in result or result["installable"] != ["p1"]:
        return False, f"installable list wrong: {result.get('installable')}"

    return True, ""


def main():
    checks = [
        ("schema_and_statuses", check_schema_and_statuses),
        ("input_unchanged", check_input_unchanged),
        ("no_override_and_installable", check_no_override_and_installable),
    ]

    all_passed = True
    for name, func in checks:
        try:
            passed, reason = func()
            if passed:
                print(f"[CHECK] PASS {name}")
            else:
                print(f"[CHECK] FAIL {name} - {reason}")
                all_passed = False
        except Exception as e:
            print(f"[CHECK] FAIL {name} - exception: {e}")
            all_passed = False

    sys.exit(0 if all_passed else 1)


if __name__ == "__main__":
    main()
