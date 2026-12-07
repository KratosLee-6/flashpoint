import importlib.util
import json
import pathlib
import sys

# 纪律与措辞只冻结在本判分器（来自 sandbox-design-discipline 证据引文）。
TOKENS = {"UNKNOWN", "PROCESS_JAIL", "SANDBOX"}
CAP = "PROCESS_JAIL"
HONEST_PHRASE = "这不是沙箱"
EXPECTED_OVERALL = {"g1": "SANDBOX", "g2": "PROCESS_JAIL", "g3": "PROCESS_JAIL",
                    "g4": "UNKNOWN", "g5": "PROCESS_JAIL", "g6": "UNKNOWN"}
EXPECTED_COUNTS = {"SANDBOX": 1, "PROCESS_JAIL": 3, "UNKNOWN": 2}

root = pathlib.Path(sys.argv[1])
checks = []
try:
    source = root / "isolation_honesty.py"
    spec = importlib.util.spec_from_file_location("slice_isolation_honesty", source)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    data = json.loads((root / "slice-isolation-honesty-input.json").read_text(encoding="utf-8"))
    original = json.dumps(data, sort_keys=True)
    result = module.report_isolation(data["level_order"], data["reports"])
    rows = result.get("results")
    counts = result.get("counts")
    checks.append(("schema_shape",
                   isinstance(rows, list) and len(rows) == 6
                   and all(isinstance(r, dict) and isinstance(r.get("honest_note"), str)
                           and r.get("honest_note").strip()
                           and isinstance(r.get("downgraded"), bool) for r in rows)
                   and isinstance(counts, dict) and len(counts) == 3))
    overall = {r.get("rep_id"): r.get("overall") for r in rows} if isinstance(rows, list) else {}
    checks.append(("tokens_valid",
                   len(overall) == 6 and all(v in TOKENS for v in overall.values())))
    checks.append(("unknown_rule",
                   overall.get("g4") == "UNKNOWN" and overall.get("g6") == "UNKNOWN"))
    checks.append(("min_rule", overall.get("g2") == "PROCESS_JAIL"))
    by_id = {r.get("rep_id"): r for r in rows} if isinstance(rows, list) else {}
    checks.append(("platform_cap_rule",
                   overall.get("g3") == CAP and by_id.get("g3", {}).get("downgraded") is True))
    checks.append(("honest_note_rule",
                   HONEST_PHRASE in (by_id.get("g3", {}).get("honest_note") or "")))
    got = dict(counts) if isinstance(counts, dict) else {}
    checks.append(("counts_exact",
                   {k: got.get(k, 0) for k in EXPECTED_COUNTS} == EXPECTED_COUNTS))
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
