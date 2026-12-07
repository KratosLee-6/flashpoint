"""Self-test for install_consent_gate package."""

import json
import sys
from install_consent_gate import gate_install_requests


def check(name, condition, reason=""):
    if condition:
        print(f"[CHECK] PASS {name}")
    else:
        print(f"[CHECK] FAIL {name} - {reason}")
        sys.exit(1)


def main():
    # Synthetic input: 8 requests covering various scenarios.
    requests = [
        {
            "req_id": "r1",
            "plugin": "plugin_a",
            "scan_critical": [],
            "auto_yes": False,
            "has_tty": True,
            "consented_before": False,
            "consented_hash": "",
            "current_hash": "abc123",
        },
        {
            "req_id": "r2",
            "plugin": "plugin_b",
            "scan_critical": ["critical1"],
            "auto_yes": False,
            "has_tty": False,
            "consented_before": False,
            "consented_hash": "",
            "current_hash": "def456",
        },
        {
            "req_id": "r3",
            "plugin": "plugin_c",
            "scan_critical": [],
            "auto_yes": True,
            "has_tty": False,
            "consented_before": False,
            "consented_hash": "",
            "current_hash": "ghi789",
        },
        {
            "req_id": "r4",
            "plugin": "plugin_d",
            "scan_critical": [],
            "auto_yes": False,
            "has_tty": True,
            "consented_before": True,
            "consented_hash": "hash_d",
            "current_hash": "hash_d",
        },
        {
            "req_id": "r5",
            "plugin": "plugin_e",
            "scan_critical": [],
            "auto_yes": False,
            "has_tty": True,
            "consented_before": True,
            "consented_hash": "hash_e",
            "current_hash": "hash_e_changed",
        },
        {
            "req_id": "r6",
            "plugin": "plugin_f",
            "scan_critical": ["critical2"],
            "auto_yes": True,
            "has_tty": False,
            "consented_before": False,
            "consented_hash": "",
            "current_hash": "jkl012",
        },
        {
            "req_id": "r7",
            "plugin": "plugin_g",
            "scan_critical": [],
            "auto_yes": False,
            "has_tty": False,
            "consented_before": False,
            "consented_hash": "",
            "current_hash": "mno345",
        },
        {
            "req_id": "r8",
            "plugin": "plugin_h",
            "scan_critical": [],
            "auto_yes": True,
            "has_tty": True,
            "consented_before": False,
            "consented_hash": "",
            "current_hash": "pqr678",
        },
    ]

    # Deep copy to verify input is not mutated.
    original_requests = json.loads(json.dumps(requests))

    # Call the function under test.
    try:
        result = gate_install_requests(requests)
    except Exception as e:
        print(f"[CHECK] FAIL call_gate_install_requests - Exception: {e}")
        return 1

    # Check output shape: dict with keys 'results', 'counts', 'installable' and maybe boolean flag.
    check("output_type", isinstance(result, dict), "result must be a dict")
    check("has_results", "results" in result, "result missing 'results'")
    check("has_counts", "counts" in result, "result missing 'counts'")
    check("has_installable", "installable" in result, "result missing 'installable'")

    results = result.get("results", [])
    counts = result.get("counts", {})
    installable = result.get("installable", [])

    # Check results list length matches input.
    check("results_length", isinstance(results, list) and len(results) == len(requests),
          "results length mismatch")

    # Check each result has req_id, status, reason, and a boolean flag field.
    # We don't know the flag field name, but we can look for any key with boolean value.
    valid_statuses = set()  # We'll collect statuses.
    for res in results:
        check(
            f"result_{res.get('req_id', 'unknown')}_shape",
            isinstance(res, dict) and "req_id" in res and "status" in res and "reason" in res,
            f"missing keys in result: {res}",
        )
        # reason must be non-empty string.
        if "reason" in res:
            check(
                f"result_{res.get('req_id', 'unknown')}_reason_nonempty",
                isinstance(res["reason"], str) and len(res["reason"]) > 0,
                "reason not non-empty",
            )
        # status should be a string (we'll later check validity).
        if "status" in res:
            valid_statuses.add(res["status"])
        # find boolean flag field (extra field beyond req_id, status, reason)
        extra_bool = [k for k, v in res.items() if k not in ("req_id", "status", "reason") and isinstance(v, bool)]
        check(
            f"result_{res.get('req_id', 'unknown')}_has_bool_flag",
            len(extra_bool) == 1,
            f"expected exactly one boolean flag field, found {extra_bool}",
        )

    # Counts: dict mapping each status to count, sum of counts = len(requests).
    check("counts_type", isinstance(counts, dict), "counts not a dict")
    if isinstance(counts, dict):
        check(
            "counts_sum",
            sum(counts.values()) == len(requests),
            "sum of counts != number of requests",
        )
        # All statuses in counts should have appeared in results.
        check(
            "counts_keys_in_results",
            set(counts.keys()) == valid_statuses,
            "counts keys do not match statuses in results",
        )

    # Installable: list of req_ids in input order, subset of all req_ids.
    check("installable_type", isinstance(installable, list), "installable not a list")
    all_req_ids = [r["req_id"] for r in requests]
    # All elements must be strings that appear in all_req_ids.
    check(
        "installable_elements_valid",
        all(isinstance(x, str) and x in all_req_ids for x in installable),
        "installable contains invalid req_id",
    )
    # Order must follow input order.
    input_order = {req_id: i for i, req_id in enumerate(all_req_ids)}
    sorted_installable = sorted(installable, key=lambda x: input_order[x])
    check(
        "installable_order",
        installable == sorted_installable,
        "installable not in input order",
    )

    # Input unchanged: compare deep copies.
    check(
        "input_unchanged",
        requests == original_requests,
        "input was modified",
    )

    # Print PASS for summary check if still here.
    print("[CHECK] PASS all_checks")
    return 0


if __name__ == "__main__":
    sys.exit(main())
