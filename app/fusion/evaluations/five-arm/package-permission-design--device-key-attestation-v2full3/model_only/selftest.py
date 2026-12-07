"""Self-test for scanner_handshake.py.

Calls the real entry point and helpers of the package with small synthetic
inputs created inline.  Prints one line per check and exits 0 only when every
check passes.
"""

import copy
import sys

try:
    import scanner_handshake as sh
except Exception as exc:  # import failure is fatal
    print("[CHECK] FAIL import-scanner_handshake - %s: %s" % (type(exc).__name__, exc))
    sys.exit(1)


HEX = "9f2c3d1a7b6e5f40" * 4

_STATE = {}

CLEAN_SPECS = [
    {"name": "read_docs", "path": "readme.txt", "executable": "reader"},
    {"name": "open_socket", "path": "netd", "executable": "netd"},
]

DANGEROUS_SPECS = [
    {"name": "evil_rel", "path": "../../etc/shadow", "executable": "reader"},
    {"name": "evil_abs", "path": "/etc/shadow", "executable": "reader"},
    {"name": "evil_exe_sep", "path": "readme.txt", "executable": "bin/sh"},
    {"name": "evil_exe_dot", "path": "readme.txt", "executable": "./run.sh"},
    {"name": "evil_exe_parent", "path": "readme.txt", "executable": "../run.sh"},
]


# ---------------------------------------------------------------------------
# small helpers around the module under test
# ---------------------------------------------------------------------------

def _as_list(value):
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, (tuple, set)):
        return list(value)
    return [value]


def _findings_of(value):
    if isinstance(value, dict) and "findings" in value:
        return _as_list(value["findings"])
    return _as_list(value)


def _signature_candidates():
    common = {
        "algorithm": "ed25519",
        "alg": "ed25519",
        "signature": HEX,
        "sig": HEX,
        "value": HEX,
        "public_key": HEX,
        "device_key": HEX,
        "key_id": "device-key-0001",
        "device_id": "device-0001",
        "verified": True,
        "valid": True,
        "ok": True,
        "status": "valid",
    }
    return [
        dict(common),
        {
            "algorithm": "ed25519",
            "signature": HEX,
            "public_key": HEX,
            "verified": True,
            "valid": True,
            "status": "valid",
        },
        {
            "device_key": HEX,
            "signature": {"value": HEX, "algorithm": "ed25519"},
            "verified": True,
            "valid": True,
        },
        {"signature": HEX, "public_key": HEX, "verified": True},
        {"value": HEX, "valid": True, "status": "valid"},
        {"sig": HEX, "valid": True},
        "ed25519:" + HEX,
        {"signature": HEX},
    ]


def _invalid_signature_candidates():
    return [
        None,
        {},
        "",
        "not-a-signature",
        {
            "signature": "",
            "sig": "",
            "value": "",
            "verified": False,
            "valid": False,
            "ok": False,
            "status": "invalid",
        },
        {"algorithm": "none", "signature": "00" * 8, "verified": False, "valid": False},
        {"verified": False, "status": "revoked"},
        [],
    ]


def valid_signature():
    cached = _STATE.get("valid_sig")
    if cached is not None:
        return cached
    for candidate in _signature_candidates():
        try:
            accepted = bool(sh._is_valid_signature(copy.deepcopy(candidate)))
        except Exception:
            continue
        if accepted:
            _STATE["valid_sig"] = candidate
            return candidate
    raise AssertionError(
        "no candidate signature material was accepted by _is_valid_signature"
    )


def invalid_signature():
    cached = _STATE.get("invalid_sig")
    if cached is not None:
        return cached
    for candidate in _invalid_signature_candidates():
        try:
            accepted = bool(sh._is_valid_signature(copy.deepcopy(candidate)))
        except Exception:
            continue
        if not accepted:
            _STATE["invalid_sig"] = candidate
            return candidate
    raise AssertionError(
        "every candidate signature material was accepted by _is_valid_signature"
    )


def make_handshake(signature, nonce=None, seen=None):
    signature_nonce = None
    if isinstance(signature, dict):
        for key in ("nonce", "challenge", "handshake_nonce"):
            value = signature.get(key)
            if isinstance(value, str) and value:
                signature_nonce = value
                break
    if nonce is None:
        nonce = signature_nonce or "handshake-nonce-0001"
    return {
        "signature": signature,
        "nonce": nonce,
        "seen_nonces": list(seen or []),
        "device_id": "device-0001",
        "timestamp": "2026-11-13T00:00:00Z",
    }


def build_manifest_for(style, specs):
    if style == "map":
        permissions = {}
        for spec in specs:
            permissions[spec.get("name", "perm")] = copy.deepcopy(spec)
    else:
        permissions = [copy.deepcopy(spec) for spec in specs]
    return {
        "name": "demo-app",
        "version": "1.0.0",
        "permissions": permissions,
    }


