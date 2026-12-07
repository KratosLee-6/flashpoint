"""Self-test for manifest_consent_gate.py (standard library only)."""

import copy
import sys

from manifest_consent_gate import (
    _decide,
    _fmt_value,
    _has_critical,
    _has_user_consent,
    _is_empty,
    _is_neg_verified,
    _scan_get,
    claim_to_human,
    perm_to_human,
    render_consent,
    render_install_consent,
)

KNOWN_PERM_KEYS = [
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

DENY_DECISIONS = frozenset(["DENIED", "DENY", "REJECT", "REJECTED"])

TICK = "✓"

CLAIM_VERIFIED = "no SSH key access"
CLAIM_UNVERIFIED = "no network upload"

MANIFEST = {
    "name": "demo-pack",
    "version": "1.2.3",
    "permissions": {
        "fs:read": ["$HOME/.config/demo/**"],
        "fs:write": [],
        "net:out": ["api.example.com"],
        "exec": [],
        "cred:read": ["$HOME/.ssh/id_rsa"],
    },
    "claims_neg": [CLAIM_VERIFIED, CLAIM_UNVERIFIED],
}


def make_scan(verified_neg=None, critical=None):
    """Build a scan mapping carrying every key the gate may consult."""
    return {
        "verified_neg": dict(verified_neg or {}),
        "critical": list(critical or []),
        "high": [],
        "user_consent": False,
        "consent": False,
        "agreed": False,
    }


SCAN_PARTIAL = make_scan({CLAIM_VERIFIED: True, CLAIM_UNVERIFIED: False})
SCAN_ALL_VERIFIED = make_scan({CLAIM_VERIFIED: True, CLAIM_UNVERIFIED: True})


def lines_of(result):
    if not isinstance(result, dict):
        raise AssertionError("result is not a dict: %r" % (type(result),))
    lines = result.get("lines")
    if not isinstance(lines, list):
        raise AssertionError("result['lines'] is not a list: %r" % (lines,))
    for line in lines:
        if not isinstance(line, str):
            raise AssertionError("non-string line: %r" % (line,))
    return lines


def decision_of(result):
    if not isinstance(result, dict):
        raise AssertionError("result is not a dict: %r" % (type(result),))
    decision = result.get("decision")
    if not isinstance(decision, str) or not decision.strip():
        raise AssertionError("decision is not a non-empty string: %r" % (decision,))
    return decision.strip().upper()


def risk_of(result):
    if not isinstance(result, dict):
        raise AssertionError("result is not a dict: %r" % (type(result),))
    fields = result.get("risk_fields")
    if not isinstance(fields, list):
        raise AssertionError("risk_fields is not a list: %r" % (fields,))
    return fields


def check_result_shape():
    result = render_install_consent(MANIFEST, SCAN_PARTIAL)
    lines = lines_of(result)
    if not lines:
        raise AssertionError("lines is empty")
    decision_of(result)
    risk_of(result)


def check_is_empty():
    for value in (None, "", [], {}):
        if not _is_empty(value):
            raise AssertionError("_is_empty(%r) should be True" % (value,))
    for value in ("x", ["x"], {"k": 1}):
        if _is_empty(value):
            raise AssertionError("_is_empty(%r) should be False" % (value,))


def check_fmt_value():
    one = _fmt_value(["alpha"])
    if not isinstance(one, str) or "alpha" not in one:
        raise AssertionError("_fmt_value(['alpha']) = %r" % (one,))
    two = _fmt_value(["alpha", "beta"])
    if "alpha" not in two or "beta" not in two:
        raise AssertionError("_fmt_value(['alpha','beta']) = %r" % (two,))


def check_perm_to_human():
    for key in KNOWN_PERM_KEYS:
        human = perm_to_human(key)
        if not isinstance(human, str) or not human.strip():
            raise AssertionError("perm_to_human(%r) = %r" % (key, human))
        if perm_to_human(key) != human:
            raise AssertionError("perm_to_human(%r) not deterministic" % (key,))


def check_claim_to_human():
    human = claim_to_human(CLAIM_VERIFIED)
    if not isinstance(human, str) or not human.strip():
        raise AssertionError("claim_to_human(%r) = %r" % (CLAIM_VERIFIED, human))
    if claim_to_human(CLAIM_VERIFIED) != human:
        raise AssertionError("claim_to_human not deterministic")


def check_scan_get():
    got = _scan_get({"critical": ["boom"]}, "critical")
    if got != ["boom"]:
        raise AssertionError("_scan_get(scan, 'critical') = %r" % (got,))
    if _scan_get(None, "critical"):
        raise AssertionError("_scan_get(None, 'critical') is truthy")
    if _scan_get({}, "verified_neg"):
        raise AssertionError("_scan_get({}, 'verified_neg') is truthy")


def check_has_critical():
    if _has_critical(None):
        raise AssertionError("_has_critical(None) should be False")
    if _has_critical(make_scan()):
        raise AssertionError("_has_critical(empty scan) should be False")
    if not _has_critical(make_scan(critical=[{"desc": "reads ssh keys"}])):
        raise AssertionError("_has_critical with a finding should be True")


def check_is_neg_verified():
    scan = make_scan({"no ssh": True, "no net": False})
    if not _is_neg_verified(scan, "no ssh"):
        raise AssertionError("_is_neg_verified must honour verified_neg True")
    if _is_neg_verified(scan, "no net"):
        raise AssertionError("_is_neg_verified must honour verified_neg False")
    if _is_neg_verified(scan, "absent claim"):
        raise AssertionError("_is_neg_verified must be False for unknown claims")
    if _is_neg_verified(None, "no ssh"):
        raise AssertionError("_is_neg_verified(None, ...) must be False")


def check_has_user_consent():
    if _has_user_consent(None):
        raise AssertionError("_has_user_consent(None) should be False")
    if _has_user_consent({}):
        raise AssertionError("_has_user_consent({}) should be False")
    if _has_user_consent(make_scan()):
        raise AssertionError("_has_user_consent(scan without consent) should be False")


def check_positive_lines():
    result = render_install_consent(MANIFEST, SCAN_PARTIAL)
    lines = lines_of(result)
    perms = MANIFEST["permissions"]
    positive = [line for line in lines if TICK in line]
    expected = [key for key, value in perms.items() if not _is_empty(value)]
    if len(positive) != len(expected):
        raise AssertionError(
            "expected %d positive lines, got %d: %r"
            % (len(expected), len(positive), positive)
        )
    for key in expected:
        label = perm_to_human(key)
        hits = [line for line in positive if label and label in line]
        if not hits:
            raise AssertionError(
                "no positive human line for permission %r (label %r)" % (key, label)
            )
        if "UNVERIFIED" in hits[0]:
            raise AssertionError("positive line carries UNVERIFIED mark: %r" % (hits[0],))
        for item in perms[key]:
            if str(item) not in hits[0]:
                raise AssertionError(
                    "line for %r misses value %r: %r" % (key, item, hits[0])
                )
    for key, value in perms.items():
        if not _is_empty(value):
            continue
        label = perm_to_human(key)
        if not label:
            continue
        for line in positive:
            if label in line:
                raise AssertionError(
                    "empty permission %r still rendered: %r" % (key, line)
                )


def check_negative_lines():
    result = render_install_consent(MANIFEST, SCAN_PARTIAL)
    lines = lines_of(result)
    verified = [line for line in lines if "static scan" in line]
    unverified = [line for line in lines if "UNVERIFIED" in line]
    if len(verified) != 1:
        raise AssertionError(
            "expected 1 scan-verified negative line, got %r" % (verified,)
        )
    if len(unverified) != 1:
        raise AssertionError(
            "expected 1 unverified negative line, got %r" % (unverified,)
        )
    if verified[0] == unverified[0]:
        raise AssertionError("verified and unverified lines are identical")
    if "UNVERIFIED" in verified[0]:
        raise AssertionError(
            "verified line carries the UNVERIFIED wording: %r" % (verified[0],)
        )
    vlabel = claim_to_human(CLAIM_VERIFIED)
    ulabel = claim_to_human(CLAIM_UNVERIFIED)
    if vlabel and vlabel not in verified[0]:
        raise AssertionError(
            "verified line misses claim %r: %r" % (vlabel, verified[0])
        )
    if ulabel and ulabel not in unverified[0]:
        raise AssertionError(
            "unverified line misses claim %r: %r" % (ulabel, unverified[0])
        )


def check_negative_all_verified():
    result = render_install_consent(MANIFEST, SCAN_ALL_VERIFIED)
    lines = lines_of(result)
    verified = [line for line in lines if "static scan" in line]
    unverified = [line for line in lines if "UNVERIFIED" in line]
    if len(verified) != 2:
        raise AssertionError("expected 2 scan-verified lines, got %r" % (verified,))
    if unverified:
        raise AssertionError("no claim should be UNVERIFIED: %r" % (unverified,))


def check_risk_fields():
    manifest = {
        "name": "risky-pack",
        "version": "0.0.1",
        "permissions": {
            "fs:read": ["$HOME/.config/risky/**"],
            "bogus:perm": ["/etc/shadow"],
        },
        "claims_neg": [],
    }
    result = render_install_consent(manifest, make_scan())
    fields = risk_of(result)
    if not any("bogus:perm" in str(field) for field in fields):
        raise AssertionError(
            "unknown key not reported in risk_fields: %r" % (fields,)
        )


def check_default_deny():
    decision = decision_of(render_install_consent(MANIFEST))
    if decision not in DENY_DECISIONS:
        raise AssertionError(
            "no scan, no consent -> %r (expected a deny)" % (decision,)
        )
    direct = _decide(None, [])
    if str(direct).strip().upper() not in DENY_DECISIONS:
        raise AssertionError(
            "_decide(None, []) = %r (expected a deny)" % (direct,)
        )


def check_no_mutation():
    manifest = copy.deepcopy(MANIFEST)
    scan = copy.deepcopy(SCAN_PARTIAL)
    manifest_before = copy.deepcopy(manifest)
    scan_before = copy.deepcopy(scan)
    render_install_consent(manifest, scan)
    if manifest != manifest_before:
        raise AssertionError("manifest was mutated by render_install_consent")
    if scan != scan_before:
        raise AssertionError("scan was mutated by render_install_consent")


def check_repeatable():
    first = render_install_consent(MANIFEST, SCAN_PARTIAL)
    second = render_install_consent(MANIFEST, SCAN_PARTIAL)
    if first.get("lines") != second.get("lines"):
        raise AssertionError("lines differ across identical calls")
    if first.get("decision") != second.get("decision"):
        raise AssertionError("decision differs across identical calls")


def check_render_consent_entry():
    out = render_consent(MANIFEST, SCAN_PARTIAL)
    if out is None:
        raise AssertionError("render_consent returned None")
    if isinstance(out, dict):
        if "lines" not in out:
            raise AssertionError("render_consent dict lacks 'lines'")
        lines_of(out)


CHECKS = (
    ("result-shape", check_result_shape),
    ("is-empty", check_is_empty),
    ("fmt-value", check_fmt_value),
    ("perm-to-human", check_perm_to_human),
    ("claim-to-human", check_claim_to_human),
    ("scan-get", check_scan_get),
    ("has-critical", check_has_critical),
    ("is-neg-verified", check_is_neg_verified),
    ("has-user-consent", check_has_user_consent),
    ("positive-lines", check_positive_lines),
    ("negative-lines", check_negative_lines),
    ("negative-all-verified", check_negative_all_verified),
    ("risk-fields", check_risk_fields),
    ("default-deny", check_default_deny),
    ("no-mutation", check_no_mutation),
    ("repeatable", check_repeatable),
    ("render-consent-entry", check_render_consent_entry),
)


def main():
    failed = []
    for name, fn in CHECKS:
        try:
            fn()
        except Exception as exc:
            detail = "%s: %s" % (type(exc).__name__, exc)
            detail = " ".join(detail.split())
            print("[CHECK] FAIL %s - %s" % (name, detail))
            failed.append(name)
        else:
            print("[CHECK] PASS %s" % (name,))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
