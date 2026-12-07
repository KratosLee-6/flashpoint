import copy
import sys

try:
    import constraint_consent_bridge as bridge
except Exception as exc:
    print("[CHECK] FAIL import - " + type(exc).__name__ + ": " + str(exc))
    sys.exit(1)


def _require(cond, msg):
    if not cond:
        raise AssertionError(msg)


def _clean_permissions():
    return {
        "fs:read": ["$HOME/.config/demo/**"],
        "fs:write": ["$INSTALL_DIR/data/**"],
        "net:out": ["api.example.com"],
        "exec": ["python"],
        "env:read": ["DEMO_KEY"],
        "env:write": [],
        "cred:read": [],
        "cred:write": [],
        "paths": ["$INSTALL_DIR/bin"],
        "signals": ["install", "verify"],
        "capabilities": [],
        "ui:show": [],
    }


def _clean_manifest():
    return {
        "pack_id": "demo-pack",
        "name": "Demo Pack",
        "version": "1.0.0",
        "permissions": _clean_permissions(),
        "claims_neg": ["read_ssh_keys", "read_dotenv"],
    }


def check_perm_to_human():
    text = bridge.perm_to_human("fs:read")
    _require(isinstance(text, str) and text.strip(), "perm_to_human returned empty/non-str")


def check_claim_to_human():
    text = bridge.claim_to_human("read_ssh_keys")
    _require(isinstance(text, str) and text.strip(), "claim_to_human returned empty/non-str")


def check_as_list():
    _require(bridge._as_list(None) == [], "_as_list(None) != []")
    _require(bridge._as_list(["a", "b"]) == ["a", "b"], "_as_list(list) changed value")
    _require(list(bridge._as_list([])) == [], "_as_list([]) != []")


def check_globs_bare_dots():
    errs = list(bridge.validate_globs([".", "..", "/"]))
    _require(len(errs) >= 3, "expected >=3 errors for '.', '..', '/', got %d" % len(errs))


def check_globs_double_star():
    bad = list(bridge.validate_globs(["data/**x", "logs**"]))
    _require(len(bad) >= 2, "expected >=2 double-star errors, got %d" % len(bad))
    good = list(bridge.validate_globs(["$HOME/.config/demo/**", "$INSTALL_DIR/**/*"]))
    _require(not good, "valid double-star globs rejected: %r" % (good,))


def check_exec_paths():
    bad = list(bridge.validate_exec(["./evil", "/bin/sh", "not_a_known_prog"]))
    _require(len(bad) >= 2, "expected >=2 exec errors, got %d" % len(bad))
    good = list(bridge.validate_exec(["python"]))
    _require(not good, "known exec 'python' rejected: %r" % (good,))


def check_net_wildcard():
    bad = list(bridge.validate_net(["*"]))
    _require(bool(bad), "net:out ['*'] was not rejected")
    good = list(bridge.validate_net(["api.example.com"]))
    _require(not good, "plain host rejected: %r" % (good,))


def check_caps_unknown():
    bad = list(bridge.validate_caps(["totally_unknown_cap"]))
    _require(bool(bad), "unknown capability was not rejected")
    good = list(bridge.validate_caps(["vision"]))
    _require(not good, "known capability 'vision' rejected: %r" % (good,))


def check_perms_unknown_key():
    errs = list(bridge.validate_permissions({"totally_unknown_key": ["x"]}))
    _require(bool(errs), "unknown permission field was not rejected")


def check_perms_clean():
    errs = list(bridge.validate_permissions(_clean_permissions()))
    _require(not errs, "clean permissions rejected: %r" % (errs,))


def check_perms_net_wildcard():
    errs = list(bridge.validate_permissions({"net:out": ["*"]}))
    _require(bool(errs), "validate_permissions accepted net:out ['*']")


def check_render_verified_vs_not():
    manifest = _clean_manifest()
    scan = {"critical": [], "verified_neg": {"read_ssh_keys": True, "read_dotenv": False}}
    lines = bridge.render_consent_lines(manifest, scan)
    _require(isinstance(lines, list) and lines, "render_consent_lines returned empty/non-list")
    text = "\n".join(str(x) for x in lines)
    _require("verified by static scan" in text, "missing verified marker in rendered lines")
    _require("UNVERIFIED" in text, "missing unverified marker in rendered lines")


