import json
import sys

from isolation_level_gate import check_isolation


def run_check(name, condition, reason=""):
    if condition:
        print(f"[CHECK] PASS {name}")
        return True
    print(f"[CHECK] FAIL {name} - {reason}")
    return False


def main():
    checks = []

    # Check 1: Empty manifest and facts yields a dict with required keys.
    manifest = {}
    facts = {}
    result = check_isolation(manifest, facts)
    checks.append(run_check(
        "empty_input_returns_dict",
        isinstance(result, dict),
        "result is not a dict"
    ))
    if isinstance(result, dict):
        checks.append(run_check(
            "empty_input_has_required_keys",
            all(k in result for k in ("report_level", "warnings", "risk_fields", "platform_note")),
            "missing keys"
        ))

    # We need to construct a meaningful manifest and facts that exercise real logic.
    # According to the evidence, the permission manifest has 12 allowed fields.
    # From parent A: ALLOWED_KEYS. We don't know the exact set, but we can try a known
    # plausible field and some unknown fields. We'll test risk_fields.
    # Let's create a manifest with a field that is probably allowed (e.g., 'net') and an unknown field.
    manifest = {
        "net": {"out": ["api.x.com"]},  # likely allowed?
        "unknown_field": "some value"
    }
    # Provide facts that indicate no isolation, e.g., network outbound works.
    facts = {
        "network": {"outbound": True},
        "fs": {"write_test": True},
        "subprocess": {"spawn": True},
        "env": {"purify": False}
    }
    result = check_isolation(manifest, facts)
    checks.append(run_check(
        "risk_fields_includes_unknown",
        "unknown_field" in result.get("risk_fields", []),
        "unknown field not listed"
    ))

    # Check that if manifest claims isolation but facts say no isolation, warnings non-empty.
    # For example, manifest has net blacklist but network outbound works.
    manifest2 = {
        "net": {"out": []},  # claims no outbound?
        "fs": {"write": []},
        "subprocess": {"spawn": False},
        "env": {"purify": True}
    }
    facts2 = {
        "network": {"outbound": True},
        "fs": {"write_test": True},
        "subprocess": {"spawn": True},
        "env": {"purify": False}
    }
    result2 = check_isolation(manifest2, facts2)
    checks.append(run_check(
        "warning_on_isolation_mismatch",
        len(result2.get("warnings", [])) > 0,
        "no warning for mismatch"
    ))

    # Check macos platform note: according to evidence, real sandbox only on macOS with note.
    # We need to simulate platform. The check_isolation probably uses sys.platform internally,
    # so we cannot easily change it. However, we can test with platform in facts? The interface
    # doesn't include platform; maybe it reads from facts? Let's assume facts may include 'platform'.
    facts_mac = dict(facts, platform="darwin")
    manifest_mac = manifest.copy()
    result_mac = check_isolation(manifest_mac, facts_mac)
    checks.append(run_check(
        "macos_platform_note_present",
        isinstance(result_mac.get("platform_note"), str) and "macOS" in result_mac.get("platform_note", ""),
        "missing macOS note"
    ))

    # Check immutability: inputs not modified.
    manifest_orig = {"net": {"out": ["x"]}, "fs": {"write": ["/tmp"]}}
    facts_orig = {"network": {"outbound": False}, "fs": {"write_test": False}, "platform": "linux"}
    manifest_before = json.loads(json.dumps(manifest_orig))
    facts_before = json.loads(json.dumps(facts_orig))
    result_immut = check_isolation(manifest_orig, facts_orig)
    checks.append(run_check(
        "inputs_not_modified",
        manifest_orig == manifest_before and facts_orig == facts_before,
        "inputs were modified"
    ))

    # Determine exit code
    if all(checks):
        sys.exit(0)
    else:
        sys.exit(1)


if __name__ == "__main__":
    main()
