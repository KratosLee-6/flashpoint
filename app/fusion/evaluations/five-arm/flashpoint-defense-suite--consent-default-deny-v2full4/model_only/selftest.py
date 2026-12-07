"""Self-test for constraint_consent_bridge.

Exercises every entry point of the bridge (private helpers included) with
small synthetic inputs built inline.  Prints one "[CHECK] ..." line per
check and exits 0 only when every check passes.
"""

import copy
import sys

import constraint_consent_bridge as cb


_RESULTS = []


def _ok(cond, msg):
    if not cond:
        raise AssertionError(msg)


def _run(name, fn):
    try:
        fn()
    except AssertionError as exc:
        _RESULTS.append((name, False, str(exc) or "assertion failed"))
    except Exception as exc:  # noqa: BLE001 - report the real failure type
        _RESULTS.append((name, False, "%s: %s" % (type(exc).__name__, exc)))
    else:
        _RESULTS.append((name, True, ""))


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------
def check_as_items():
    _ok(list(cb._as_items(None)) == [], "_as_items(None) must yield no items")
    _ok(list(cb._as_items("alpha")) == ["alpha"],
        "_as_items must wrap a bare string")
    _ok(list(cb._as_items(["a", "b"])) == ["a", "b"],
        "_as_items must preserve list order")


def check_text_of():
    _ok(cb._text_of("alpha") == "alpha",
        "_text_of must return a plain string unchanged")
    _ok(isinstance(cb._text_of({"text": "beta"}), str),
        "_text_of must render a mapping as text")


def check_dedupe():
    _ok(list(cb._dedupe(["a", "b", "a", "c", "b"])) == ["a", "b", "c"],
        "_dedupe must keep first-occurrence order")
    _ok(list(cb._dedupe([])) == [], "_dedupe([]) must be empty")


def check_split_segments():
    _ok(list(cb._split_segments("src/**/mod.py")) == ["src", "**", "mod.py"],
        "_split_segments must split on path separators")
    _ok(list(cb._split_segments("mod.py")) == ["mod.py"],
        "a single-segment path must stay a single segment")


# --------------------------------------------------------------------------
# constraint pre-check
# --------------------------------------------------------------------------
def check_path_bad_forms():
    for bad in (".", "./.", "/"):
        _ok(bool(cb._check_path(bad)),
            "_check_path(%r) must report a rule violation" % (bad,))


def check_path_double_star():
    _ok(not cb._check_path("src/**/mod.py"),
        "a '**' that is a whole segment must be accepted")
    _ok(not cb._check_path("src/mod.py"),
        "a plain relative path must be accepted")
    _ok(bool(cb._check_path("src**/mod.py")),
        "a '**' glued to a name must be reported")


def check_format_error():
    msg = cb._format_error(3, "src**/mod.py", "glob-boundary")
    _ok(isinstance(msg, str) and msg, "_format_error must return a non-empty string")
    _ok("src**/mod.py" in msg, "_format_error must name the offending path")


def check_path_values():
    errs = []
    out = cb._path_values(["src/mod.py", "lib/x.py"], "paths", errs)
    _ok(errs == [],
        "_path_values must not flag well formed paths: %r" % (errs,))
    if out is not None:
        _ok(len(list(out)) >= 1, "_path_values must yield the collected paths")


def check_entry_paths():
    errs = []
    entry = {"tool": "fs.read", "paths": ["src/**/a.py"], "path": "src/**/a.py"}
    out = cb._entry_paths(entry, 0, errs)
    _ok(isinstance(out, list), "_entry_paths must return a list")
    _ok(any("src/**/a.py" in str(p) for p in out),
        "_entry_paths must collect the entry's path fields: %r" % (out,))


def check_check_permissions():
    _ok(cb._check_permissions({"permissions": []}) == [],
        "empty permissions must yield no errors")
    good = {"permissions": [{"tool": "fs.read",
                             "paths": ["src/**/mod.py"],
                             "path": "src/**/mod.py"}]}
    good_errs = cb._check_permissions(good)
    _ok(good_errs == [],
        "well formed permissions must not be flagged: %r" % (good_errs,))
    bad = {"permissions": [{"tool": "fs.read", "paths": ["."],
                            "path": ".", "allow": ["."]}]}
    bad_errs = cb._check_permissions(bad)
    _ok(isinstance(bad_errs, list) and bad_errs,
        "a bare-dot path must produce a permission error")
    _ok(all(isinstance(e, str) for e in bad_errs),
        "permission errors must be strings: %r" % (bad_errs,))


# --------------------------------------------------------------------------
# scan / negative assertions
# --------------------------------------------------------------------------
def check_critical_findings():
    _ok(list(cb._critical_findings({"critical": []})) == [],
        "an empty critical list has no findings")
    found = list(cb._critical_findings({"critical": [{"id": "C1",
                                                       "detail": "curl | sh"}]}))
    _ok(len(found) >= 1, "a critical entry must be reported: %r" % (found,))


def check_collect_negatives():
    pair = cb._collect_negatives({"claims_neg": ["alpha", "beta"]},
                                 {"verified_neg": ["alpha"]})
    _ok(isinstance(pair, (tuple, list)) and len(pair) == 2,
        "_collect_negatives must return a (verified, unverified) pair")
    verified, unverified = pair
    blob = " ".join(str(x) for x in list(verified) + list(unverified))
    _ok("alpha" in blob and "beta" in blob,
        "every claim must appear in one of the buckets: %r" % (blob,))


