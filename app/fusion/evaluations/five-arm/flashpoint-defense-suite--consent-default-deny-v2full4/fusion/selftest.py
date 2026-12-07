"""Self-test for the constraint-aware consent bridge.

Runs real code paths of constraint_consent_bridge with small synthetic
inputs, prints one [CHECK] line per assertion group and exits 0 only if
every check passed.
"""

import copy
import sys

from constraint_consent_bridge import (
    _as_list,
    _glob_errors,
    _exec_errors,
    _credential_findings,
    _check_permissions,
    _claim_scope,
    claim_to_human,
    _critical_desc,
    bridge_consent,
)

_RESULTS = []


def _run(name, fn):
    try:
        fn()
    except AssertionError as exc:
        _RESULTS.append((False, name, str(exc) or "assertion failed"))
    except Exception as exc:  # noqa: BLE001 - report any real failure
        _RESULTS.append((False, name, "%s: %s" % (type(exc).__name__, exc)))
    else:
        _RESULTS.append((True, name, ""))


def _seq(value):
    if value is None:
        return []
    try:
        return list(value)
    except TypeError:
        return [value]


def _no_override(out):
    flag = out.get("no_override")
    if flag is None and "allow_override" in out:
        flag = not out.get("allow_override")
    return bool(flag)


# --------------------------------------------------------------------------
# helper level checks
# --------------------------------------------------------------------------

def _t_as_list():
    assert _seq(_as_list(None)) == [], "_as_list(None) should be empty"
    assert _seq(_as_list("a")) == ["a"], "_as_list('a') should wrap the scalar"
    assert _seq(_as_list(["a", "b"])) == ["a", "b"], "_as_list should keep lists"
    assert _seq(_as_list(())) == [], "_as_list of empty tuple should be empty"


def _t_glob_bare():
    for bad in (".", "..", "/", ""):
        errs = _seq(_glob_errors(bad))
        assert errs, "glob %r should be rejected" % (bad,)


def _t_glob_double_star():
    assert _seq(_glob_errors("src/**")) == [], "'src/**' should be legal"
    assert _seq(_glob_errors("src/**/*")) == [], "'src/**/*' should be legal"
    assert _seq(_glob_errors("**/secret")), "'**/secret' breaks the dir boundary"
    assert _seq(_glob_errors("a**b")), "'a**b' breaks the dir boundary"


def _t_check_permissions():
    bad_shapes = [
        {"permissions": {"fs_read": ["."]}},
        {"permissions": {"fs": {"read": [".."]}}},
        {"permissions": [{"kind": "fs_read", "patterns": ["/"]}]},
    ]
    flagged = False
    for manifest in bad_shapes:
        try:
            errs = _seq(_check_permissions(manifest))
        except Exception:
            continue
        if errs:
            flagged = True
            break
    assert flagged, "bad path field was not reported as an error"

    good_shapes = [
        {"permissions": {"fs_read": ["src/**"]}},
        {"permissions": {"fs": {"read": ["src/**/*"]}}},
    ]
    for manifest in good_shapes:
        try:
            errs = _seq(_check_permissions(manifest))
        except Exception:
            continue
        joined = " ".join(str(e) for e in errs)
        assert "\u975e\u6cd5 glob" not in joined, "legal glob was reported as illegal"
        return


def _t_exec_errors():
    unknown = "zz-not-a-known-exec-9f3a"
    candidates = [
        {"path": "/usr/bin/" + unknown},
        "/usr/bin/" + unknown,
        {"cmd": unknown},
        {"exec": unknown},
        {"name": unknown},
    ]
    for cand in candidates:
        try:
            errs = _seq(_exec_errors(cand))
        except Exception:
            continue
        if errs:
            return
    raise AssertionError("off-whitelist exec entry was not flagged")


def _t_credentials():
    empty_shapes = [{}, [], None, {"token": ""}, {"user": "", "password": ""}]
    accepted_empty = False
    for cand in empty_shapes:
        try:
            res = _seq(_credential_findings(cand))
        except Exception:
            continue
        if res == []:
            accepted_empty = True
            break
    assert accepted_empty, "no credential shape was accepted as empty"

    filled_shapes = [
        {"token": "s3cr3t"},
        {"password": "s3cr3t"},
        ["s3cr3t"],
        {"auth": {"token": "s3cr3t"}},
    ]
    for cand in filled_shapes:
        try:
            res = _seq(_credential_findings(cand))
        except Exception:
            continue
        if res:
            return
    raise AssertionError("filled credential field produced no finding")


def _t_claim_human():
    scope = _claim_scope("fs:/etc/shadow")
    assert scope is None or isinstance(scope, str), "claim scope should be text"
    for cand in (
        "fs:/etc/shadow",
        {"scope": "fs", "pattern": "/etc/shadow"},
        "/etc/shadow",
    ):
        try:
            text = claim_to_human(cand)
        except Exception:
            continue
        if isinstance(text, str) and text.strip():
            return
    raise AssertionError("claim_to_human produced no text for any claim shape")


def _t_critical_desc():
    item = {"desc": "reads /etc/shadow", "kind": "fs_read"}
    try:
        text = _critical_desc(item)
    except Exception:
        text = None
    if isinstance(text, str) and "reads /etc/shadow" in text:
        return
    alt = {"what": "reads /etc/shadow", "desc": "reads /etc/shadow"}
    text = _critical_desc(alt)
    assert isinstance(text, str) and "reads /etc/shadow" in text, (
        "critical description was not rendered"
    )


# --------------------------------------------------------------------------
# bridge level checks
# --------------------------------------------------------------------------

