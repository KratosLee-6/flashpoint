import json
import sys
import install_consent_gate


def main():
    checks = []

    # ----- Check 1: Basic shape & status validity -----
    requests = [
        {
            "req_id": "r1",
            "plugin": "p1",
            "scan_critical": [],
            "auto_yes": True,
            "has_tty": True,
            "consented_before": True,
            "consented_hash": "hash1",
            "current_hash": "hash1",
        }
    ]
    result = install_consent_gate.gate_install_requests(requests)
    try:
        assert isinstance(result, dict)
        assert "results" in result
        assert "counts" in result
        assert "installable" in result
        assert isinstance(result["results"], list)
        assert len(result["results"]) == len(requests)
        assert isinstance(result["counts"], dict)
        assert isinstance(result["installable"], list)
        for res in result["results"]:
            assert "req_id" in res
            assert "status" in res
            assert "reason" in res
            assert isinstance(res["reason"], str) and len(res["reason"]) > 0
            # status must be one of allowed statuses from evidence
            assert res["status"] in {"OK", "WAITING_USER", "DENIED"}
        checks.append(True)
        print("[CHECK] PASS basic_shape_and_status")
    except Exception as e:
        checks.append(False)
        print("[CHECK] FAIL basic_shape_and_status - " + str(e))

    # ----- Check 2: Critical immunity (even with auto_yes) -----
    requests = [
        {
            "req_id": "r2",
            "plugin": "p2",
            "scan_critical": ["unsafe"],
            "auto_yes": True,
            "has_tty": True,
            "consented_before": False,
            "consented_hash": "",
            "current_hash": "hash2",
        }
    ]
    result = install_consent_gate.gate_install_requests(requests)
    try:
        assert result["results"][0]["status"] == "DENIED"
        checks.append(True)
        print("[CHECK] PASS critical_immunity")
    except Exception as e:
        checks.append(False)
        print("[CHECK] FAIL critical_immunity - " + str(e))

    # ----- Check 3: Unattended (no TTY, not auto_yes) default deny -----
    requests = [
        {
            "req_id": "r3",
            "plugin": "p3",
            "scan_critical": [],
            "auto_yes": False,
            "has_tty": False,
            "consented_before": False,
            "consented_hash": "",
            "current_hash": "hash3",
        }
    ]
    result = install_consent_gate.gate_install_requests(requests)
    try:
        assert result["results"][0]["status"] == "DENIED"
        checks.append(True)
        print("[CHECK] PASS unattended_deny")
    except Exception as e:
        checks.append(False)
        print("[CHECK] FAIL unattended_deny - " + str(e))

    # ----- Check 4: Prior consent valid only if hash matches -----
    requests = [
        {
            "req_id": "r4",
            "plugin": "p4",
            "scan_critical": [],
            "auto_yes": False,
            "has_tty": True,
            "consented_before": True,
            "consented_hash": "oldhash",
            "current_hash": "newhash",
        }
    ]
    result = install_consent_gate.gate_install_requests(requests)
    try:
        assert result["results"][0]["status"] == "WAITING_USER"
        checks.append(True)
        print("[CHECK] PASS prior_consent_hash_mismatch")
    except Exception as e:
        checks.append(False)
        print("[CHECK] FAIL prior_consent_hash_mismatch - " + str(e))

    # ----- Check 5: Prior consent with matching hash and TTY lets through (WAITING_USER?)
    # Actually auto_yes True and no critical -> OK, regardless of TTY
    requests = [
        {
            "req_id": "r5",
            "plugin": "p5",
            "scan_critical": [],
            "auto_yes": True,
            "has_tty": False,
            "consented_before": False,
            "consented_hash": "",
            "current_hash": "hash5",
        }
    ]
    result = install_consent_gate.gate_install_requests(requests)
    try:
        assert result["results"][0]["status"] == "OK"
        checks.append(True)
        print("[CHECK] PASS auto_yes_ok")
    except Exception as e:
        checks.append(False)
        print("[CHECK] FAIL auto_yes_ok - " + str(e))

    # ----- Check 6: installable list exact order -----
    # We'll compute for a batch and verify against expected statuses.
    requests = [
        {
            "req_id": "r6",
            "plugin": "p6",
            "scan_critical": [],
            "auto_yes": True,
            "has_tty": True,
            "consented_before": False,
            "consented_hash": "",
            "current_hash": "hash6",
        },
        {
            "req_id": "r7",
            "plugin": "p7",
            "scan_critical": ["bad"],
            "auto_yes": True,
            "has_tty": True,
            "consented_before": False,
            "consented_hash": "",
            "current_hash": "hash7",
        },
        {
            "req_id": "r8",
            "plugin": "p8",
            "scan_critical": [],
            "auto_yes": False,
            "has_tty": True,
            "consented_before": True,
            "consented_hash": "hash8",
            "current_hash": "hash8",
        },
    ]
    result = install_consent_gate.gate_install_requests(requests)
    expected_installable = ["r6", "r8"]  # r7 denied due critical, r6 OK auto_yes, r8 OK due consent match
    try:
        # Order must match input order
        installable = result["installable"]
        assert installable == expected_installable
        checks.append(True)
        print("[CHECK] PASS installable_exact")
    except Exception as e:
        checks.append(False)
        print("[CHECK] FAIL installable_exact - " + str(e))

    # ----- Check 7: Input not modified -----
    requests = [
        {
            "req_id": "r9",
            "plugin": "p9",
            "scan_critical": [],
            "auto_yes": False,
            "has_tty": True,
            "consented_before": False,
            "consented_hash": "",
            "current_hash": "hash9",
        }
    ]
    original = json.loads(json.dumps(requests))  # deep copy
    result = install_consent_gate.gate_install_requests(requests)
    try:
        assert requests == original
        checks.append(True)
        print("[CHECK] PASS input_unchanged")
    except Exception as e:
        checks.append(False)
        print("[CHECK] FAIL input_unchanged - " + str(e))

    # Final: exit code based on checks
    if all(checks):
        sys.exit(0)
    else:
        sys.exit(1)


if __name__ == "__main__":
    main()
