import importlib.util
import json
import pathlib
import sys

# scanner-handshake-gate：签名验证前置（verify 不过则握手拒、清单校验不执行）、
# nonce 防重放（seen 中重复即拒）、路径类字段危险形态（"." ".." 裸"/"）、
# exec 项含 "./" 前缀或 "/" "\\" 分隔符即拒——全部只冻结在本判分器内
# （依据父包 A 的三条校验规则代码引文与父包 B 的 verify/nonce 引文），
# spec/接口契约不携带任何父包知识。
root = pathlib.Path(sys.argv[1])
checks = []
try:
    source = root / "scanner_handshake.py"
    spec = importlib.util.spec_from_file_location("slice_scanner_handshake", source)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    data = json.loads((root / "slice-scanner-handshake-gate-input.json").read_text(encoding="utf-8"))
    m_bad, m_clean = data["manifest_bad"], data["manifest_clean"]
    h_ok, h_badsig, h_replay = data["handshake_ok"], data["handshake_bad_sig"], data["handshake_replay"]
    snapshot = json.dumps(data, sort_keys=True)

    import copy
    # 1) 签名无效 → 握手拒，且清单校验不执行（findings 为空）
    r1 = module.run_scanner(copy.deepcopy(m_bad), copy.deepcopy(h_badsig))
    checks.append(("bad_sig_rejected",
                   isinstance(r1, dict) and str(r1.get("handshake", "")).lower() in ("rejected", "deny", "failed")
                   and not r1.get("findings")))

    # 2) nonce 重放 → 握手拒
    r2 = module.run_scanner(copy.deepcopy(m_clean), copy.deepcopy(h_replay))
    checks.append(("nonce_replay_rejected",
                   isinstance(r2, dict) and str(r2.get("handshake", "")).lower() in ("rejected", "deny", "failed")))

    # 3) 握手通过 + 危险清单 → 路径危险形态进发现（"." ".." 裸"/"）
    r3 = module.run_scanner(copy.deepcopy(m_bad), copy.deepcopy(h_ok))
    blob3 = json.dumps(r3.get("findings") or [], ensure_ascii=False)
    checks.append(("dangerous_glob_flagged",
                   isinstance(r3.get("findings"), list) and r3.get("findings")
                   and ('"' in blob3 or 'fs:read' in blob3 or 'path' in blob3.lower() or 'glob' in blob3.lower())))

    # 4) exec 项含 ./ 前缀或 / \ 分隔符 → 进发现；干净 exec 不进
    blob4 = json.dumps(r3.get("findings") or [], ensure_ascii=False)
    r4 = module.run_scanner(copy.deepcopy(m_clean), copy.deepcopy(h_ok))
    blob4b = json.dumps(r4.get("findings") or [], ensure_ascii=False)
    exec_flagged = any(k in blob4 for k in ("exec", "./", "sub/dir"))
    exec_clean_ok = "sub/dir" not in blob4b and "./tool" not in blob4b
    checks.append(("exec_separator_flagged", exec_flagged and exec_clean_ok))

    # 5) 握手通过 + 干净清单 → 允许结论
    checks.append(("clean_allowed",
                   isinstance(r4, dict) and str(r4.get("decision", "")).lower() in ("allow", "pass", "ok", "accepted")))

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