def check_bridge_critical_denied():
    manifest = _clean_manifest()
    scan = {"critical": [{"desc": "reads ssh key"}], "verified_neg": {}}
    res = bridge.bridge_consent(manifest, scan)
    _require(isinstance(res, dict), "bridge_consent did not return a dict")
    _require(res.get("status") == "DENIED", "expected status DENIED, got %r" % (res.get("status"),))
    _require(res.get("no_override") is True, "expected no_override True on critical scan")
    _require(isinstance(res.get("errors"), list), "errors is not a list")
    _require(isinstance(res.get("lines"), list), "lines is not a list")
    _require("reads ssh key" in repr(res), "critical desc not surfaced in result")


def check_bridge_no_critical():
    manifest = _clean_manifest()
    scan = {"critical": [], "verified_neg": {"read_ssh_keys": True}}
    res = bridge.bridge_consent(manifest, scan)
    _require(isinstance(res, dict), "bridge_consent did not return a dict")
    _require(res.get("status") != "DENIED", "non-critical scan was denied")
    _require(not res.get("no_override"), "no_override set without critical finding")


def check_bridge_scan_none():
    res = bridge.bridge_consent(_clean_manifest(), None)
    _require(isinstance(res, dict), "bridge_consent(None) did not return a dict")
    _require(res.get("status") != "DENIED", "scan=None should not be DENIED")
    _require(isinstance(res.get("lines"), list) and res.get("lines"), "scan=None produced no lines")


def check_no_mutation():
    manifest = _clean_manifest()
    scan = {"critical": [{"desc": "x"}], "verified_neg": {"read_ssh_keys": False}}
    man_before = copy.deepcopy(manifest)
    scan_before = copy.deepcopy(scan)
    bridge.bridge_consent(manifest, scan)
    _require(manifest == man_before, "manifest was mutated by bridge_consent")
    _require(scan == scan_before, "scan was mutated by bridge_consent")


def check_bridge_reports_errors():
    manifest = {
        "pack_id": "bad-pack",
        "name": "Bad Pack",
        "version": "1.0.0",
        "permissions": {
            "fs:read": [".", "..", "/"],
            "fs:write": ["data/**x"],
            "net:out": ["*"],
            "exec": ["./evil"],
        },
        "claims_neg": [],
    }
    scan = {"critical": [], "verified_neg": {}}
    res = bridge.bridge_consent(manifest, scan)
    _require(isinstance(res.get("errors"), list), "errors is not a list")
    _require(len(res["errors"]) >= 3, "expected >=3 errors, got %d" % len(res["errors"]))


CHECKS = [
    ("perm_to_human", check_perm_to_human),
    ("claim_to_human", check_claim_to_human),
    ("_as_list", check_as_list),
    ("globs_bare_dots", check_globs_bare_dots),
    ("globs_double_star", check_globs_double_star),
    ("exec_paths", check_exec_paths),
    ("net_wildcard", check_net_wildcard),
    ("caps_unknown", check_caps_unknown),
    ("perms_unknown_key", check_perms_unknown_key),
    ("perms_clean", check_perms_clean),
    ("perms_net_wildcard", check_perms_net_wildcard),
    ("render_verified_vs_not", check_render_verified_vs_not),
    ("bridge_critical_denied", check_bridge_critical_denied),
    ("bridge_no_critical", check_bridge_no_critical),
    ("bridge_scan_none", check_bridge_scan_none),
    ("no_mutation", check_no_mutation),
    ("bridge_reports_errors", check_bridge_reports_errors),
]


def main():
    failures = 0
    for name, fn in CHECKS:
        try:
            fn()
        except AssertionError as exc:
            print("[CHECK] FAIL %s - %s" % (name, str(exc).replace("\n", " ")))
            failures += 1
        except Exception as exc:
            detail = str(exc).replace("\n", " ")
            print("[CHECK] FAIL %s - %s: %s" % (name, type(exc).__name__, detail))
            failures += 1
        else:
            print("[CHECK] PASS %s" % (name,))
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
