import json
import sys
from install_consent_gate import gate_install_requests


# Synthetic data: eight requests covering all rules from the evidence
requests = [
    # 1. Critical scan -> DENIED, no_override True, auto_yes cannot bypass
    {
        "req_id": "R1",
        "plugin": "p1",
        "scan_critical": ["remote_code_exec"],
        "auto_yes": True,
        "has_tty": True,
        "consented_before": False,
        "consented_hash": "",
        "current_hash": "h1"
    },
    # 2. No critical, auto_yes True -> OK
    {
        "req_id": "R2",
        "plugin": "p2",
        "scan_critical": [],
        "auto_yes": True,
        "has_tty": False,
        "consented_before": False,
        "consented_hash": "",
        "current_hash": "h2"
    },
    # 3. No critical, auto_yes False, TTY True, no consent -> WAITING_USER
    {
        "req_id": "R3",
        "plugin": "p3",
        "scan_critical": [],
        "auto_yes": False,
        "has_tty": True,
        "consented_before": False,
        "consented_hash": "",
        "current_hash": "h3"
    },
    # 4. No critical, auto_yes False, TTY True, consented_before True, hash matches -> OK
    {
        "req_id": "R4",
        "plugin": "p4",
        "scan_critical": [],
        "auto_yes": False,
        "has_tty": True,
        "consented_before": True,
        "consented_hash": "h4",
        "current_hash": "h4"
    },
    # 5. No critical, auto_yes False, TTY True, consented_before True, hash mismatch -> WAITING_USER
    {
        "req_id": "R5",
        "plugin": "p5",
        "scan_critical": [],
        "auto_yes": False,
        "has_tty": True,
        "consented_before": True,
        "consented_hash": "old",
        "current_hash": "new"
    },
    # 6. No critical, auto_yes False, TTY False -> DENIED (no TTY, default deny)
    {
        "req_id": "R6",
        "plugin": "p6",
        "scan_critical": [],
        "auto_yes": False,
        "has_tty": False,
        "consented_before": False,
        "consented_hash": "",
        "current_hash": "h6"
    },
    # 7. No critical, auto_yes False, TTY False, consented_before True, hash matches -> Still DENIED because no TTY
    {
        "req_id": "R7",
        "plugin": "p7",
        "scan_critical": [],
        "auto_yes": False,
        "has_tty": False,
        "consented_before": True,
        "consented_hash": "h7",
        "current_hash": "h7"
    },
    # 8. No critical, auto_yes False, TTY True, consented_before False -> WAITING_USER
    {
        "req_id": "R8",
        "plugin": "p8",
        "scan_critical": [],
        "auto_yes": False,
        "has_tty": True,
        "consented_before": False,
        "consented_hash": "",
        "current_hash": "h8"
    },
]


def check_result(result, expected_status, expected_override=None, expected_installable=False):
    """
    Verify a single result entry.
    """
    req_id = result.get("req_id")
    if not isinstance(req_id, str) or req_id == "":
        return False, "req_id missing or empty"
    if result.get("status") != expected_status:
        return False, f"req {req_id}: expected status {expected_status}, got {result.get('status')}"
    reason = result.get("reason", "")
    if not isinstance(reason, str) or reason == "":
        return False, f"req {req_id}: reason missing or empty"
    if expected_override is not None:
        # The boolean flag field name is "no_override" (from evidence: DENIED sets no_override True)
        flag = result.get("no_override")
        if flag != expected_override:
            return False, f"req {req_id}: expected no_override={expected_override}, got {flag}"
    return True, ""


def main():
    # We must not modify the input. Keep a deep copy for comparison.
    original_requests = json.loads(json.dumps(requests))

    try:
        output = gate_install_requests(requests)
    except Exception as e:
        print(f"[CHECK] FAIL gate_call - exception: {e}")
        sys.exit(1)

    print("[CHECK] PASS gate_call")

    # Verify input unchanged
    if requests != original_requests:
        print("[CHECK] FAIL input_unchanged - input list was modified")
        sys.exit(1)
    print("[CHECK] PASS input_unchanged")

    # Verify schema shape
    if not isinstance(output, dict):
        print("[CHECK] FAIL schema_shape - output is not a dict")
        sys.exit(1)
    if "results" not in output or not isinstance(output["results"], list):
        print("[CHECK] FAIL schema_shape - results missing or not a list")
        sys.exit(1)
    if "counts" not in output or not isinstance(output["counts"], dict):
        print("[CHECK] FAIL schema_shape - counts missing or not a dict")
        sys.exit(1)
    if "installable" not in output or not isinstance(output["installable"], list):
        print("[CHECK] FAIL schema_shape - installable missing or not a list")
        sys.exit(1)
    if len(output["results"]) != len(requests):
        print(f"[CHECK] FAIL schema_shape - expected {len(requests)} results, got {len(output['results'])}")
        sys.exit(1)
    print("[CHECK] PASS schema_shape")

    results = output["results"]
    counts = output["counts"]
    installable = output["installable"]

    # Define expected statuses and details for each request (based on evidence)
    expected = [
        ("DENIED", True, False),   # critical, auto_yes doesn't bypass
        ("OK", None, True),        # no critical, auto_yes -> OK
        ("WAITING_USER", None, False),
        ("OK", None, True),
        ("WAITING_USER", None, False),
        ("DENIED", None, False),   # no TTY, default deny
        ("DENIED", None, False),   # no TTY even with consent
        ("WAITING_USER", None, False),
    ]

    for i, (res, (exp_status, exp_override, exp_install)) in enumerate(zip(results, expected)):
        ok, msg = check_result(res, exp_status, exp_override)
        if not ok:
            print(f"[CHECK] FAIL result_{i+1} - {msg}")
            sys.exit(1)
        print(f"[CHECK] PASS result_{i+1}")

    # Check counts
    # Count expected statuses
    expected_counts = {"DENIED": 3, "OK": 2, "WAITING_USER": 3}
    for status, cnt in expected_counts.items():
        if counts.get(status, 0) != cnt:
            print(f"[CHECK] FAIL counts_exact - status {status}: expected {cnt}, got {counts.get(status, 0)}")
            sys.exit(1)
    print("[CHECK] PASS counts_exact")

    # Check installable list: only requests expected to be installable (OK status)
    expected_installable = ["R2", "R4"]
    if installable != expected_installable:
        print(f"[CHECK] FAIL installable_exact - expected {expected_installable}, got {installable}")
        sys.exit(1)
    print("[CHECK] PASS installable_exact")

    # Additional specific rule checks (already covered but explicit)
    # Critical immunity
    if results[0]["status"] != "DENIED" or results[0].get("no_override") is not True:
        print("[CHECK] FAIL critical_immunity - critical scan did not result in DENIED with no_override True")
        sys.exit(1)
    print("[CHECK] PASS critical_immunity")

    # Unattended rule: R6 and R7 denied due to no TTY
    if results[5]["status"] != "DENIED" or results[6]["status"] != "DENIED":
        print("[CHECK] FAIL unattended_rule - no TTY did not deny")
        sys.exit(1)
    print("[CHECK] PASS unattended_rule")

    # Prior consent rule: R4 OK (hash match), R5 WAITING_USER (hash mismatch)
    if results[3]["status"] != "OK" or results[4]["status"] != "WAITING_USER":
        print("[CHECK] FAIL prior_consent_rule - consent hash validation failed")
        sys.exit(1)
    print("[CHECK] PASS prior_consent_rule")

    print("[CHECK] PASS all")
    sys.exit(0)


if __name__ == "__main__":
    main()