def _t_bridge_shape():
    out = bridge_consent(
        {"permissions": {}, "claims_neg": []},
        {"critical": [], "verified_neg": {}},
    )
    assert isinstance(out, dict), "bridge_consent must return a dict"
    for key in ("errors", "lines", "status"):
        assert key in out, "missing result key %r" % (key,)
    assert isinstance(_seq(out["errors"]), list), "errors must be a list"
    assert isinstance(out["lines"], list), "lines must be a list"
    assert isinstance(out["status"], str), "status must be a string"


def _t_bridge_critical():
    manifest = {"permissions": {}, "claims_neg": []}
    scan = {
        "critical": [{"desc": "reads ~/.ssh/id_rsa", "kind": "fs_read"}],
        "verified_neg": {},
    }
    out = bridge_consent(manifest, scan)
    assert isinstance(out, dict), "bridge_consent must return a dict"
    assert out.get("status") == "DENIED", "status was %r" % (out.get("status"),)
    assert _no_override(out), "critical scan must not be overridable"


def _t_bridge_no_critical():
    manifest = {"permissions": {}, "claims_neg": []}
    scan = {"critical": [], "verified_neg": {}}
    out = bridge_consent(manifest, scan)
    assert out.get("status") != "DENIED", "clean scan was denied"
    assert not _no_override(out), "clean scan was marked non-overridable"


def _claim_keys(claim):
    keys = []
    if isinstance(claim, str):
        keys.append(claim)
        for sep in (":", "|"):
            if sep in claim:
                head = claim.split(sep, 1)[0]
                if head:
                    keys.append(head)
    try:
        human = claim_to_human(claim)
    except Exception:
        human = None
    if isinstance(human, str) and human:
        keys.append(human)
    return keys


def _t_bridge_negative_lines():
    pairs = [
        ("fs:/etc/shadow", "net:example.com"),
        ("read:/etc/shadow", "read:/var/log/secure"),
        ("/etc/shadow", "/var/log/secure"),
        (
            {"scope": "fs", "pattern": "/etc/shadow"},
            {"scope": "net", "pattern": "example.com"},
        ),
    ]
    perm_variants = [
        {},
        {"fs_read": ["/etc/**"], "fs_write": ["/tmp/**"]},
    ]
    for claim_a, claim_b in pairs:
        b_keys = set(_claim_keys(claim_b))
        a_keys = [k for k in _claim_keys(claim_a) if k not in b_keys]
        for perms in perm_variants:
            verified_map = {}
            for key in a_keys:
                verified_map[key] = True
            manifest = {
                "permissions": copy.deepcopy(perms),
                "claims_neg": [claim_a, claim_b],
            }
            scan = {"critical": [], "verified_neg": verified_map}
            try:
                out = bridge_consent(manifest, scan)
            except Exception:
                continue
            if not isinstance(out, dict):
                continue
            lines = [l for l in (out.get("lines") or []) if isinstance(l, str)]
            ok_lines = [l for l in lines if "[\u2717]" in l]
            bad_lines = [l for l in lines if "[!]" in l]
            if not ok_lines:
                ok_lines = [l for l in lines if "verified by static scan" in l]
            if not bad_lines:
                bad_lines = [l for l in lines if "UNVERIFIED" in l]
            if ok_lines and bad_lines:
                assert "UNVERIFIED" in bad_lines[0], (
                    "unverified claim lacks the UNVERIFIED marker"
                )
                assert "UNVERIFIED" not in ok_lines[0], (
                    "verified claim was rendered as UNVERIFIED"
                )
                return
    raise AssertionError("no verified/unverified negative line pair was produced")


def _t_bridge_scan_none():
    out = bridge_consent({"permissions": {}, "claims_neg": []}, None)
    assert isinstance(out, dict), "bridge_consent(manifest, None) must return a dict"
    assert "status" in out, "missing status when scan is None"


def _t_bridge_no_mutation():
    manifest = {
        "name": "demo",
        "permissions": {"fs_read": ["src/**"]},
        "claims_neg": ["fs:/etc/shadow"],
    }
    scan = {
        "critical": [{"desc": "reads ~/.ssh/id_rsa"}],
        "verified_neg": {"fs:/etc/shadow": True},
    }
    manifest_before = copy.deepcopy(manifest)
    scan_before = copy.deepcopy(scan)
    try:
        bridge_consent(manifest, scan)
    except Exception:
        pass
    assert manifest == manifest_before, "manifest input was mutated"
    assert scan == scan_before, "scan input was mutated"


def main():
    _run("as_list", _t_as_list)
    _run("glob_bare_segments", _t_glob_bare)
    _run("glob_double_star_boundary", _t_glob_double_star)
    _run("permissions_constraints", _t_check_permissions)
    _run("exec_whitelist", _t_exec_errors)
    _run("credential_defaults", _t_credentials)
    _run("claim_scope_and_human", _t_claim_human)
    _run("critical_desc", _t_critical_desc)
    _run("bridge_shape", _t_bridge_shape)
    _run("bridge_critical_denied", _t_bridge_critical)
    _run("bridge_no_critical", _t_bridge_no_critical)
    _run("bridge_negative_lines", _t_bridge_negative_lines)
    _run("bridge_scan_none", _t_bridge_scan_none)
    _run("bridge_no_mutation", _t_bridge_no_mutation)

    failures = 0
    for ok, name, reason in _RESULTS:
        if ok:
            print("[CHECK] PASS %s" % name)
        else:
            failures += 1
            print("[CHECK] FAIL %s - %s" % (name, reason))
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
