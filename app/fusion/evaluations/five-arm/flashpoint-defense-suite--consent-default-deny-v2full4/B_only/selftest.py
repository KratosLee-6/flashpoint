"""Self-test: exercises constraint_consent_bridge with synthetic inputs."""

import copy
import sys

try:
    import constraint_consent_bridge as ccb
except Exception as exc:
    print("[CHECK] FAIL import_bridge - %s: %s" % (type(exc).__name__, exc))
    raise SystemExit(1)


_CHECKS = []


def check(name):
    def register(fn):
        _CHECKS.append((name, fn))
        return fn
    return register


def need(cond, msg):
    if not cond:
        raise AssertionError(msg)


def _manifest(permissions, claims=None, name="demo-pack", version="1.0.0"):
    return {
        "name": name,
        "version": version,
        "permissions": dict(permissions),
        "claims_neg": list(claims) if claims else [],
    }


@check("perm_to_human_text")
def _c_perm_to_human():
    for key in ("read", "write", "network"):
        out = ccb._perm_to_human(key)
        need(isinstance(out, str) and out.strip(),
             "_perm_to_human(%r) -> %r" % (key, out))


@check("claim_to_human_text")
def _c_claim_to_human():
    for key in ("read_ssh_keys", "read_env"):
        out = ccb._claim_to_human(key)
        need(isinstance(out, str) and out.strip(),
             "_claim_to_human(%r) -> %r" % (key, out))


@check("path_bare_dot")
def _c_path_bare_dot():
    errs = ccb._validate_single_path(".")
    need(isinstance(errs, list), "_validate_single_path('.') -> %r" % (errs,))
    need(bool(errs), "bare dot '.' was not rejected")


@check("path_dotdot")
def _c_path_dotdot():
    errs = ccb._validate_single_path("..")
    need(isinstance(errs, list), "_validate_single_path('..') -> %r" % (errs,))
    need(bool(errs), "parent reference '..' was not rejected")


@check("path_bare_separator")
def _c_path_bare_separator():
    errs = ccb._validate_single_path("/")
    need(isinstance(errs, list), "_validate_single_path('/') -> %r" % (errs,))
    need(bool(errs), "bare separator '/' was not rejected")


@check("path_glob_bounded_ok")
def _c_path_glob_bounded_ok():
    for good in ("data/**", "$HOME/.config/yourapp/**"):
        errs = ccb._validate_single_path(good)
        need(errs == [], "_validate_single_path(%r) rejected: %r" % (good, errs))


@check("path_glob_unbounded_bad")
def _c_path_glob_unbounded_bad():
    errs = ccb._validate_single_path("lib**core")
    need(isinstance(errs, list), "_validate_single_path('lib**core') -> %r" % (errs,))
    need(bool(errs), "double star glued to text ('lib**core') was not rejected")


@check("raw_validate_forms")
def _c_raw_validate_forms():
    ok = ccb._raw_validate("config/app.toml")
    need(ok == [], "_raw_validate('config/app.toml') -> %r" % (ok,))
    bad = ccb._raw_validate([".", "config/app.toml"])
    need(bool(bad), "_raw_validate(['.', 'config/app.toml']) -> %r" % (bad,))


@check("check_permissions_clean")
def _c_check_permissions_clean():
    errs = ccb._check_permissions(_manifest({"read": ["data/**"]}))
    need(errs == [], "valid permissions rejected: %r" % (errs,))


@check("check_permissions_flags_bad")
def _c_check_permissions_flags_bad():
    errs = ccb._check_permissions(_manifest({"read": [".", "data/**", "/"]}))
    need(isinstance(errs, list) and bool(errs),
         "invalid permissions not reported: %r" % (errs,))
    need(all(isinstance(item, str) for item in errs),
         "non-str error entries: %r" % (errs,))


@check("claims_list")
def _c_claims_list():
    out = ccb._claims({"claims_neg": ["read_env", "read_ssh_keys"]})
    need(isinstance(out, list) and len(out) == 2, "_claims -> %r" % (out,))
    empty = ccb._claims({})
    need(isinstance(empty, list) and empty == [], "_claims({}) -> %r" % (empty,))


@check("is_verified_lookup")
def _c_is_verified_lookup():
    need(bool(ccb._is_verified({"verified_neg": {"read_env": True}}, "read_env")),
         "verified claim reported as unverified")
    need(not ccb._is_verified({"verified_neg": {}}, "read_env"),
         "missing claim reported as verified")
    need(not ccb._is_verified(None, "read_env"),
         "None scan reported a verified claim")


@check("critical_items_none")
def _c_critical_items_none():
    need(list(ccb._critical_items(None)) == [], "_critical_items(None) not empty")
    items = list(ccb._critical_items({"critical": [{"desc": "x"}]}))
    need(len(items) == 1, "_critical_items lost the critical entry: %r" % (items,))


@check("describe_critical_text")
def _c_describe_critical_text():
    out = ccb._describe_critical({"desc": "read $HOME/.ssh/id_rsa"})
    need(isinstance(out, str) and out.strip(), "_describe_critical -> %r" % (out,))


