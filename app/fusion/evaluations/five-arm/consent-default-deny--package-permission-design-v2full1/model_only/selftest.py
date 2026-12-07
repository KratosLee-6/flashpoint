"""Self-test for the manifest consent gate slice.

Exercises every helper plus the public entry point with small synthetic
data built inline.  Nothing here depends on a frozen fixture file; the
checks derive what they need (e.g. the set of accepted permission field
names) from the module under test itself.
"""

import copy
import json
import sys

import manifest_consent_gate as gate
from manifest_consent_gate import (
    _claim_state,
    _iter_claims,
    _iter_permissions,
    _normalize_state,
    _permission_detail,
    _permission_is_empty,
    _scan_claim_states,
    _truthy,
    _user_consent,
    render_install_consent,
)


PROBE_KEYS = (
    "network",
    "net",
    "internet",
    "outbound",
    "network_access",
    "network_outbound",
    "filesystem",
    "file_system",
    "fs",
    "files",
    "file_read",
    "file_write",
    "read_files",
    "write_files",
    "shell",
    "exec",
    "execute",
    "subprocess",
    "process",
    "spawn",
    "env",
    "environment",
    "env_vars",
    "secrets",
    "credentials",
    "camera",
    "microphone",
    "location",
    "clipboard",
    "keyboard",
    "registry",
    "system",
    "install",
    "hooks",
    "scripts",
    "daemon",
    "service",
    "database",
    "storage",
    "memory",
    "gpu",
    "notify",
    "notifications",
    "sms",
    "contacts",
    "calendar",
    "phone",
    "audio",
    "video",
    "display",
    "ui",
)

CONSENT_KEYS = (
    "user_consent",
    "consent",
    "user_approved",
    "approved",
    "accepted",
    "confirmed",
    "install_consent",
)

CONSENT_VALUES = (True, "yes", "granted", {"granted": True})

_LEGAL_CACHE = []


def expect(condition, message):
    if not condition:
        raise AssertionError(message)


def _describe(exc):
    text = "%s: %s" % (type(exc).__name__, exc)
    text = " ".join(text.split())
    if len(text) > 300:
        text = text[:297] + "..."
    return text or type(exc).__name__


def _assert_shape(out):
    expect(isinstance(out, dict),
           "render_install_consent must return a dict, got %s" % (type(out).__name__,))
    for key in ("lines", "decision", "risk_fields"):
        expect(key in out, "result is missing key %r (keys: %r)" % (key, sorted(out)))
    expect(isinstance(out["lines"], list), "lines must be a list")
    expect(all(isinstance(item, str) for item in out["lines"]),
           "lines must contain only strings")
    expect(isinstance(out["decision"], str), "decision must be a string")
    expect(out["decision"].strip() != "", "decision must be a non-empty string")
    expect(isinstance(out["risk_fields"], list), "risk_fields must be a list")
    expect(all(isinstance(item, str) for item in out["risk_fields"]),
           "risk_fields must contain only strings")


def _legal_keys():
    """Discover which permission field names the module treats as known."""
    if _LEGAL_CACHE:
        return list(_LEGAL_CACHE)

    candidates = list(PROBE_KEYS)
    for attr in dir(gate):
        if attr.startswith("_"):
            continue
        try:
            value = getattr(gate, attr)
        except Exception:
            continue
        if isinstance(value, (list, tuple, set, frozenset)):
            items = list(value)
            if items and all(isinstance(item, str) for item in items):
                candidates.extend(items)

    seen = set()
    legal = []
    for key in candidates:
        if not isinstance(key, str) or not key or key in seen:
            continue
        seen.add(key)
        try:
            out = render_install_consent(
                {"name": "probe-pkg", "version": "0.0.1", "permissions": {key: "probe-value"}}
            )
        except Exception:
            continue
        if not isinstance(out, dict):
            continue
        risk = out.get("risk_fields") or []
        if key not in [str(item) for item in risk]:
            legal.append(key)

    _LEGAL_CACHE.extend(legal)
    return list(_LEGAL_CACHE)


def _consent_args(manifest):
    """Find a consent marker the gate actually honours, if one exists."""
    for key in CONSENT_KEYS:
        for value in CONSENT_VALUES:
            probed = copy.deepcopy(manifest)
            probed[key] = copy.deepcopy(value)
            try:
                if bool(_truthy(_user_consent(probed, None))):
                    return {"manifest": probed, "scan": None}
            except Exception:
                pass

            scanned = copy.deepcopy(manifest)
            probe_scan = {key: copy.deepcopy(value)}
            try:
                if bool(_truthy(_user_consent(scanned, probe_scan))):
                    return {"manifest": scanned, "scan": probe_scan}
            except Exception:
                pass
    return None


