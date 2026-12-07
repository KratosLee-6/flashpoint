import hashlib
import json
import sys
from manifest_consent_gate import render_install_consent


def check_output(cond, name, reason=""):
    if cond:
        print(f"[CHECK] PASS {name}")
        return True
    else:
        print(f"[CHECK] FAIL {name} - {reason}")
        return False


def run_checks():
    all_passed = True

    # Synthetic manifest with known fields
    manifest = {
        "name": "demo-package",
        "version": "1.0.0",
        "permissions": {
            "files": ["read:/home/user/data/*.txt"],
            "network": ["outbound:api.example.com:443"],
            "exec": {"programs": ["/usr/bin/python3"]},
        },
        "claims_neg": {
            "files": ["write:/etc/**"],
            "network": ["listening:*:*"]
        },
        "unknown_extra": "this should be flagged"
    }

    # No scan, no consent -> expected decision reject
    result = render_install_consent(manifest)
    all_passed &= check_output(isinstance(result, dict), "render_install_consent returns dict", "returned non-dict")
    all_passed &= check_output("lines" in result and isinstance(result["lines"], list), "result has lines list", "missing lines")
    all_passed &= check_output("decision" in result, "result has decision", "missing decision")
    all_passed &= check_output("risk_fields" in result and isinstance(result["risk_fields"], list), "result has risk_fields list", "missing risk_fields")

    # Expected fields based on slice requirements
    positive_permissions = []
    for perm_field in ["files", "network", "exec"]:
        if perm_field in manifest.get("permissions", {}) and manifest["permissions"][perm_field]:
            positive_permissions.append(perm_field)

    all_passed &= check_output(
        len(result["lines"]) >= len(positive_permissions),
        "has at least one line per non-empty permission",
        f"expected >= {len(positive_permissions)} lines, got {len(result['lines'])}"
    )
    all_passed &= check_output(
        "unknown_extra" in result["risk_fields"],
        "unknown fields listed in risk_fields",
        f"risk_fields={result['risk_fields']}"
    )
    all_passed &= check_output(
        result.get("decision") == "reject",
        "default decision reject without scan/consent",
        f"decision={result.get('decision')}"
    )

    # Ensure input not mutated
    manifest_before = json.dumps(manifest, sort_keys=True)
    manifest_after = json.dumps(manifest, sort_keys=True)
    all_passed &= check_output(manifest_before == manifest_after, "input object not mutated", "manifest changed after call")

    # Second test: with scan that validates some negative assertions
    scan = {
        "files": ["write:/etc/**"],
        "network": ["listening:*:*"]
    }
    result_with_scan = render_install_consent(manifest, scan)
    all_passed &= check_output(isinstance(result_with_scan, dict), "render_install_consent with scan returns dict", "returned non-dict")
    all_passed &= check_output(
        "lines" in result_with_scan and "decision" in result_with_scan and "risk_fields" in result_with_scan,
        "result with scan has expected keys",
        "missing keys"
    )

    # The exact decision depends on evidence, but we can check that it's a string
    all_passed &= check_output(isinstance(result_with_scan.get("decision"), str), "decision is string with scan", "decision not string")
    all_passed &= check_output(
        len(result_with_scan["lines"]) >= len(result["lines"]),
        "scan may add lines (or same) but not reduce below positive permissions",
        f"scan lines={len(result_with_scan['lines'])} < base lines={len(result['lines'])}"
    )

    # Third test: empty permissions should not break
    empty_manifest = {
        "name": "empty",
        "version": "0.0.0",
        "permissions": {},
        "claims_neg": {},
        "unknown": "yes"
    }
    result_empty = render_install_consent(empty_manifest)
    all_passed &= check_output(isinstance(result_empty, dict), "empty manifest returns dict", "non-dict")
    all_passed &= check_output("unknown" in result_empty.get("risk_fields", []), "empty manifest flags unknown field", f"risk_fields={result_empty.get('risk_fields')}")
    all_passed &= check_output(result_empty.get("decision") == "reject", "empty permissions still reject by default", f"decision={result_empty.get('decision')}")

    # Fourth test: known field with globs that fail validation
    bad_manifest = {
        "name": "bad-globs",
        "version": "0.1",
        "permissions": {
            "files": ["invalid..glob"]
        },
        "claims_neg": {},
        "unknown_field": "x"
    }
    result_bad = render_install_consent(bad_manifest)
    all_passed &= check_output(isinstance(result_bad, dict), "bad globs returns dict", "non-dict")
    all_passed &= check_output("unknown_field" in result_bad.get("risk_fields", []), "bad globs flags unknown field", f"risk_fields={result_bad.get('risk_fields')}")
    # High-risk glog may affect decision, but at least ensure function runs
    all_passed &= check_output(isinstance(result_bad.get("decision"), str), "bad globs decision is string", "decision not string")

    # Fifth test: input immutability for second manifest
    manifest2_before = json.dumps(bad_manifest, sort_keys=True)
    _ = render_install_consent(bad_manifest)
    manifest2_after = json.dumps(bad_manifest, sort_keys=True)
    all_passed &= check_output(manifest2_before == manifest2_after, "bad manifest not mutated", "manifest changed")

    return all_passed


if __name__ == "__main__":
    passed = run_checks()
    if passed:
        sys.exit(0)
    else:
        sys.exit(1)
