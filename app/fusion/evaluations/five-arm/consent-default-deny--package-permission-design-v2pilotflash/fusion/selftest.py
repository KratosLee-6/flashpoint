#!/usr/bin/env python3
"""Self-test for manifest_consent_gate.py.

Exercises the real code paths of the package module with small synthetic
manifests/scans built inline. Prints one line per check and exits 0 only when
every check passes.
"""

import json
import sys

try:
    import manifest_consent_gate as mcg
except Exception as _exc:  # pragma: no cover - import guard
    print(
        "[CHECK] FAIL import_manifest_consent_gate - %s: %s"
        % (type(_exc).__name__, str(_exc).replace("\n", " "))
    )
    raise SystemExit(1)


FIELDS = [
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

_CHECKS = []


def check(name):
    def _register(fn):
        _CHECKS.append((name, fn))
        return fn

    return _register


def fixture():
    """Fresh synthetic manifest + scan for every check."""
    manifest = {
        "name": "demo-pack",
        "version": "1.2.3",
        "permissions": {
            "fs:read": ["$HOME/.config/demo/**"],
            "net:out": ["api.demo.com"],
            "exec": ["python"],
            "cred:read": [],
            "env:write": [],
        },
        "claims_neg": ["reads_env", "writes_credentials"],
    }
    scan = {"verified_neg": {"reads_env": True}}
    return manifest, scan


def _lines_of(res):
    lines = res.get("lines")
    assert isinstance(lines, list), "lines is not a list: %r" % (type(lines),)
    assert lines, "lines is empty"
    for ln in lines:
        assert isinstance(ln, str), "non-string line: %r" % (ln,)
    return lines


@check("perm_to_human_all_12_fields")
def _perm_to_human():
    for field in FIELDS:
        human = mcg.perm_to_human(field)
        assert isinstance(human, str) and human.strip(), (
            "perm_to_human(%r) did not return a non-empty string: %r" % (field, human)
        )


@check("claim_to_human_nonempty")
def _claim_to_human():
    for claim in ("reads_env", "writes_credentials"):
        human = mcg.claim_to_human(claim)
        assert isinstance(human, str) and human.strip(), (
            "claim_to_human(%r) did not return a non-empty string: %r" % (claim, human)
        )


@check("render_output_structure")
def _structure():
    manifest, scan = fixture()
    res = mcg.render_install_consent(manifest, scan)
    assert isinstance(res, dict), "result is not a dict: %r" % (type(res),)
    for key in ("lines", "decision", "risk_fields"):
        assert key in res, "result is missing key %r" % (key,)
    _lines_of(res)
    decision = res["decision"]
    assert isinstance(decision, str) and decision.strip(), (
        "decision is not a non-empty string: %r" % (decision,)
    )
    risk = res["risk_fields"]
    assert isinstance(risk, (list, tuple)), "risk_fields is not a list: %r" % (type(risk),)


@check("positive_lines_declared_fields")
def _positive_lines():
    manifest, scan = fixture()
    lines = _lines_of(mcg.render_install_consent(manifest, scan))
    declared = [
        ("fs:read", "$HOME/.config/demo/**"),
        ("net:out", "api.demo.com"),
        ("exec", "python"),
    ]
    for field, value in declared:
        human = mcg.perm_to_human(field)
        hits = [ln for ln in lines if "[✓]" in ln and human in ln and value in ln]
        assert hits, "no positive consent line for %r (human=%r)" % (field, human)


@check("positive_lines_skip_empty_fields")
def _empty_fields_skipped():
    manifest, scan = fixture()
    lines = _lines_of(mcg.render_install_consent(manifest, scan))
    for field in ("cred:read", "env:write"):
        human = mcg.perm_to_human(field)
        hits = [ln for ln in lines if "[✓]" in ln and human in ln]
        assert not hits, "empty field %r produced a positive line: %r" % (field, hits)


@check("negative_verified_marker")
def _verified_marker():
    manifest, scan = fixture()
    lines = _lines_of(mcg.render_install_consent(manifest, scan))
    human = mcg.claim_to_human("reads_env")
    hits = [
        ln
        for ln in lines
        if "[✗]" in ln
        and "NOT " in ln
        and human in ln
        and "verified by static scan" in ln
    ]
    assert hits, "no verified negative line for 'reads_env' (human=%r)" % (human,)
    for ln in hits:
        assert "UNVERIFIED" not in ln, "verified line marked UNVERIFIED: %r" % (ln,)


@check("negative_unverified_marker")
def _unverified_marker():
    manifest, scan = fixture()
    lines = _lines_of(mcg.render_install_consent(manifest, scan))
    human = mcg.claim_to_human("writes_credentials")
    hits = [
        ln
        for ln in lines
        if "[!]" in ln and "NOT " in ln and human in ln and "UNVERIFIED" in ln and "your call" in ln
    ]
    assert hits, "no unverified negative line for 'writes_credentials' (human=%r)" % (human,)


@check("no_scan_marks_all_claims_unverified")
def _no_scan_branch():
    manifest, _scan = fixture()
    res = mcg.render_install_consent(manifest)
    lines = _lines_of(res)
    assert not any("[✗]" in ln for ln in lines), (
        "verified marker produced without scan results: %r" % (lines,)
    )
    for claim in manifest["claims_neg"]:
        human = mcg.claim_to_human(claim)
        hits = [ln for ln in lines if "[!]" in ln and human in ln and "UNVERIFIED" in ln]
        assert hits, "claim %r not reported as unverified without scan" % (claim,)


@check("missing_claims_neg_is_tolerated")
def _no_claims_neg():
    manifest = {
        "name": "tiny-pack",
        "version": "0.0.1",
        "permissions": {"fs:read": ["/tmp/tiny/**"], "net:out": []},
    }
    res = mcg.render_install_consent(manifest)
    lines = _lines_of(res)
    human = mcg.perm_to_human("fs:read")
    assert any("[✓]" in ln and human in ln for ln in lines), (
        "missing positive line when claims_neg absent"
    )
    assert not any("[✗]" in ln or "[!]" in ln for ln in lines), (
        "negative markers emitted with no claims_neg: %r" % (lines,)
    )


@check("unknown_permission_field_in_risk_fields")
def _unknown_field():
    manifest, scan = fixture()
    manifest["permissions"]["camera:record"] = ["front"]
    res = mcg.render_install_consent(manifest, scan)
    risk = [str(item) for item in res["risk_fields"]]
    assert any("camera:record" in item for item in risk), (
        "unknown permission field not listed in risk_fields: %r" % (risk,)
    )
    for known in ("fs:read", "net:out"):
        assert not any(item.strip() == known for item in risk), (
            "whitelisted field %r wrongly flagged as risky: %r" % (known, risk)
        )


@check("default_decision_denies_without_consent")
def _default_deny():
    manifest, _scan = fixture()
    res = mcg.render_install_consent(manifest)
    decision = res["decision"]
    assert isinstance(decision, str) and decision.strip(), (
        "decision is not a non-empty string: %r" % (decision,)
    )
    low = decision.lower()
    for bad in ("allow", "approve", "grant", "permitted"):
        assert bad not in low, "default (no consent, no scan) decision is permissive: %r" % (decision,)


@check("inputs_not_mutated")
def _immutable_inputs():
    manifest, scan = fixture()
    man_snap = json.dumps(manifest, sort_keys=True, default=str)
    scan_snap = json.dumps(scan, sort_keys=True, default=str)
    mcg.render_install_consent(manifest, scan)
    assert json.dumps(manifest, sort_keys=True, default=str) == man_snap, "manifest was mutated"
    assert json.dumps(scan, sort_keys=True, default=str) == scan_snap, "scan was mutated"
    mcg.render_install_consent(manifest)
    assert json.dumps(manifest, sort_keys=True, default=str) == man_snap, (
        "manifest mutated on the scan=None path"
    )


@check("helpers_as_list_and_is_declared")
def _helpers():
    empty = mcg._as_list(None)
    assert isinstance(empty, list) and not empty, "_as_list(None) != [] : %r" % (empty,)
    pair = mcg._as_list(["a", "b"])
    assert isinstance(pair, list) and len(pair) == 2 and "a" in pair and "b" in pair, (
        "_as_list(['a','b']) unexpected: %r" % (pair,)
    )
    single = mcg._as_list("solo")
    assert isinstance(single, list) and "solo" in single, "_as_list('solo') unexpected: %r" % (single,)
    assert not mcg._is_declared([]), "_is_declared([]) should be falsy"
    assert mcg._is_declared(["x"]), "_is_declared(['x']) should be truthy"


@check("validate_globs_tolerant")
def _validate_globs():
    probes = [
        ["$HOME/.config/demo/**"],
        [],
        ["../../etc/passwd"],
        ["/tmp/**"],
        "not-a-list",
    ]
    for probe in probes:
        mcg.validate_globs(probe)


@check("verified_neg_lookup")
def _verified_neg():
    def query(container, key):
        if container is None:
            return False
        getter = getattr(container, "get", None)
        if callable(getter):
            return bool(getter(key))
        try:
            return key in container
        except TypeError:
            return False

    scan = {"verified_neg": {"reads_env": True}}
    verified = mcg._verified_neg(scan)
    assert query(verified, "reads_env"), "_verified_neg did not surface 'reads_env': %r" % (verified,)
    none_case = mcg._verified_neg(None)
    assert not query(none_case, "reads_env"), (
        "_verified_neg(None) reported a verified claim: %r" % (none_case,)
    )


def main():
    failures = 0
    for name, fn in _CHECKS:
        try:
            fn()
        except AssertionError as exc:
            failures += 1
            reason = str(exc).replace("\n", " ").strip() or "assertion failed"
            print("[CHECK] FAIL %s - %s" % (name, reason))
        except Exception as exc:  # noqa: BLE001 - report any real crash as a failure
            failures += 1
            reason = ("%s: %s" % (type(exc).__name__, exc)).replace("\n", " ").strip()
            print("[CHECK] FAIL %s - %s" % (name, reason))
        else:
            print("[CHECK] PASS %s" % (name,))
    if failures:
        print("[CHECK] FAIL summary - %d of %d checks failed" % (failures, len(_CHECKS)))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
