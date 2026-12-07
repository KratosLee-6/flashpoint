#!/usr/bin/env python3
"""Self-test for manifest_consent_gate.py.

Calls the real gate entrypoint with small synthetic manifests and checks the
behaviour fixed by the plan: a human line for every declared non-empty
permission field, three-state negative claims backed by the static scan,
unknown keys surfaced as risk fields, and default deny without consent.

Prints one "[CHECK] ..." line per check and exits 0 only when all pass.
"""

from __future__ import annotations

import copy
import json
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

try:
    import manifest_consent_gate as gate
except Exception as exc:  # import failure is a hard fail
    print("[CHECK] FAIL import-module - %s: %s" % (type(exc).__name__, exc))
    sys.exit(1)


CANDIDATE_PERMISSIONS = (
    "filesystem", "files", "file", "fs", "disk", "paths", "path", "home",
    "network", "net", "http", "socket", "sockets", "domains", "hosts",
    "urls", "env", "environment", "environ", "secrets", "credentials",
    "shell", "subprocess", "process", "exec", "commands", "command",
    "system", "os", "read", "write", "clipboard", "browser", "memory",
    "imports", "code", "python", "packages", "ssh", "keys", "camera",
    "microphone", "logs",
)

POSITIVE_MARKS = ("✓", "✔")
NEGATIVE_MARKS = ("✗", "✖", "[!]")

DENY_MARKERS = ("DENY", "REJECT", "REFUS", "BLOCK", "NO_CONSENT", "NOT_CONSENT")
APPROVE_MARKERS = ("APPROV", "ALLOW", "GRANT", "ACCEPT", "PERMIT", "PROCEED", "OK", "YES")


# ---------------------------------------------------------------- helpers

def _manifest(**overrides):
    manifest = {
        "name": "lightpack-demo",
        "version": "1.2.3",
        "permissions": {},
        "claims_neg": [],
    }
    manifest.update(overrides)
    return manifest


def _result(manifest, scan=None):
    res = gate.render_install_consent(manifest, scan)
    if not isinstance(res, dict):
        raise AssertionError("render_install_consent must return a dict, got %r" % type(res).__name__)
    return res


def _lines(res):
    lines = res.get("lines")
    if not isinstance(lines, list):
        raise AssertionError("result['lines'] must be a list")
    return [line if isinstance(line, str) else str(line) for line in lines]


def _blob(value):
    return json.dumps(value, ensure_ascii=False, default=str)


def _deny_reason(decision, context):
    text = str(decision).strip().upper()
    if not text:
        return "%s: decision is empty" % context
    for mark in DENY_MARKERS:
        if mark in text:
            return ""
    return "%s: expected a deny decision, got %r" % (context, decision)


# ---------------------------------------------------------------- checks

def check_entrypoint():
    if not callable(getattr(gate, "render_install_consent", None)):
        return "render_install_consent is missing or not callable"
    for helper in ("perm_to_human", "claim_to_human", "_risk_fields", "_decide"):
        if not callable(getattr(gate, helper, None)):
            return "helper %r is missing or not callable" % helper
    return ""


def check_schema():
    res = _result(_manifest(permissions={"filesystem": "read $HOME/.config"}))
    for key in ("lines", "decision", "risk_fields"):
        if key not in res:
            return "result is missing key %r" % key
    lines = res["lines"]
    if not isinstance(lines, list) or not lines:
        return "result['lines'] must be a non-empty list"
    for line in lines:
        if not isinstance(line, str):
            return "result['lines'] must contain only strings, got %r" % type(line).__name__
    if not isinstance(res["decision"], str) or not res["decision"].strip():
        return "result['decision'] must be a non-empty string"
    if not isinstance(res["risk_fields"], list):
        return "result['risk_fields'] must be a list"
    return ""


def check_header():
    manifest = _manifest(permissions={"filesystem": "read $HOME/.config"})
    text = "\n".join(_lines(_result(manifest)))
    if manifest["name"] not in text:
        return "package name is missing from the consent text"
    if manifest["version"] not in text:
        return "package version is missing from the consent text"
    return ""


def check_positive_lines():
    permissions = dict((key, "probe-target") for key in CANDIDATE_PERMISSIONS)
    lines = _lines(_result(_manifest(permissions=permissions)))
    positive = [line for line in lines if any(mark in line for mark in POSITIVE_MARKS)]
    if not positive:
        return "no positive human line for declared non-empty permission fields"
    if not any("probe-target" in line for line in positive):
        return "positive line does not carry the declared permission detail"
    return ""


def check_skip_empty():
    for empty in ("", None, [], {}):
        permissions = dict((key, copy.deepcopy(empty)) for key in CANDIDATE_PERMISSIONS)
        lines = _lines(_result(_manifest(permissions=permissions)))
        extra = [line for line in lines if any(mark in line for mark in POSITIVE_MARKS)]
        if extra:
            return "falsy permission value %r produced a positive line: %r" % (empty, extra[0])
    return ""


def check_negative_verified():
    claim = "read the SSH private key"
    lines = _lines(_result(_manifest(claims_neg=[claim]), {"verified_neg": {claim: True}}))
    hits = [line for line in lines if "verified by static scan" in line.lower()]
    if not hits:
        return "verified negative claim is missing the 'verified by static scan' annotation"
    if not any(any(mark in line for mark in NEGATIVE_MARKS) for line in hits):
        return "verified negative claim line lacks the negative marker"
    return ""


def check_negative_unverified():
    claim = "read the SSH private key"
    lines = _lines(_result(_manifest(claims_neg=[claim]), {"verified_neg": {}}))
    hits = [line for line in lines if "unverified" in line.lower()]
    if not hits:
        return "unverified negative claim is missing the UNVERIFIED annotation"
    if not any(any(mark in line for mark in NEGATIVE_MARKS) for line in hits):
        return "unverified negative claim line lacks the negative marker"
    return ""


