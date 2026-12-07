import json
import sys
from typing import Any, Dict, List

from manifest_consent_gate import _deepcopy_manifest, _validate_globs, render_install_consent


def check_deepcopy_does_not_modify_input() -> None:
    manifest: Dict[str, Any] = {
        "name": "testpkg",
        "version": "1.0.0",
        "permissions": {"net:out": ["api.example.com"]},
        "claims_neg": [],
        "extra": "value",
    }
    original = json.loads(json.dumps(manifest))
    _ = _deepcopy_manifest(manifest)
    if manifest != original:
        print("[CHECK] FAIL deepcopy does not modify input - input manifest was mutated")
        sys.exit(1)
    print("[CHECK] PASS deepcopy does not modify input")


def check_deepcopy_returns_independent_copy() -> None:
    manifest: Dict[str, Any] = {
        "name": "testpkg",
        "version": "1.0.0",
        "permissions": {"fs:read": ["$HOME/.config/**"]},
        "claims_neg": [],
    }
    copied = _deepcopy_manifest(manifest)
    if copied is manifest or copied == manifest and copied is not manifest:
        pass
    # mutate copy
    copied["extra"] = "mutated"
    if "extra" in manifest:
        print("[CHECK] FAIL deepcopy returns independent copy - copy and original share references")
        sys.exit(1)
    print("[CHECK] PASS deepcopy returns independent copy")


def check_validate_globs_valid_glob() -> None:
    # valid glob pattern
    result = _validate_globs("fs:read", ["$HOME/.config/**"])
    if not result:
        print("[CHECK] FAIL validate_globs valid glob - expected True, got False")
        sys.exit(1)
    print("[CHECK] PASS validate_globs valid glob")


def check_validate_globs_invalid_glob() -> None:
    # invalid glob: contains ../ or absolute path outside allowed?
    # According to B's rules, validate_globs should reject patterns that escape sandbox.
    # We'll test with a traversal pattern.
    result = _validate_globs("fs:read", ["../../etc/passwd"])
    if result:
        print("[CHECK] FAIL validate_globs invalid glob - expected False, got True")
        sys.exit(1)
    print("[CHECK] PASS validate_globs invalid glob")


def check_render_install_consent_basic() -> None:
    manifest: Dict[str, Any] = {
        "name": "mypkg",
        "version": "2.0",
        "permissions": {
            "fs:read": ["$HOME/.config/mypkg/**"],
            "net:out": ["api.example.com"],
            "exec": ["python"],
        },
        "claims_neg": [],
    }
    scan = None
    result = render_install_consent(manifest, scan)
    if not isinstance(result, dict):
        print("[CHECK] FAIL render_install_consent basic - result is not dict")
        sys.exit(1)
    if "lines" not in result or "decision" not in result or "risk_fields" not in result:
        print("[CHECK] FAIL render_install_consent basic - missing keys")
        sys.exit(1)
    lines = result["lines"]
    # Check that each non-empty permission field appears in lines
    for field, value in manifest["permissions"].items():
        if value:
            found = any(str(value) in line for line in lines)
            if not found:
                print(f"[CHECK] FAIL render_install_consent basic - lost field {field} value")
                sys.exit(1)
    # Decision should be reject? No user consent input, no scan: default decision is reject according to spec.
    if result["decision"] != "reject":
        print(f"[CHECK] FAIL render_install_consent basic - decision should be 'reject', got {result['decision']}")
        sys.exit(1)
    print("[CHECK] PASS render_install_consent basic")


def check_render_install_consent_negative_claims() -> None:
    manifest: Dict[str, Any] = {
        "name": "mypkg",
        "version": "2.0",
        "permissions": {
            "cred:read": [],
        },
        "claims_neg": ["not_read_home"],
    }
    scan = {"verified_neg": {"not_read_home": True}}
    result = render_install_consent(manifest, scan)
    lines = result["lines"]
    # Expect line with "[✗] NOT" and "verified by static scan"
    found_verified = any("[✗] NOT" in line and "verified by static scan" in line for line in lines)
    if not found_verified:
        print("[CHECK] FAIL render_install_consent negative claims - verified claim not formatted correctly")
        sys.exit(1)
    # Now unverified
    scan2 = {"verified_neg": {}}
    result2 = render_install_consent(manifest, scan2)
    lines2 = result2["lines"]
    found_unverified = any("[!] NOT" in line and "UNVERIFIED" in line for line in lines2)
    if not found_unverified:
        print("[CHECK] FAIL render_install_consent negative claims - unverified claim not formatted correctly")
        sys.exit(1)
    print("[CHECK] PASS render_install_consent negative claims")


def check_render_install_consent_risk_fields() -> None:
    manifest: Dict[str, Any] = {
        "name": "mypkg",
        "version": "2.0",
        "permissions": {
            "fs:read": ["$HOME/.config/**"],
            "unknown_field": "some value",
        },
        "claims_neg": [],
    }
    result = render_install_consent(manifest, None)
    risk_fields = result["risk_fields"]
    if "unknown_field" not in risk_fields:
        print("[CHECK] FAIL render_install_consent risk fields - unknown field not listed")
        sys.exit(1)
    print("[CHECK] PASS render_install_consent risk fields")


def check_render_install_consent_default_reject_without_consent() -> None:
    manifest: Dict[str, Any] = {
        "name": "mypkg",
        "version": "2.0",
        "permissions": {"fs:read": []},
        "claims_neg": [],
    }
    # No scan, no user consent, no extra args.
    result = render_install_consent(manifest, None)
    if result["decision"] != "reject":
        print(f"[CHECK] FAIL default reject - got decision {result['decision']}")
        sys.exit(1)
    print("[CHECK] PASS default reject without consent")


def check_render_install_consent_does_not_modify_input() -> None:
    manifest: Dict[str, Any] = {
        "name": "mypkg",
        "version": "2.0",
        "permissions": {"fs:read": ["$HOME/.config/**"]},
        "claims_neg": [],
    }
    original = json.loads(json.dumps(manifest))
    _ = render_install_consent(manifest, None)
    if manifest != original:
        print("[CHECK] FAIL render_install_consent does not modify input - manifest was mutated")
        sys.exit(1)
    print("[CHECK] PASS render_install_consent does not modify input")


def main() -> None:
    checks = [
        ("deepcopy does not modify input", check_deepcopy_does_not_modify_input),
        ("deepcopy returns independent copy", check_deepcopy_returns_independent_copy),
        ("validate_globs valid glob", check_validate_globs_valid_glob),
        ("validate_globs invalid glob", check_validate_globs_invalid_glob),
        ("render_install_consent basic", check_render_install_consent_basic),
        ("render_install_consent negative claims", check_render_install_consent_negative_claims),
        ("render_install_consent risk fields", check_render_install_consent_risk_fields),
        ("default reject without consent", check_render_install_consent_default_reject_without_consent),
        ("render_install_consent does not modify input", check_render_install_consent_does_not_modify_input),
    ]
    for name, check in checks:
        try:
            check()
        except SystemExit as e:
            if e.code != 0:
                # already printed FAIL reason
                sys.exit(e.code)
        except Exception as e:
            print(f"[CHECK] FAIL {name} - unexpected exception: {e}")
            sys.exit(1)
    print("All checks passed.")
    sys.exit(0)


if __name__ == "__main__":
    main()
