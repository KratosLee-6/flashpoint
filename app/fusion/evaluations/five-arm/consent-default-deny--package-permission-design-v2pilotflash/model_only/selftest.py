"""Self-test for the install-consent gate package (manifest_consent_gate).

Every check drives the real code paths with small synthetic inputs created
inline and prints exactly one line per check:

    [CHECK] PASS <name>
    [CHECK] FAIL <name> - <reason>

Exit code 0 means all checks passed, 1 means at least one failed.
"""

import copy
import sys

try:
    import manifest_consent_gate as mcg
except Exception as exc:  # pragma: no cover - import guard
    print("[CHECK] FAIL import-manifest-consent-gate - %s: %s" % (type(exc).__name__, exc))
    raise SystemExit(1)


_DENY_TOKENS = (
    "deni", "reject", "block", "refus", "forbid", "declin", "disallow",
    "no_", "stop", "hold",
)

_STATUS_CANDIDATES = (
    "violated", "violation", "failed", "fail", "false", "no", "denied",
    "mismatch", "contradicted", "refuted", "bad", "error", "unmet",
    "verified", "ok", "pass", "passed", "true", "yes", "confirmed",
    "clean", "met", "unverified", "unknown", "unchecked", "missing",
    "absent", "pending", True, False,
)

_SCAN_KINDS = (
    "flat",
    "nested-claims",
    "nested-claim-status",
    "nested-claims-neg",
    "nested-assertions",
    "nested-results",
    "nested-status",
    "nested-verified",
    "claims-nested-status",
    "violations-list",
)


def _reason(exc):
    """Turn any exception into a single-line reason string."""
    if isinstance(exc, AssertionError):
        text = str(exc) or "assertion failed"
    else:
        text = "%s: %s" % (type(exc).__name__, exc)
    text = " ".join(str(text).split())
    return text or "unknown failure"


def _call(manifest, scan=None):
    """Call the entrypoint on defensive copies and validate the envelope."""
    safe_manifest = copy.deepcopy(manifest)
    safe_scan = copy.deepcopy(scan) if scan is not None else None
    out = mcg.render_install_consent(safe_manifest, safe_scan)
    if not isinstance(out, dict):
        raise AssertionError("render_install_consent must return a dict, got %r" % (type(out).__name__,))
    for key in ("lines", "decision", "risk_fields"):
        if key not in out:
            raise AssertionError("result is missing key %r (keys: %r)" % (key, sorted(out)))
    return out


def _scan_variant(kind, claim, value):
    """Build one plausible scan payload for the given container shape."""
    if kind == "flat":
        return {claim: value}
    if kind == "nested-claims":
        return {"claims": {claim: value}}
    if kind == "nested-claim-status":
        return {"claim_status": {claim: value}}
    if kind == "nested-claims-neg":
        return {"claims_neg": {claim: value}}
    if kind == "nested-assertions":
        return {"assertions": {claim: value}}
    if kind == "nested-results":
        return {"results": {claim: value}}
    if kind == "nested-status":
        return {"status": {claim: value}}
    if kind == "nested-verified":
        return {"verified": {claim: value}}
    if kind == "claims-nested-status":
        return {"claims": {claim: {"status": value}}}
    if kind == "violations-list":
        return {"violations": [claim]}
    return None


def _status_pool():
    """Collect raw and normalised status spellings understood by the module."""
    pool = []
    for candidate in _STATUS_CANDIDATES:
        try:
            normalised = mcg._normalise_status(candidate)
        except Exception:
            normalised = None
        for value in (candidate, normalised):
            if value is None:
                continue
            if value not in pool:
                pool.append(value)
    return pool


# ---------------------------------------------------------------------------
# checks
# ---------------------------------------------------------------------------


def check_returns_shape():
    out = mcg.render_install_consent({})
    if not isinstance(out, dict):
        raise AssertionError("expected dict, got %r" % (type(out).__name__,))
    for key in ("lines", "decision", "risk_fields"):
        if key not in out:
            raise AssertionError("empty manifest result missing key %r" % (key,))
    if not isinstance(out["lines"], list):
        raise AssertionError("lines must be a list, got %r" % (type(out["lines"]).__name__,))
    for line in out["lines"]:
        if not isinstance(line, str) or not line.strip():
            raise AssertionError("lines must hold non-empty strings, got %r" % (line,))
    if not isinstance(out["risk_fields"], list):
        raise AssertionError("risk_fields must be a list, got %r" % (type(out["risk_fields"]).__name__,))
    for field in out["risk_fields"]:
        if not isinstance(field, str):
            raise AssertionError("risk_fields must hold strings, got %r" % (field,))
    if not isinstance(out["decision"], str) or not out["decision"].strip():
        raise AssertionError("decision must be a non-empty string, got %r" % (out["decision"],))