def check_negative_two_forms():
    claim = "read the SSH private key"
    manifest = _manifest(claims_neg=[claim])
    verified = [
        line
        for line in _lines(_result(copy.deepcopy(manifest), {"verified_neg": {claim: True}}))
        if any(mark in line for mark in NEGATIVE_MARKS) or "verified" in line.lower()
    ]
    unverified = [
        line
        for line in _lines(_result(copy.deepcopy(manifest), {"verified_neg": {}}))
        if any(mark in line for mark in NEGATIVE_MARKS) or "verified" in line.lower()
    ]
    if not verified:
        return "no negative line rendered for a scan-verified claim"
    if not unverified:
        return "no negative line rendered for a scan-unverified claim"
    if verified == unverified:
        return "verified and unverified claims render identically"
    return ""


def check_risk_fields():
    bogus = "zzz_bogus_permission_xyz"
    res = _result(_manifest(permissions={bogus: "do something odd"}))
    blob = _blob(res.get("risk_fields"))
    if bogus not in blob:
        return "unknown permission key %r missing from risk_fields: %s" % (bogus, blob)
    return ""


def check_clean_manifest():
    claim = "read the SSH private key"
    manifest = _manifest(permissions={"filesystem": "read $HOME/.config"}, claims_neg=[claim])
    blob = _blob(_result(manifest, {"verified_neg": {claim: True}}).get("risk_fields"))
    for key in ("name", "version", "permissions", "claims_neg"):
        if key in blob:
            return "standard manifest key %r wrongly listed in risk_fields: %s" % (key, blob)
    return ""


def check_default_deny():
    manifest = _manifest(permissions={"filesystem": "read $HOME/.config"})
    reason = _deny_reason(_result(manifest, None).get("decision"), "no scan and no consent")
    if reason:
        return reason
    res = gate.render_install_consent(manifest)
    if not isinstance(res, dict):
        return "render_install_consent without scan must still return a dict"
    return _deny_reason(res.get("decision"), "scan argument omitted")


def check_critical():
    manifest = _manifest(permissions={"filesystem": "read $HOME/.config"})
    scan = {"critical": [{"kind": "overscope", "desc": "reads ~/.ssh/id_rsa"}], "verified_neg": {}}
    decision = str(_result(manifest, scan).get("decision", "")).strip().upper()
    if not decision:
        return "decision is empty for a critical scan result"
    for mark in APPROVE_MARKERS:
        if mark in decision:
            return "critical out-of-scope finding was approved: %r" % decision
    return ""


def check_no_mutation():
    claim = "read the SSH private key"
    manifest = _manifest(
        permissions={"filesystem": "read $HOME/.config", "zzz_bogus": "x"},
        claims_neg=[claim],
    )
    scan = {"verified_neg": {claim: True}, "critical": []}
    manifest_before = copy.deepcopy(manifest)
    scan_before = copy.deepcopy(scan)
    gate.render_install_consent(manifest, scan)
    gate.render_install_consent(manifest, None)
    if manifest != manifest_before:
        return "manifest was modified by render_install_consent"
    if scan != scan_before:
        return "scan was modified by render_install_consent"
    return ""


def check_deterministic():
    claim = "read the SSH private key"
    manifest = _manifest(permissions={"filesystem": "read $HOME/.config"}, claims_neg=[claim])
    first = _result(copy.deepcopy(manifest), {"verified_neg": {claim: True}})
    second = _result(copy.deepcopy(manifest), {"verified_neg": {claim: True}})
    if first != second:
        return "two identical calls produced different results"
    return ""


def check_helpers():
    human_perm = gate.perm_to_human("filesystem")
    if not isinstance(human_perm, str) or not human_perm.strip():
        return "perm_to_human must return a non-empty string"
    human_claim = gate.claim_to_human("read the SSH private key")
    if not isinstance(human_claim, str) or not human_claim.strip():
        return "claim_to_human must return a non-empty string"
    text = gate._as_text(["a", "b"])
    if not isinstance(text, str):
        return "_as_text must return a string"
    if not isinstance(gate._negative_claims(_manifest(claims_neg=["x"])), list):
        return "_negative_claims must return a list"
    if not isinstance(gate._risk_fields(_manifest()), list):
        return "_risk_fields must return a list"
    return ""


# ---------------------------------------------------------------- runner

CHECKS = (
    ("entrypoint-and-helpers", check_entrypoint),
    ("result-schema", check_schema),
    ("consent-header", check_header),
    ("positive-permission-lines", check_positive_lines),
    ("empty-permission-skipped", check_skip_empty),
    ("negative-claim-verified", check_negative_verified),
    ("negative-claim-unverified", check_negative_unverified),
    ("negative-claim-two-forms", check_negative_two_forms),
    ("risk-field-unknown-key", check_risk_fields),
    ("risk-field-clean-manifest", check_clean_manifest),
    ("default-deny-no-scan", check_default_deny),
    ("critical-scan-not-approved", check_critical),
    ("inputs-not-mutated", check_no_mutation),
    ("deterministic-output", check_deterministic),
    ("humanizers", check_helpers),
)


def main():
    failures = 0
    for name, func in CHECKS:
        try:
            reason = func() or ""
        except AssertionError as exc:
            reason = str(exc) or "assertion failed"
        except Exception as exc:  # noqa: BLE001 - any crash is a check failure
            reason = "%s: %s" % (type(exc).__name__, exc)
        reason = " ".join(str(reason).split())
        if reason:
            failures += 1
            print("[CHECK] FAIL %s - %s" % (name, reason))
        else:
            print("[CHECK] PASS %s" % name)
        sys.stdout.flush()
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
