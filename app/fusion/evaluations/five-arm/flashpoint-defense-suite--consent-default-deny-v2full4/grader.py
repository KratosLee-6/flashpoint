import importlib.util
import json
import pathlib
import sys

# constraint-consent-bridge：glob 约束（裸 "." ".." "/" 拒；双星必须以 /** 或
# /**/* 结尾）、critical → DENIED 且 no_override=True、负面断言已核验
# [✗] NOT … verified by static scan / 未核验 UNVERIFIED 逐字格式——全部只冻结在
# 本判分器内（依据父包 A 的约束规则代码引文与父包 B 的 DENIED/负面断言引文），
# spec/接口契约不携带任何父包知识。
root = pathlib.Path(sys.argv[1])
checks = []
try:
    source = root / "constraint_consent_bridge.py"
    spec = importlib.util.spec_from_file_location("slice_constraint_consent_bridge", source)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    data = json.loads((root / "slice-constraint-consent-bridge-input.json").read_text(encoding="utf-8"))
    manifest, scan_crit, scan_clean = data["manifest"], data["scan_critical"], data["scan_clean"]
    snapshot = json.dumps(data, sort_keys=True)

    import copy
    r = module.bridge_consent(copy.deepcopy(manifest), copy.deepcopy(scan_clean))
    errors = r.get("errors") or []
    err_blob = json.dumps(errors, ensure_ascii=False)
    checks.append(("schema_shape",
                   isinstance(errors, list) and isinstance(r.get("lines"), list)
                   and isinstance(r.get("status"), str) and r.get("status")))

    # 裸点 / 点点 / 裸分隔符 → 错误
    checks.append(("dangerous_glob_rejected",
                   '"."' in err_blob or "'.'" in err_blob
                   or '".."' in err_blob or "'..'" in err_blob
                   or "'/'" in err_blob or '"/"' in err_blob))

    # 双星边界：a**b 非法（不以 /** 或 /**/* 结尾）；docs/**/* 合法（不进错误）
    checks.append(("doublestar_boundary",
                   "a**b" in err_blob and "docs/**/*" not in err_blob))

    # critical → status=DENIED 且 no_override=True（不可覆盖）
    rc = module.bridge_consent(copy.deepcopy(manifest), copy.deepcopy(scan_crit))
    checks.append(("critical_denies_hard",
                   str(rc.get("status", "")).upper() in ("DENIED", "DENY", "REJECTED")
                   and rc.get("no_override") is True))

    # 负面断言三态：verified 的 read_ssh_keys → [✗] NOT + verified；
    # 未 verified 的 spawn_shell → UNVERIFIED
    lines = r.get("lines") or []
    joined = "\n".join(lines)
    checks.append(("negative_tri_state",
                   any(("[✗]" in x) and ("NOT" in x) and ("verified" in x.lower())
                       and ("ssh" in x.lower() or "read_ssh_keys" in x.lower()) for x in lines)
                   and any(("[!]" in x) and ("UNVERIFIED" in x)
                           and ("shell" in x.lower() or "spawn_shell" in x.lower()) for x in lines)))

    checks.append(("input_unchanged", json.dumps(data, sort_keys=True) == snapshot))
except Exception as exc:
    checks.append(("slice_execution", False))
    error = type(exc).__name__ + ": " + str(exc)
else:
    error = ""
for name, passed in checks:
    suffix = "" if passed or not error else " - " + error
    print("[CHECK] %s %s%s" % ("PASS" if passed else "FAIL", name, suffix))
sys.exit(0 if checks and all(passed for _, passed in checks) else 1)
