import copy
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from manifest_consent_gate import (
    perm_to_human,
    claim_to_human,
    _as_entries,
    _has_rooted_prefix,
    validate_globs,
    _verified_neg,
    _has_user_consent,
    render_install_consent,
)

LEGAL_FIELDS = [
    "fs:read",
    "fs:write",
    "net:out",
    "exec",
    "env:read",
    "env:write",
    "cred:read",
    "cred:write",
    "paths",
    "signals",
    "capabilities",
    "ui:show",
]


def base_manifest():
    return {
        "name": "demo-pack",
        "version": "1.2.3",
        "permissions": {
            "fs:read": ["$HOME/.config/demo/**"],
            "net:out": ["api.example.com"],
            "exec": [],
        },
        "claims_neg": ["no-network"],
    }


# ---------------------------------------------------------------- checks


def check_perm_to_human():
    seen = set()
    for field in LEGAL_FIELDS:
        text = perm_to_human(field)
        assert isinstance(text, str), "perm_to_human(%r) did not return str" % (field,)
        assert text.strip(), "perm_to_human(%r) returned empty text" % (field,)
        seen.add(text)
    assert len(seen) >= 6, "perm_to_human collapses too many fields: %r" % (sorted(seen),)


def check_claim_to_human():
    text = claim_to_human("no-network")
    assert isinstance(text, str), "claim_to_human did not return str"
    assert text.strip(), "claim_to_human returned empty text"


def check_as_entries():
    assert list(_as_entries([])) == [], "_as_entries([]) should be empty"
    one = list(_as_entries(["alpha"]))
    assert len(one) == 1, "_as_entries(['alpha']) produced %d entries" % len(one)


def check_rooted_prefix():
    assert _has_rooted_prefix("$HOME/.config/demo/**"), "$HOME glob not recognized as rooted"
    assert _has_rooted_prefix("/usr/local/bin"), "absolute path not recognized as rooted"
    assert not _has_rooted_prefix("relative/dir/**"), "relative glob treated as rooted"


def check_validate_globs():
    good = validate_globs(["$HOME/.config/demo/**", "$INSTALL_DIR/**"])
    again = validate_globs(["$HOME/.config/demo/**", "$INSTALL_DIR/**"])
    bad = validate_globs(["relative/dir/**"])
    assert good == again, "validate_globs is not deterministic"
    assert good != bad, "validate_globs does not distinguish rooted from relative globs"
    validate_globs([])


def check_verified_neg_helper():
    assert not _verified_neg({}), "empty scan should verify nothing"
    assert not _verified_neg({"verified_neg": {"no-network": False}}), \
        "False verification flag treated as verified"
    assert _verified_neg({"verified_neg": {"no-network": True}}), \
        "True verification flag not picked up"


def check_user_consent_helper():
    assert not _has_user_consent({}, {}), "empty manifest/scan implies user consent"


def check_output_shape():
    out = render_install_consent(base_manifest())
    assert isinstance(out, dict), "render_install_consent did not return a dict"
    for key in ("lines", "decision", "risk_fields"):
        assert key in out, "missing key %r in result" % (key,)
    assert isinstance(out["lines"], list), "lines is not a list"
    assert all(isinstance(x, str) for x in out["lines"]), "lines contains non-str items"
    assert isinstance(out["decision"], str) and out["decision"].strip(), "decision is not a non-empty str"
    assert isinstance(out["risk_fields"], list), "risk_fields is not a list"


def check_positive_lines():
    out = render_install_consent(base_manifest())
    positive = [x for x in out["lines"] if "[✓]" in x]
    assert len(positive) == 2, "expected 2 positive lines, got %d: %r" % (len(positive), positive)
    joined = "\n".join(positive)
    assert "$HOME/.config/demo/**" in joined, "fs:read value missing from positive lines"
    assert "api.example.com" in joined, "net:out value missing from positive lines"
    assert perm_to_human("fs:read") in joined, "perm_to_human text missing from positive lines"
    assert perm_to_human("net:out") in joined, "perm_to_human text missing for net:out"