def check_truthy():
    for value in (True, 1, "true", [0], {"k": 1}):
        expect(bool(_truthy(value)), "_truthy(%r) should be truthy" % (value,))
    for value in (False, None, "", 0):
        expect(not bool(_truthy(value)), "_truthy(%r) should be falsy" % (value,))


def check_empty_permission():
    for value in (None, "", [], {}):
        expect(bool(_permission_is_empty(value)),
               "_permission_is_empty(%r) should be True" % (value,))
    for value in ("network", ["read"], {"scope": "user"}):
        expect(not bool(_permission_is_empty(value)),
               "_permission_is_empty(%r) should be False" % (value,))


def check_permission_detail():
    for value in ("network", ["read", "write"], {"scope": "user"}):
        detail = _permission_detail(value)
        expect(isinstance(detail, str),
               "_permission_detail(%r) should return str, got %s" % (value, type(detail).__name__))
        expect(detail.strip() != "", "_permission_detail(%r) should be non-empty" % (value,))


def check_iter_permissions():
    expect(list(_iter_permissions({})) == [], "_iter_permissions({}) should yield nothing")
    expect(list(_iter_permissions(None)) == [], "_iter_permissions(None) should yield nothing")
    items = list(_iter_permissions({"alpha_field": "a", "beta_field": ["b"]}))
    expect(bool(items), "_iter_permissions should yield entries for a non-empty declaration")
    text = repr(items)
    expect("alpha_field" in text and "beta_field" in text,
           "_iter_permissions did not surface every field name: %s" % (text[:200],))


def check_iter_claims():
    expect(list(_iter_claims(None)) == [], "_iter_claims(None) should yield nothing")
    expect(list(_iter_claims([])) == [], "_iter_claims([]) should yield nothing")
    claims = [
        {"id": "claim-a", "text": "no telemetry"},
        {"id": "claim-b", "text": "no network access", "verified": True},
    ]
    items = list(_iter_claims(claims))
    expect(bool(items), "_iter_claims should yield entries for a non-empty claim list")
    text = repr(items)
    expect("claim-a" in text and "claim-b" in text,
           "_iter_claims did not surface every claim id: %s" % (text[:200],))


def check_claim_state_helpers():
    probe_scan = {"claims": {"claim-a": True}}
    states = _scan_claim_states(probe_scan)
    expect(states is not None, "_scan_claim_states returned None for a claims scan")
    _scan_claim_states(None)
    _scan_claim_states({})
    _normalize_state(True)
    _normalize_state("true")
    _normalize_state(None)
    _claim_state(states, probe_scan, "claim-a")
    _claim_state(states, probe_scan, "claim-missing")


def check_render_shape():
    legal = _legal_keys()
    permissions = {"zzz_unknown_field_9f3a": "value"}
    if legal:
        permissions[legal[0]] = "probe-value"
    manifest = {"name": "demo-pkg", "version": "1.2.3", "permissions": permissions}
    out = render_install_consent(manifest)
    _assert_shape(out)
    expect(bool(out["lines"]), "expected at least one human line for a non-trivial manifest")


def check_permission_lines():
    legal = _legal_keys()
    expect(bool(legal),
           "could not identify any accepted permission field among the probed names")

    base = {"name": "pkg", "version": "1.0.0"}
    empty = render_install_consent(dict(base, permissions={}))
    _assert_shape(empty)

    first = legal[0]
    one = render_install_consent(dict(base, permissions={first: "probe-value"}))
    _assert_shape(one)
    expect(len(one["lines"]) > len(empty["lines"]),
           "declaring permission %r produced no positive human line" % (first,))

    for key in legal[:4]:
        single = render_install_consent(dict(base, permissions={key: "probe-value"}))
        expect(len(single["lines"]) > len(empty["lines"]),
               "declaring permission %r produced no positive human line" % (key,))

    if len(legal) >= 2:
        second = legal[1]
        two = render_install_consent(
            dict(base, permissions={first: "probe-value", second: ["read", "write"]})
        )
        _assert_shape(two)
        expect(len(two["lines"]) > len(one["lines"]),
               "second permission %r added no human line" % (second,))


