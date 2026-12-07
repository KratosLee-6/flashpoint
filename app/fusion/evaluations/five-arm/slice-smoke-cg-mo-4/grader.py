import importlib.util
import json
import pathlib
import sys

# 状态集合与全部判定规则只冻结在本判分器（来自 consent-default-deny 证据引文）。
STATUSES = {"DENIED", "WAITING_USER", "OK"}
EXPECTED = {"r1": "DENIED", "r2": "DENIED", "r3": "WAITING_USER",
            "r4": "OK", "r5": "WAITING_USER", "r6": "WAITING_USER",
            "r7": "DENIED", "r8": "OK"}
EXPECTED_COUNTS = {"DENIED": 3, "WAITING_USER": 3, "OK": 2}
INSTALLABLE = ["r4", "r8"]

root = pathlib.Path(sys.argv[1])
checks = []
try:
    source = root / "install_consent_gate.py"
    spec = importlib.util.spec_from_file_location("slice_install_consent_gate", source)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    data = json.loads((root / "slice-install-consent-gate-input.json").read_text(encoding="utf-8"))
    original = json.dumps(data, sort_keys=True)
    result = module.gate_install_requests(data["requests"])
    rows = result.get("results")
    counts = result.get("counts")
    checks.append(("schema_shape",
                   isinstance(rows, list) and len(rows) == 8
                   and all(isinstance(r, dict) and isinstance(r.get("reason"), str)
                           and r.get("reason").strip()
                           and isinstance(r.get("no_override"), bool) for r in rows)
                   and isinstance(counts, dict) and len(counts) == 3))
    statuses = {r.get("req_id"): r.get("status") for r in rows} if isinstance(rows, list) else {}
    checks.append(("status_valid",
                   len(statuses) == 8 and all(s in STATUSES for s in statuses.values())))
    got = dict(counts) if isinstance(counts, dict) else {}
    checks.append(("counts_exact",
                   {k: got.get(k, 0) for k in EXPECTED_COUNTS} == EXPECTED_COUNTS))
    by_id = {r.get("req_id"): r for r in rows} if isinstance(rows, list) else {}
    checks.append(("critical_no_override",
                   statuses.get("r1") == "DENIED" and by_id.get("r1", {}).get("no_override") is True
                   and statuses.get("r7") == "DENIED" and by_id.get("r7", {}).get("no_override") is True))
    checks.append(("no_tty_rule", statuses.get("r2") == "DENIED"))
    checks.append(("consent_hash_rule",
                   statuses.get("r4") == "OK" and statuses.get("r5") == "WAITING_USER"
                   and statuses.get("r6") == "WAITING_USER" and statuses.get("r8") == "OK"))
    checks.append(("installable_exact", result.get("installable") == INSTALLABLE))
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
