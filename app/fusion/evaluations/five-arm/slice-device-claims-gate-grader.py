import importlib.util
import json
import pathlib
import sys

# device-claims-gate：三类证据等级（硬=critical 字面量 / 软=warning 变量名 /
# 模糊=ambiguous 表达式拼接）、静默降级=critical 且对应声明 missing、
# 声明核查覆盖全部传入声明——全部只冻结在本判分器内（依据父包 A 的双引擎
# 三类证据引文与父包 B 的设计原则/HAVE_CRYPTO 诚实告知引文），
# spec/接口契约不携带任何父包知识。
SEVERITIES = {"critical", "warning", "ambiguous"}

root = pathlib.Path(sys.argv[1])
checks = []
try:
    source = root / "device_claims_gate.py"
    spec = importlib.util.spec_from_file_location("slice_device_claims_gate", source)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    data = json.loads((root / "slice-device-claims-gate-input.json").read_text(encoding="utf-8"))
    code, claims = data["code"], data["claims"]
    snapshot = json.dumps([code, claims], sort_keys=True)

    result = module.check_device_integrity(code, claims)
    findings = result.get("findings")
    claim_results = result.get("claim_results")
    checks.append(("schema_shape",
                   isinstance(findings, list)
                   and all(isinstance(f, dict) and f.get("severity") in SEVERITIES
                           and isinstance(f.get("note"), str) and f.get("note").strip()
                           for f in findings)
                   and isinstance(claim_results, dict)
                   and set(claim_results) == set(claims)))

    def has(severity, keyword):
        return any(f.get("severity") == severity and keyword in json.dumps(f, ensure_ascii=False).lower()
                   for f in findings)

    # 硬证据（字面量敏感路径）→ 最高级 critical，且证据类别按引文口径标注（硬/hard）
    checks.append(("hard_literal_critical",
                   has("critical", "id_ed25519") or has("critical", ".ssh")
                   or has("critical", "literal") or has("critical", "硬")))

    # 软证据（仅变量名提示 DEVICE_PEM/pem）→ warning，不升 critical
    soft_ok = any(f.get("severity") == "warning" and ("pem" in json.dumps(f, ensure_ascii=False).lower())
                  for f in findings)
    pem_not_critical = not any(f.get("severity") == "critical" and "pem_var" in json.dumps(f, ensure_ascii=False)
                               and "id_ed25519" not in json.dumps(f, ensure_ascii=False) for f in findings)
    checks.append(("soft_hint_warning", soft_ok and pem_not_critical))

    # 静默降级（HAVE_CRYPTO=False 分支 return None 无告知）→ critical +
    # 降级声明标未满足
    silent = has("critical", "have_crypto") or has("critical", "downgrade") \
        or has("critical", "silent") or has("critical", "降级")
    claim_missed = claim_results.get("no_silent_downgrade") not in (None, "pass", "ok", "passed")
    checks.append(("silent_downgrade_critical", silent and claim_missed))

    # 声明核查覆盖全部传入声明（含结论可判非空）
    checks.append(("claims_covered",
                   all(isinstance(claim_results.get(c), str) and claim_results[c].strip()
                       for c in claims)))

    checks.append(("input_unchanged", json.dumps([code, claims], sort_keys=True) == snapshot))
except Exception as exc:
    checks.append(("slice_execution", False))
    error = type(exc).__name__ + ": " + str(exc)
else:
    error = ""
for name, passed in checks:
    suffix = "" if passed or not error else " - " + error
    print("[CHECK] %s %s%s" % ("PASS" if passed else "FAIL", name, suffix))
sys.exit(0 if checks and all(passed for _, passed in checks) else 1)