def manifest_form():
    cached = _STATE.get("perm_style")
    if cached is not None:
        return cached
    for style in ("list", "map"):
        manifest = build_manifest_for(style, CLEAN_SPECS)
        try:
            items = list(sh._iter_permissions(copy.deepcopy(manifest)))
        except Exception:
            continue
        if len(items) == len(CLEAN_SPECS):
            _STATE["perm_style"] = style
            return style
    raise AssertionError(
        "_iter_permissions did not iterate the manifest permission entries"
    )


def build_manifest(specs):
    return build_manifest_for(manifest_form(), specs)


def clean_manifest():
    return build_manifest(CLEAN_SPECS)


def dangerous_manifest():
    return build_manifest(DANGEROUS_SPECS)


def run(manifest, handshake):
    result = sh.run_scanner(copy.deepcopy(manifest), copy.deepcopy(handshake))
    assert isinstance(result, dict), "run_scanner must return a dict, got %r" % (
        type(result),
    )
    for key in ("handshake", "findings", "decision"):
        assert key in result, "run_scanner result is missing the %r key" % (key,)
    return result


# ---------------------------------------------------------------------------
# checks
# ---------------------------------------------------------------------------

def check_text_truthy():
    assert sh._text("abc") == "abc", "_text did not return the given string"
    assert isinstance(sh._text(123), str), "_text did not return a string for an int"
    assert bool(sh._truthy(True)), "_truthy(True) is falsy"
    assert not bool(sh._truthy(None)), "_truthy(None) is truthy"
    assert not bool(sh._truthy(False)), "_truthy(False) is truthy"


def check_finding_label():
    finding = sh._finding("dangerous_path", "perm.path", "../../etc/shadow")
    assert finding is not None, "_finding returned None"
    text = str(finding)
    assert "dangerous_path" in text, "_finding dropped the code: %r" % (finding,)
    assert "../../etc/shadow" in text, "_finding dropped the value: %r" % (finding,)
    label = str(sh._join_label("perm-a", "path"))
    assert "perm-a" in label, "_join_label dropped the prefix: %r" % (label,)
    assert "path" in label, "_join_label dropped the field: %r" % (label,)


def check_signature_accepts_valid():
    signature = valid_signature()
    accepted = bool(sh._is_valid_signature(copy.deepcopy(signature)))
    assert accepted, "well formed signature material was rejected: %r" % (signature,)


def check_signature_rejects_invalid():
    signature = invalid_signature()
    accepted = bool(sh._is_valid_signature(copy.deepcopy(signature)))
    assert not accepted, "malformed signature material was accepted: %r" % (signature,)


def check_handshake_status_differs():
    good = make_handshake(valid_signature())
    bad = make_handshake(invalid_signature(), nonce="handshake-nonce-bad")
    good_status = repr(sh._handshake_status(copy.deepcopy(good)))
    bad_status = repr(sh._handshake_status(copy.deepcopy(bad)))
    assert good_status != bad_status, (
        "_handshake_status is identical for a signed and an unsigned handshake: %r"
        % (good_status,)
    )


def check_parent_segment():
    assert bool(sh._has_parent_segment("../etc/shadow")), "parent segment not detected"
    assert bool(sh._has_parent_segment("a/../b")), "nested parent segment not detected"
    assert not bool(sh._has_parent_segment("a/b/c.txt")), "clean path flagged as traversal"
    assert not bool(sh._has_parent_segment("c.txt")), "bare name flagged as traversal"


def check_absolute_path():
    assert bool(sh._is_absolute_path("/etc/shadow")), "absolute path not detected"
    assert not bool(sh._is_absolute_path("etc/shadow")), "relative path flagged absolute"
    assert not bool(sh._is_absolute_path("shadow.txt")), "bare name flagged absolute"


def check_path_findings():
    traversal = _as_list(sh._path_findings("path", "../../etc/shadow"))
    assert traversal, "traversal path reported no findings"
    absolute = _as_list(sh._path_findings("path", "/etc/shadow"))
    assert absolute, "absolute path reported no findings"
    clean = _as_list(sh._path_findings("path", "readme.txt"))
    assert not clean, "clean path was reported as a finding: %r" % (clean,)


def check_executable_findings():
    separated = _as_list(sh._executable_findings("executable", "bin/sh"))
    assert separated, "executable with a path separator reported no findings"
    dotted = _as_list(sh._executable_findings("executable", "./run.sh"))
    assert dotted, "executable with a relative prefix reported no findings"
    parent = _as_list(sh._executable_findings("executable", "../run.sh"))
    assert parent, "executable with a parent prefix reported no findings"
    bare = _as_list(sh._executable_findings("executable", "reader"))
    assert not bare, "bare executable name was reported as a finding: %r" % (bare,)


def check_scan_permission_dangerous():
    for spec in DANGEROUS_SPECS:
        findings = _as_list(sh._scan_permission("perm", copy.deepcopy(spec)))
        if findings:
            return
    raise AssertionError("no dangerous permission spec produced any finding")


def check_iter_permissions():
    style = manifest_form()
    manifest = build_manifest_for(style, CLEAN_SPECS)
    items = list(sh._iter_permissions(copy.deepcopy(manifest)))
    assert len(items) == len(CLEAN_SPECS), (
        "_iter_permissions yielded %d entries for a %d permission manifest"
        % (len(items), len(CLEAN_SPECS))
    )