def check_no_permissions_no_lines():
    out = _call({"name": "demo", "version": "0.0.1", "permissions": {}})
    if out["lines"]:
        raise AssertionError("empty permission set produced consent lines: %r" % (out["lines"],))


def check_permission_fields_have_lines():
    permissions = {
        "network": "outbound to api.example.com",
        "filesystem": "read ~/.config/demo",
        "shell": "git status only",
    }
    manifest = {"name": "demo", "version": "1.2.3", "permissions": permissions}
    out = _call(manifest)
    risky = set()
    for risk in out["risk_fields"]:
        for field in permissions:
            if field in risk:
                risky.add(field)
    legal = [field for field in permissions if field not in risky]
    if not legal:
        raise AssertionError(
            "every declared permission field was flagged as unknown: %r" % (out["risk_fields"],)
        )
    if len(out["lines"]) < len(legal):
        raise AssertionError(
            "expected at least %d consent lines for %r, got %d: %r"
            % (len(legal), legal, len(out["lines"]), out["lines"])
        )


def check_empty_permission_values_skipped():
    manifest = {
        "name": "demo",
        "version": "1.0.0",
        "permissions": {"network": "", "filesystem": None, "shell": []},
    }
    out = _call(manifest)
    if out["lines"]:
        raise AssertionError("empty permission values produced consent lines: %r" % (out["lines"],))


def check_negative_claim_line():
    base = {"name": "demo", "version": "1.0.0", "permissions": {"network": "outbound"}}
    with_claims = copy.deepcopy(base)
    with_claims["claims_neg"] = {"no_network_egress": True, "no_shell": True}
    base_lines = _call(base)["lines"]
    claim_lines = _call(with_claims)["lines"]
    if len(claim_lines) <= len(base_lines):
        raise AssertionError(
            "claims_neg added no consent lines (%d -> %d)" % (len(base_lines), len(claim_lines))
        )


def check_claim_labels_distinct():
    statuses = []
    for candidate in _STATUS_CANDIDATES:
        try:
            normalised = mcg._normalise_status(candidate)
        except Exception:
            normalised = None
        if normalised is None:
            continue
        if normalised not in statuses:
            statuses.append(normalised)
    if len(statuses) < 2:
        raise AssertionError(
            "_normalise_status recognised %d distinct states: %r" % (len(statuses), statuses)
        )
    labels = {}
    for status in statuses:
        label = mcg._claim_label(status)
        if not isinstance(label, str) or not label.strip():
            raise AssertionError("_claim_label(%r) returned no text" % (status,))
        labels[status] = label
    if len(set(labels.values())) != len(labels):
        raise AssertionError("distinct claim states share one annotation: %r" % (labels,))


def check_claims_two_states():
    claim = "no_network_egress"
    manifest = {
        "name": "demo",
        "version": "2.0.0",
        "permissions": {"network": "outbound to api.example.com"},
        "claims_neg": {claim: True},
    }
    baseline = _call(manifest)["lines"]
    if not baseline:
        raise AssertionError("a negative claim produced no consent lines")

    values = _status_pool()
    if not values:
        values = ["violated", "failed", "verified"]

    tried = 0
    differences = 0
    seen = set()
    for kind in _SCAN_KINDS:
        for value in values:
            scan = _scan_variant(kind, claim, value)
            if scan is None:
                continue
            signature = repr(scan)
            if signature in seen:
                continue
            seen.add(signature)
            tried += 1
            lines = _call(manifest, scan)["lines"]
            if lines != baseline:
                differences += 1
    if not differences:
        raise AssertionError(
            "no scanned claim status changed the annotation across %d scan variants" % (tried,)
        )