def check_empty_fields_not_rendered():
    man = base_manifest()
    man["permissions"] = {"fs:read": [], "cred:read": []}
    out = render_install_consent(man)
    positive = [x for x in out["lines"] if "[✓]" in x]
    assert positive == [], "empty permission values produced positive lines: %r" % (positive,)


def check_neg_unverified():
    out = render_install_consent(base_manifest())
    joined = "\n".join(out["lines"])
    assert "[!]" in joined, "missing [!] marker for unverified negative claim"
    assert "UNVERIFIED" in joined, "missing UNVERIFIED wording"
    assert "[\u2717]" not in joined, "unverified claim wrongly rendered as verified"
    assert claim_to_human("no-network") in joined, "claim_to_human text missing in line"


def check_neg_verified():
    scan = {"verified_neg": {"no-network": True}}
    out = render_install_consent(base_manifest(), scan)
    joined = "\n".join(out["lines"])
    assert "[\u2717]" in joined, "missing [✗] marker for scan-verified negative claim"
    assert "verified by static scan" in joined, "missing 'verified by static scan' wording"
    assert "UNVERIFIED" not in joined, "verified claim still marked UNVERIFIED"


def check_risk_unknown_field():
    man = base_manifest()
    man["permissions"]["shadow:field"] = ["whatever"]
    out = render_install_consent(man, {"verified_neg": {}})
    risk = out["risk_fields"]
    assert any("shadow:field" in str(item) for item in risk), \
        "unknown permission key not reported in risk_fields: %r" % (risk,)
    assert not any("fs:read" in str(item) for item in risk), \
        "legal field fs:read wrongly reported as risky: %r" % (risk,)


def check_default_deny():
    out = render_install_consent(base_manifest())
    decision = out["decision"].strip()
    low = decision.lower()
    assert low != "allow", "decision is 'allow' without scan and without user consent"
    markers = ("deny", "refus", "reject", "block", "wait", "pend", "ask", "prompt",
               "defer", "hold", "not", "no")
    assert any(m in low for m in markers), \
        "decision %r is not a default-deny style decision" % (decision,)


def check_inputs_unmodified():
    man = base_manifest()
    man["permissions"]["shadow:field"] = ["x"]
    scan = {"verified_neg": {"no-network": False}}
    man_before = copy.deepcopy(man)
    scan_before = copy.deepcopy(scan)
    render_install_consent(man, scan)
    assert man == man_before, "manifest input was mutated"
    assert scan == scan_before, "scan input was mutated"
    render_install_consent(man, None)
    assert man == man_before, "manifest input was mutated when scan=None"


CHECKS = [
    ("perm-to-human-legal-fields", check_perm_to_human),
    ("claim-to-human", check_claim_to_human),
    ("as-entries", check_as_entries),
    ("rooted-prefix", check_rooted_prefix),
    ("validate-globs", check_validate_globs),
    ("verified-neg-helper", check_verified_neg_helper),
    ("user-consent-helper", check_user_consent_helper),
    ("output-shape", check_output_shape),
    ("positive-lines", check_positive_lines),
    ("empty-fields-skipped", check_empty_fields_not_rendered),
    ("neg-unverified", check_neg_unverified),
    ("neg-verified", check_neg_verified),
    ("risk-unknown-field", check_risk_unknown_field),
    ("default-deny", check_default_deny),
    ("inputs-unmodified", check_inputs_unmodified),
]


def main():
    failed = 0
    for name, fn in CHECKS:
        try:
            fn()
        except AssertionError as exc:
            reason = str(exc) or "assertion failed"
            print("[CHECK] FAIL %s - %s" % (name, reason))
            failed += 1
        except Exception as exc:  # noqa: BLE001 - report any real error
            print("[CHECK] FAIL %s - %s: %s" % (name, type(exc).__name__, exc))
            failed += 1
        else:
            print("[CHECK] PASS %s" % name)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