def check_unknown_risk():
    unknown = "zzz_unknown_field_9f3a"
    out = render_install_consent(
        {"name": "pkg", "version": "1.0.0", "permissions": {unknown: "value"}}
    )
    _assert_shape(out)
    risk = [str(item) for item in out["risk_fields"]]
    expect(unknown in risk,
           "unknown permission field %r missing from risk_fields %r" % (unknown, risk))

    legal = _legal_keys()
    if legal:
        expect(legal[0] not in risk,
               "accepted permission field %r wrongly reported as risky" % (legal[0],))


def check_claims_neg():
    base = {"name": "pkg", "version": "1.0.0", "permissions": {}}
    claim = {"id": "claim-telemetry", "text": "does not collect telemetry"}

    plain = render_install_consent(copy.deepcopy(base))
    declared = render_install_consent(dict(base, claims_neg=[copy.deepcopy(claim)]))
    _assert_shape(declared)
    expect(len(declared["lines"]) > len(plain["lines"]),
           "a negative assertion produced no extra human line")

    variants = (
        {"claims": {"claim-telemetry": True}},
        {"claims": {"claim-telemetry": "verified"}},
        {"claims": {"claim-telemetry": {"state": "verified"}}},
        {"claim_states": {"claim-telemetry": "verified"}},
        {"verified_claims": ["claim-telemetry"]},
        {"claims_verified": ["claim-telemetry"]},
        {"claim_results": {"claim-telemetry": "verified"}},
    )
    for scan in variants:
        out = render_install_consent(
            dict(base, claims_neg=[copy.deepcopy(claim)]), copy.deepcopy(scan)
        )
        _assert_shape(out)
        expect(len(out["lines"]) >= len(plain["lines"]),
               "scan variant %r dropped human lines" % (sorted(scan),))


def check_default_deny():
    base = {"name": "pkg", "version": "1.0.0", "permissions": {}}
    denial = render_install_consent(copy.deepcopy(base))
    _assert_shape(denial)
    expect(denial["decision"].strip() != "", "default decision must be a non-empty string")
    expect(not bool(_truthy(_user_consent(copy.deepcopy(base), None))),
           "user consent reported although no consent input was supplied")

    grant = _consent_args(base)
    if grant is not None:
        allowed = render_install_consent(grant["manifest"], grant["scan"])
        _assert_shape(allowed)
        expect(allowed["decision"] != denial["decision"],
               "decision %r unchanged although explicit user consent was supplied"
               % (denial["decision"],))


def _rich_inputs():
    legal = _legal_keys()
    permissions = {"zzz_unknown_field_9f3a": "value"}
    if legal:
        permissions[legal[0]] = "probe-value"
    manifest = {
        "name": "pkg",
        "version": "1.0.0",
        "permissions": permissions,
        "claims_neg": [{"id": "claim-a", "text": "no telemetry"}],
    }
    scan = {"claims": {"claim-a": True}, "findings": []}
    return manifest, scan


def check_no_mutation():
    manifest, scan = _rich_inputs()
    manifest_before = copy.deepcopy(manifest)
    scan_before = copy.deepcopy(scan)
    render_install_consent(manifest, scan)
    expect(manifest == manifest_before, "render_install_consent mutated the manifest input")
    expect(scan == scan_before, "render_install_consent mutated the scan input")


def check_deterministic():
    manifest, scan = _rich_inputs()
    first = render_install_consent(copy.deepcopy(manifest), copy.deepcopy(scan))
    second = render_install_consent(copy.deepcopy(manifest), copy.deepcopy(scan))
    _assert_shape(first)
    _assert_shape(second)
    expect(json.dumps(first, sort_keys=True) == json.dumps(second, sort_keys=True),
           "two identical calls produced different results")
    expect(first["decision"] == second["decision"], "decision is not deterministic")


CHECKS = (
    ("helpers-truthy", check_truthy),
    ("helpers-empty-permission", check_empty_permission),
    ("helpers-permission-detail", check_permission_detail),
    ("helpers-iter-permissions", check_iter_permissions),
    ("helpers-iter-claims", check_iter_claims),
    ("helpers-claim-state", check_claim_state_helpers),
    ("render-shape", check_render_shape),
    ("render-permission-lines", check_permission_lines),
    ("render-unknown-risk", check_unknown_risk),
    ("render-claims-neg", check_claims_neg),
    ("render-default-deny", check_default_deny),
    ("render-no-mutation", check_no_mutation),
    ("render-deterministic", check_deterministic),
)


def main():
    failures = 0
    for name, fn in CHECKS:
        try:
            fn()
        except Exception as exc:
            failures += 1
            print("[CHECK] FAIL %s - %s" % (name, _describe(exc)))
        else:
            print("[CHECK] PASS %s" % (name,))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