def check_unknown_field_flagged():
    bogus = "zzz_bogus_xyz"
    manifest = {
        "name": "demo",
        "version": "1.0.0",
        "permissions": {"network": "outbound", bogus: "sneaky"},
        bogus: "sneaky",
    }
    out = _call(manifest)
    if not any(bogus in risk for risk in out["risk_fields"]):
        raise AssertionError(
            "unknown field %r missing from risk_fields %r" % (bogus, out["risk_fields"])
        )


def check_default_deny():
    manifest = {
        "name": "demo",
        "version": "1.0.0",
        "permissions": {"network": "outbound to api.example.com"},
    }
    out = mcg.render_install_consent(copy.deepcopy(manifest))
    decision = out.get("decision")
    if not isinstance(decision, str) or not decision.strip():
        raise AssertionError("decision must be a non-empty string, got %r" % (decision,))
    lowered = decision.lower()
    if not any(token in lowered for token in _DENY_TOKENS):
        raise AssertionError(
            "decision %r does not look like a denial without scan data or consent" % (decision,)
        )


def check_inputs_not_mutated():
    manifest = {
        "name": "demo",
        "version": "3.1.4",
        "permissions": {"network": "outbound", "filesystem": "read ~/.config/demo"},
        "claims_neg": {"no_shell": True},
        "zzz_bogus_xyz": "sneaky",
    }
    scan = {"claims": {"no_shell": "violated"}, "violations": ["no_shell"]}
    manifest_before = copy.deepcopy(manifest)
    scan_before = copy.deepcopy(scan)
    mcg.render_install_consent(manifest, scan)
    if manifest != manifest_before:
        raise AssertionError("manifest was mutated: %r != %r" % (manifest, manifest_before))
    if scan != scan_before:
        raise AssertionError("scan was mutated: %r != %r" % (scan, scan_before))


def check_deterministic():
    manifest = {
        "name": "demo",
        "version": "1.0.0",
        "permissions": {"network": "outbound"},
        "claims_neg": {"no_shell": True},
    }
    scan = {"claims": {"no_shell": "violated"}}
    first = mcg.render_install_consent(copy.deepcopy(manifest), copy.deepcopy(scan))
    second = mcg.render_install_consent(copy.deepcopy(manifest), copy.deepcopy(scan))
    if first != second:
        raise AssertionError("two identical calls returned different results")


def check_helper_helpers():
    if not mcg._is_empty(None):
        raise AssertionError("_is_empty(None) should be truthy")
    if mcg._is_empty("read ~/.config/demo"):
        raise AssertionError("_is_empty(non-empty string) should be falsy")
    detail = mcg._permission_detail("outbound to api.example.com")
    if not isinstance(detail, str) or not detail.strip():
        raise AssertionError("_permission_detail returned no text")
    line = mcg._permission_line("network", "outbound to api.example.com")
    if not isinstance(line, str) or not line.strip():
        raise AssertionError("_permission_line returned no text")
    if "network" not in line.lower():
        raise AssertionError("_permission_line dropped the field name: %r" % (line,))
    items = list(mcg._iter_permission_items({"permissions": {"network": "outbound"}}))
    if not items:
        raise AssertionError("_iter_permission_items yielded nothing for a declared permission")
    for pair in items:
        if not isinstance(pair, tuple) or len(pair) != 2:
            raise AssertionError("_iter_permission_items must yield (field, value) pairs, got %r" % (pair,))


_CHECKS = (
    ("returns-shape", check_returns_shape),
    ("no-permissions-no-lines", check_no_permissions_no_lines),
    ("permission-fields-have-lines", check_permission_fields_have_lines),
    ("empty-permission-values-skipped", check_empty_permission_values_skipped),
    ("negative-claim-line", check_negative_claim_line),
    ("claim-labels-distinct", check_claim_labels_distinct),
    ("claims-two-states", check_claims_two_states),
    ("unknown-field-flagged", check_unknown_field_flagged),
    ("default-deny-without-consent", check_default_deny),
    ("inputs-not-mutated", check_inputs_not_mutated),
    ("deterministic-output", check_deterministic),
    ("helper-contracts", check_helper_helpers),
)


def main():
    failed = 0
    for name, func in _CHECKS:
        try:
            func()
        except BaseException as exc:  # noqa: BLE001 - every failure mode is reported
            failed += 1
            print("[CHECK] FAIL %s - %s" % (name, _reason(exc)))
        else:
            print("[CHECK] PASS %s" % (name,))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
