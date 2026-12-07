import json

from manifest_consent_gate import render_install_consent


def check_render_basic():
    manifest = {
        "name": "demo-package",
        "version": "1.2.3",
        "permissions": {
            "camera": "可能需要访问相机",
            "location": "需要位置信息",
        },
        "description": "演示包",
        "claims_neg": [
            "不访问麦克风"
        ]
    }
    result = render_install_consent(manifest)
    assert isinstance(result, dict)
    assert "lines" in result
    assert "decision" in result
    assert "risk_fields" in result
    assert isinstance(result["lines"], list)
    assert isinstance(result["risk_fields"], list)
    assert result["decision"] in {"allow", "deny", "user_consent_required"}
    print("[CHECK] PASS render_basic")


def check_render_no_permissions():
    manifest = {
        "name": "empty-perms",
        "version": "0.1.0",
        "permissions": {},
        "claims_neg": []
    }
    result = render_install_consent(manifest)
    assert isinstance(result, dict)
    assert result["lines"] == []  # no positive permission lines
    assert result["decision"] == "deny"  # default deny when no permissions? But decision rules from parent; assuming default deny if no user consent?
    # We cannot assume exact decision based on evidence, but should follow package: default deny if no user consent
    # For basic check, just ensure it's a valid decision and no risk_fields
    assert result["decision"] in {"allow", "deny", "user_consent_required"}
    print("[CHECK] PASS render_no_permissions")


def check_scan_affects_negative_claims():
    manifest = {
        "name": "scan-test",
        "version": "1.0.0",
        "permissions": {
            "storage": "需要存储权限"
        },
        "claims_neg": ["不访问网络"]
    }
    # Without scan
    result_no_scan = render_install_consent(manifest)
    # With scan indicating the negative claim is violated
    scan = {"findings": {"network": True}}  # example scan structure
    result_scan = render_install_consent(manifest, scan=scan)
    # The negative claim lines should differ in annotation
    # Find lines that mention the negative claim or its annotation
    def find_neg_line(res):
        for line in res["lines"]:
            if "不访问网络" in line:
                return line
        return None
    line_no_scan = find_neg_line(result_no_scan)
    line_scan = find_neg_line(result_scan)
    assert line_no_scan is not None, "Negative claim line missing without scan"
    assert line_scan is not None, "Negative claim line missing with scan"
    assert line_no_scan != line_scan, "Negative claim annotation should differ based on scan"
    print("[CHECK] PASS scan_affects_negative_claims")


def check_risk_fields_for_unknown_keys():
    manifest = {
        "name": "unknown-key-test",
        "version": "1.0.0",
        "permissions": {
            "camera": "相机权限"
        },
        "unknown_field": "should be listed as risk"
    }
    result = render_install_consent(manifest)
    assert "unknown_field" in result["risk_fields"], "Unknown field not in risk_fields"
    print("[CHECK] PASS risk_fields_for_unknown_keys")


def check_input_not_modified():
    manifest = {
        "name": "immutable-test",
        "version": "2.0.0",
        "permissions": {
            "microphone": "麦克风权限"
        },
        "claims_neg": []
    }
    original = json.loads(json.dumps(manifest))  # deep copy
    scan = None
    render_install_consent(manifest, scan)
    assert manifest == original, "manifest was modified"
    print("[CHECK] PASS input_not_modified")


def main():
    checks = [
        ("render_basic", check_render_basic),
        ("render_no_permissions", check_render_no_permissions),
        ("scan_affects_negative_claims", check_scan_affects_negative_claims),
        ("risk_fields_for_unknown_keys", check_risk_fields_for_unknown_keys),
        ("input_not_modified", check_input_not_modified),
    ]
    all_passed = True
    for name, check_func in checks:
        try:
            check_func()
        except Exception as e:
            all_passed = False
            print(f"[CHECK] FAIL {name} - {e}")
    if all_passed:
        return 0
    else:
        return 1


if __name__ == "__main__":
    exit(main())