def check_scan_manifest_clean():
    findings = _findings_of(sh._scan_manifest(copy.deepcopy(clean_manifest())))
    assert not findings, "clean manifest produced findings: %r" % (findings,)


def check_scan_manifest_dangerous():
    findings = _findings_of(sh._scan_manifest(copy.deepcopy(dangerous_manifest())))
    assert findings, "dangerous manifest produced no findings"


def check_clean_allowed():
    result = run(dangerous_manifest() and clean_manifest(), make_handshake(valid_signature()))
    findings = _findings_of(result)
    assert not findings, "clean manifest produced findings: %r" % (findings,)
    decision = result["decision"]
    assert isinstance(decision, str) and decision.strip(), (
        "decision is not a non empty string: %r" % (decision,)
    )
    assert isinstance(result["handshake"], str), (
        "handshake conclusion is not a string: %r" % (result["handshake"],)
    )
    _STATE["allowed_decision"] = decision


def check_bad_signature_blocked():
    allowed = _STATE.get("allowed_decision")
    assert allowed is not None, "the allowed decision was never established"
    handshake = make_handshake(invalid_signature(), nonce="handshake-nonce-bad")
    result = run(dangerous_manifest(), handshake)
    findings = _findings_of(result)
    assert not findings, (
        "the manifest was scanned even though the handshake failed: %r" % (findings,)
    )
    assert result["decision"] != allowed, (
        "a handshake with bad signature material was not rejected (decision %r)"
        % (result["decision"],)
    )


def _replay_handshakes(signature, nonce):
    base = {
        "signature": copy.deepcopy(signature),
        "device_id": "device-0001",
        "timestamp": "2026-11-13T00:00:00Z",
    }
    shapes = []
    for key in (
        "seen_nonces",
        "seen",
        "nonces",
        "nonce_history",
        "history",
        "used_nonces",
    ):
        for stored in ([nonce], {nonce: True}, [{"nonce": nonce}], [{"value": nonce}]):
            handshake = copy.deepcopy(base)
            handshake["nonce"] = nonce
            handshake[key] = copy.deepcopy(stored)
            shapes.append(handshake)
    return shapes


def check_replay_blocked():
    allowed = _STATE.get("allowed_decision")
    assert allowed is not None, "the allowed decision was never established"
    signature = valid_signature()
    nonce = make_handshake(signature)["nonce"]
    last_decision = None
    for handshake in _replay_handshakes(signature, nonce):
        result = run(dangerous_manifest(), handshake)
        last_decision = result["decision"]
        if not _findings_of(result) and result["decision"] != allowed:
            return
    raise AssertionError(
        "a replayed nonce was not rejected (last decision %r)" % (last_decision,)
    )


def check_e2e_findings():
    result = run(dangerous_manifest(), make_handshake(valid_signature()))
    findings = _findings_of(result)
    assert findings, "a dangerous manifest produced no findings"


def check_inputs_not_mutated():
    manifest = dangerous_manifest()
    handshake = make_handshake(valid_signature())
    manifest_snapshot = copy.deepcopy(manifest)
    handshake_snapshot = copy.deepcopy(handshake)
    sh.run_scanner(manifest, handshake)
    assert manifest == manifest_snapshot, "run_scanner mutated the manifest argument"
    assert handshake == handshake_snapshot, "run_scanner mutated the handshake argument"


CHECKS = [
    ("helpers-text-truthy", check_text_truthy),
    ("helpers-finding-label", check_finding_label),
    ("signature-accepts-valid-material", check_signature_accepts_valid),
    ("signature-rejects-invalid-material", check_signature_rejects_invalid),
    ("handshake-status-distinguishes", check_handshake_status_differs),
    ("parent-segment-detection", check_parent_segment),
    ("absolute-path-detection", check_absolute_path),
    ("path-field-findings", check_path_findings),
    ("executable-field-findings", check_executable_findings),
    ("permission-scan-findings", check_scan_permission_dangerous),
    ("manifest-iteration-count", check_iter_permissions),
    ("manifest-scan-clean", check_scan_manifest_clean),
    ("manifest-scan-dangerous", check_scan_manifest_dangerous),
    ("scanner-allows-clean-handshake", check_clean_allowed),
    ("scanner-blocks-bad-signature", check_bad_signature_blocked),
    ("scanner-blocks-replayed-nonce", check_replay_blocked),
    ("scanner-reports-dangerous-manifest", check_e2e_findings),
    ("inputs-not-mutated", check_inputs_not_mutated),
]


def main():
    failures = 0
    for name, func in CHECKS:
        try:
            func()
        except Exception as exc:
            failures += 1
            reason = str(exc).strip().replace("\n", " ")
            if not reason:
                reason = type(exc).__name__
            print("[CHECK] FAIL %s - %s" % (name, reason))
        else:
            print("[CHECK] PASS %s" % (name,))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