@check("render_value_text")
def _c_render_value_text():
    out = ccb._render_value(["data/**", "logs/**"])
    need(isinstance(out, str) and out.strip(), "_render_value -> %r" % (out,))


@check("render_lines_positive_marker")
def _c_render_lines_positive():
    man = _manifest({"read": ["data/**"]})
    scan = {"critical": [], "verified_neg": {}}
    lines = ccb._render_lines(man, scan)
    need(isinstance(lines, list) and bool(lines), "_render_lines -> %r" % (lines,))
    need(all(isinstance(line, str) for line in lines),
         "non-str line in %r" % (lines,))
    need(any("[\u2713]" in line for line in lines),
         "no checked permission line in %r" % (lines,))


@check("render_lines_verified_neg")
def _c_render_lines_verified():
    man = _manifest({"read": ["data/**"]}, claims=["read_ssh_keys"])
    scan = {"critical": [], "verified_neg": {"read_ssh_keys": True}}
    lines = ccb._render_lines(man, scan)
    joined = "\n".join(str(line) for line in lines)
    need("static scan" in joined,
         "verified negative claim not marked by static scan: %r" % (lines,))
    need("UNVERIFIED" not in joined,
         "verified claim also rendered as unverified: %r" % (lines,))


@check("render_lines_unverified_neg")
def _c_render_lines_unverified():
    man = _manifest({"read": ["data/**"]}, claims=["read_ssh_keys"])
    scan = {"critical": [], "verified_neg": {}}
    lines = ccb._render_lines(man, scan)
    joined = "\n".join(str(line) for line in lines)
    need("UNVERIFIED" in joined,
         "unverified negative claim not flagged: %r" % (lines,))
    need("static scan" not in joined,
         "unverified claim rendered as scan-backed: %r" % (lines,))


@check("bridge_critical_denied")
def _c_bridge_critical_denied():
    man = _manifest({"read": ["data/**"]})
    scan = {"critical": [{"desc": "read $HOME/.ssh/id_rsa"}], "verified_neg": {}}
    res = ccb.bridge_consent(man, scan)
    need(isinstance(res, dict), "bridge_consent -> %r" % (res,))
    need(isinstance(res.get("errors"), list), "errors -> %r" % (res.get("errors"),))
    need(isinstance(res.get("lines"), list), "lines -> %r" % (res.get("lines"),))
    need(res.get("status") == "DENIED", "status -> %r" % (res.get("status"),))
    need("no_override" in res and bool(res["no_override"]),
         "critical decision lacks no_override marker: %r" % (res,))


@check("bridge_clean_not_denied")
def _c_bridge_clean_not_denied():
    man = _manifest({"read": ["data/**"]}, claims=["read_env"])
    scan = {"critical": [], "verified_neg": {"read_env": True}}
    res = ccb.bridge_consent(man, scan)
    need(res.get("errors") == [],
         "clean input produced errors: %r" % (res.get("errors"),))
    need(res.get("status") != "DENIED",
         "clean input denied: %r" % (res.get("status"),))


@check("bridge_bad_paths_reported")
def _c_bridge_bad_paths_reported():
    man = _manifest({"read": [".", "..", "/"]})
    res = ccb.bridge_consent(man, {"critical": [], "verified_neg": {}})
    errs = res.get("errors")
    need(isinstance(errs, list) and bool(errs),
         "invalid permission paths not reported: %r" % (res,))


@check("bridge_inputs_not_mutated")
def _c_bridge_inputs_not_mutated():
    man = _manifest({"read": ["data/**", "."]}, claims=["read_env"])
    scan = {"critical": [{"desc": "x"}], "verified_neg": {"read_env": True}}
    man_before = copy.deepcopy(man)
    scan_before = copy.deepcopy(scan)
    ccb.bridge_consent(man, scan)
    need(man == man_before, "manifest was mutated: %r" % (man,))
    need(scan == scan_before, "scan was mutated: %r" % (scan,))


@check("bridge_scan_none")
def _c_bridge_scan_none():
    man = _manifest({"read": ["data/**"]}, claims=["read_env"])
    res = ccb.bridge_consent(man, None)
    need(isinstance(res, dict), "bridge_consent(manifest, None) -> %r" % (res,))
    lines = res.get("lines")
    need(isinstance(lines, list), "lines with scan=None -> %r" % (lines,))
    joined = "\n".join(str(line) for line in lines)
    need("UNVERIFIED" in joined,
         "claims unchecked without scan not marked unverified: %r" % (lines,))


def main():
    failures = 0
    for name, fn in _CHECKS:
        try:
            fn()
        except AssertionError as exc:
            failures += 1
            print("[CHECK] FAIL %s - %s" % (name, exc))
        except Exception as exc:
            failures += 1
            print("[CHECK] FAIL %s - %s: %s" % (name, type(exc).__name__, exc))
        else:
            print("[CHECK] PASS %s" % name)
    if failures:
        sys.stderr.write("%d of %d checks failed\n" % (failures, len(_CHECKS)))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
