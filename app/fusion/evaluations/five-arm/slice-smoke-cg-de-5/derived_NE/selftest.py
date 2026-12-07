import json
import sys
from install_consent_gate import gate_install_requests

def check_status_valid(result):
    valid = {"DENIED", "WAITING_USER", "OK"}
    return result["status"] in valid

def run_checks():
    requests = [
        {"req_id": "r1", "plugin": "p1", "scan_critical": ["critical1"], "auto_yes": False, "has_tty": True, "consented_before": False, "consented_hash": "", "current_hash": "h1"},
        {"req_id": "r2", "plugin": "p2", "scan_critical": [], "auto_yes": False, "has_tty": True, "consented_before": False, "consented_hash": "", "current_hash": "h2"},
        {"req_id": "r3", "plugin": "p3", "scan_critical": [], "auto_yes": True, "has_tty": False, "consented_before": False, "consented_hash": "", "current_hash": "h3"},
        {"req_id": "r4", "plugin": "p4", "scan_critical": [], "auto_yes": False, "has_tty": False, "consented_before": False, "consented_hash": "", "current_hash": "h4"},
        {"req_id": "r5", "plugin": "p5", "scan_critical": [], "auto_yes": False, "has_tty": True, "consented_before": True, "consented_hash": "h5", "current_hash": "h5"},
        {"req_id": "r6", "plugin": "p6", "scan_critical": [], "auto_yes": False, "has_tty": True, "consented_before": True, "consented_hash": "h6a", "current_hash": "h6b"},
        {"req_id": "r7", "plugin": "p7", "scan_critical": [], "auto_yes": False, "has_tty": True, "consented_before": True, "consented_hash": "", "current_hash": "h7"},
        {"req_id": "r8", "plugin": "p8", "scan_critical": [], "auto_yes": False, "has_tty": True, "consented_before": False, "consented_hash": "", "current_hash": "h8"},
    ]
    original_requests = json.loads(json.dumps(requests))  # deep copy

    output = gate_install_requests(requests)

    # Check schema shape
    if not isinstance(output, dict):
        print("[CHECK] FAIL schema_shape - output not a dict")
        return 1
    if "results" not in output or "counts" not in output or "installable" not in output:
        print("[CHECK] FAIL schema_shape - missing keys")
        return 1
    if not isinstance(output["results"], list) or not isinstance(output["counts"], dict) or not isinstance(output["installable"], list):
        print("[CHECK] FAIL schema_shape - wrong types")
        return 1
    if len(output["results"]) != len(requests):
        print("[CHECK] FAIL schema_shape - results length mismatch")
        return 1
    print("[CHECK] PASS schema_shape")

    # Check status_valid
    for result in output["results"]:
        if not check_status_valid(result):
            print(f"[CHECK] FAIL status_valid - invalid status for {result['req_id']}: {result['status']}")
            return 1
    print("[CHECK] PASS status_valid")

    # Check counts_exact
    expected_counts = {"DENIED": 3, "WAITING_USER": 4, "OK": 1}
    if output["counts"] != expected_counts:
        print(f"[CHECK] FAIL counts_exact - got {output['counts']}, expected {expected_counts}")
        return 1
    print("[CHECK] PASS counts_exact")

    # Check critical_immunity
    r1 = next(r for r in output["results"] if r["req_id"] == "r1")
    if r1["status"] != "DENIED" or r1.get("no_override") is not True:
        print(f"[CHECK] FAIL critical_immunity - r1 status {r1['status']}, no_override {r1.get('no_override')}")
        return 1
    print("[CHECK] PASS critical_immunity")

    # Check unattended_rule
    r4 = next(r for r in output["results"] if r["req_id"] == "r4")
    if r4["status"] != "DENIED":
        print(f"[CHECK] FAIL unattended_rule - r4 status {r4['status']}")
        return 1
    print("[CHECK] PASS unattended_rule")

    # Check prior_consent_rule
    r5 = next(r for r in output["results"] if r["req_id"] == "r5")
    r6 = next(r for r in output["results"] if r["req_id"] == "r6")
    r7 = next(r for r in output["results"] if r["req_id"] == "r7")
    if r5["status"] != "OK":
        print(f"[CHECK] FAIL prior_consent_rule - r5 status {r5['status']} (expected OK)")
        return 1
    if r6["status"] != "WAITING_USER":
        print(f"[CHECK] FAIL prior_consent_rule - r6 status {r6['status']} (expected WAITING_USER)")
        return 1
    if r7["status"] != "WAITING_USER":
        print(f"[CHECK] FAIL prior_consent_rule - r7 status {r7['status']} (expected WAITING_USER)")
        return 1
    print("[CHECK] PASS prior_consent_rule")

    # Check installable_exact
    expected_installable = ["p5"]
    if output["installable"] != expected_installable:
        print(f"[CHECK] FAIL installable_exact - got {output['installable']}, expected {expected_installable}")
        return 1
    print("[CHECK] PASS installable_exact")

    # Check input_unchanged
    if requests != original_requests:
        print("[CHECK] FAIL input_unchanged - input was modified")
        return 1
    print("[CHECK] PASS input_unchanged")

    return 0

if __name__ == "__main__":
    try:
        code = run_checks()
        sys.exit(code)
    except Exception as e:
        print(f"[CHECK] FAIL unexpected_exception - {e}")
        sys.exit(1)
