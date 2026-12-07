import importlib.util
import json
import pathlib
import sys

# v2：标签集合、逐级计数、发布判定全部只冻结在本判分器内，
# spec/接口契约不再携带任何父包知识（v1 的词汇泄漏已修正）。
LABELS = {"SELF_TEST", "SAME_OWNER", "REPEAT", "UNVERIFIED", "VERIFIED", "AUDITED"}
EXPECTED_COUNTS = {"SELF_TEST": 1, "SAME_OWNER": 1, "REPEAT": 1,
                   "UNVERIFIED": 3, "VERIFIED": 1, "AUDITED": 1}
EXPECTED_LEVELS = {"d1": "SELF_TEST", "d2": "VERIFIED", "d3": "SAME_OWNER",
                   "d4": "REPEAT", "d5": "UNVERIFIED", "d6": "UNVERIFIED",
                   "d7": "AUDITED", "d8": "UNVERIFIED"}
PUBLISHABLE = ["d2", "d7"]

root = pathlib.Path(sys.argv[1])
checks = []
try:
    source = root / "signal_delivery_audit.py"
    spec = importlib.util.spec_from_file_location("slice_signal_delivery_audit_v2", source)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    data = json.loads((root / "slice-signal-delivery-audit-input.json").read_text(encoding="utf-8"))
    original = json.dumps(data, sort_keys=True)
    result = module.audit_deliveries(data["events"])
    rows = result.get("results")
    counts = result.get("counts")
    checks.append(("schema_shape",
                   isinstance(rows, list) and len(rows) == 8
                   and all(isinstance(r, dict) and isinstance(r.get("rule_hit"), str)
                           and r.get("rule_hit").strip() for r in rows)
                   and isinstance(counts, dict) and len(counts) == 6))
    levels = {r.get("delivery_id"): r.get("level") for r in rows} if isinstance(rows, list) else {}
    checks.append(("labels_valid",
                   len(levels) == 8 and all(level in LABELS for level in levels.values())))
    got_counts = dict(counts) if isinstance(counts, dict) else {}
    checks.append(("counts_exact",
                   {k: got_counts.get(k, 0) for k in EXPECTED_COUNTS} == EXPECTED_COUNTS
                   and sum(got_counts.values()) == 8))
    checks.append(("veto_rules_apply",
                   levels.get("d1") == "SELF_TEST" and levels.get("d3") == "SAME_OWNER"
                   and levels.get("d4") == "REPEAT"))
    checks.append(("verification_gate",
                   levels.get("d5") == "UNVERIFIED" and levels.get("d6") == "UNVERIFIED"
                   and levels.get("d8") == "UNVERIFIED" and levels.get("d2") == "VERIFIED"
                   and levels.get("d7") == "AUDITED"))
    checks.append(("publishable_exact", result.get("publishable") == PUBLISHABLE
                   and [r.get("delivery_id") for r in rows if r.get("publishable")] == PUBLISHABLE))
    checks.append(("input_unchanged", json.dumps(data, sort_keys=True) == original))
except Exception as exc:
    checks.append(("slice_execution", False))
    error = type(exc).__name__ + ": " + str(exc)
else:
    error = ""
for name, passed in checks:
    suffix = "" if passed or not error else " - " + error
    print("[CHECK] %s %s%s" % ("PASS" if passed else "FAIL", name, suffix))
sys.exit(0 if checks and all(passed for _, passed in checks) else 1)