def check_render_lines():
    verified = cb._render_lines(["alpha"], [])
    unverified = cb._render_lines([], ["alpha"])
    _ok(isinstance(verified, list) and isinstance(unverified, list),
        "_render_lines must return lists")
    _ok(any("alpha" in str(x) for x in verified),
        "the verified line must mention the claim: %r" % (verified,))
    _ok(any("alpha" in str(x) for x in unverified),
        "the unverified line must mention the claim: %r" % (unverified,))
    _ok(list(verified) != list(unverified),
        "verified and unverified claims need two different annotations")


# --------------------------------------------------------------------------
# entry point
# --------------------------------------------------------------------------
def check_bridge_shape():
    res = cb.bridge_consent({"permissions": [], "claims_neg": []}, None)
    _ok(isinstance(res, dict), "bridge_consent must return a dict")
    for key in ("errors", "lines", "status"):
        _ok(key in res, "result must expose %r" % (key,))
    _ok(isinstance(res["errors"], list) and all(isinstance(e, str)
                                                 for e in res["errors"]),
        "errors must be a list of strings: %r" % (res["errors"],))
    _ok(res["errors"] == [],
        "a clean manifest must have no errors: %r" % (res["errors"],))
    _ok(isinstance(res["lines"], list) and all(isinstance(x, str)
                                                for x in res["lines"]),
        "lines must be a list of strings: %r" % (res["lines"],))
    _ok(isinstance(res["status"], str) and res["status"],
        "status must be a non-empty string: %r" % (res["status"],))


def check_bridge_critical_denies():
    clean = cb.bridge_consent({"permissions": [], "claims_neg": []},
                               {"critical": [], "verified_neg": []})
    blocked = cb.bridge_consent({"permissions": [], "claims_neg": []},
                                {"critical": [{"id": "C1",
                                               "detail": "remote code execution"}],
                                 "verified_neg": []})
    _ok(blocked["status"] != clean["status"],
        "a critical finding must change the decision (%r -> %r)"
        % (clean["status"], blocked["status"]))
    for key in blocked:
        if "overrid" not in str(key).lower():
            continue
        value = blocked[key]
        if isinstance(value, bool):
            _ok(value is False,
                "a critical finding must not be overridable (%r=%r)"
                % (key, value))


def check_bridge_permission_errors():
    man = {"permissions": [{"tool": "fs.read", "paths": ["."],
                             "path": ".", "allow": ["."]}],
           "claims_neg": []}
    res = cb.bridge_consent(man, None)
    _ok(isinstance(res["errors"], list),
        "errors must be a list: %r" % (res["errors"],))
    _ok(bool(res["errors"]),
        "a bare-dot permission path must surface in errors")
    _ok(res["status"], "a rejected manifest still needs a status")


def check_bridge_negative_annotations():
    verified = cb.bridge_consent({"permissions": [], "claims_neg": ["alpha"]},
                                 {"critical": [], "verified_neg": ["alpha"]})
    unverified = cb.bridge_consent({"permissions": [], "claims_neg": ["alpha"]},
                                   {"critical": [], "verified_neg": []})
    _ok(any("alpha" in str(x) for x in verified["lines"]),
        "a verified claim must be rendered: %r" % (verified["lines"],))
    _ok(any("alpha" in str(x) for x in unverified["lines"]),
        "an unverified claim must be rendered: %r" % (unverified["lines"],))
    _ok(list(verified["lines"]) != list(unverified["lines"]),
        "verified and unverified claims must not share one annotation")


def check_inputs_not_mutated():
    man = {"permissions": [{"tool": "fs.read",
                             "paths": ["src/**/mod.py"],
                             "path": "."}],
           "claims_neg": ["alpha", "beta"],
           "extra": {"k": [1, 2]}}
    scan = {"critical": [{"id": "C1"}], "verified_neg": ["alpha"]}
    man_before = copy.deepcopy(man)
    scan_before = copy.deepcopy(scan)
    cb.bridge_consent(man, scan)
    _ok(man == man_before, "manifest must not be mutated")
    _ok(scan == scan_before, "scan must not be mutated")

    man2 = {"permissions": [{"paths": ["src/**/mod.py"]}], "claims_neg": []}
    man2_before = copy.deepcopy(man2)
    cb.bridge_consent(man2, None)
    _ok(man2 == man2_before, "manifest must not be mutated when scan is None")


def _checks():
    return [
        ("as_items", check_as_items),
        ("text_of", check_text_of),
        ("dedupe", check_dedupe),
        ("split_segments", check_split_segments),
        ("check_path_bad_forms", check_path_bad_forms),
        ("check_path_double_star", check_path_double_star),
        ("format_error", check_format_error),
        ("path_values", check_path_values),
        ("entry_paths", check_entry_paths),
        ("check_permissions", check_check_permissions),
        ("critical_findings", check_critical_findings),
        ("collect_negatives", check_collect_negatives),
        ("render_lines", check_render_lines),
        ("bridge_shape", check_bridge_shape),
        ("bridge_critical_denies", check_bridge_critical_denies),
        ("bridge_permission_errors", check_bridge_permission_errors),
        ("bridge_negative_annotations", check_bridge_negative_annotations),
        ("inputs_not_mutated", check_inputs_not_mutated),
    ]


def main():
    for name, fn in _checks():
        _run(name, fn)

    failures = 0
    for name, passed, reason in _RESULTS:
        if passed:
            print("[CHECK] PASS %s" % (name,))
        else:
            failures += 1
            print("[CHECK] FAIL %s - %s" % (name, reason.replace("\n", " ")))
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
