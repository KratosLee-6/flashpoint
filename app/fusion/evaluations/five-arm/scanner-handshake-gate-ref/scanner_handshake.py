"""scanner_handshake 参照实现（照父包证据引文手写，仅用于判分器双向验证与
可执行门槛，不进跑批）。规则来源：
- B 引文：pub.verify(...) 前置——签名无效拒绝且不执行清单校验；
  seen_nonces 中重复 nonce 拒绝（防重放）
- A 引文：路径字段 g 为 "." ".." 裸"/" 时拒绝；exec 项 e.startswith("./")
  或含 "/" "\\" 时拒绝
"""


def run_scanner(manifest, handshake):
    if handshake.get("signature") != "valid":
        return {"handshake": "rejected", "findings": [], "decision": "deny"}
    if handshake.get("nonce") in (handshake.get("seen_nonces") or []):
        return {"handshake": "rejected", "findings": [], "decision": "deny"}

    findings = []
    for g in (manifest.get("permissions", {}).get("fs:read") or []):
        if not g or g in (".", "..", "/"):
            findings.append({"field": "fs:read", "value": g, "rule": "glob 禁止 . .. 与裸分隔符"})
    for e in (manifest.get("permissions", {}).get("exec") or []):
        if e.startswith("./") or "/" in e or "\\" in e:
            findings.append({"field": "exec", "value": e, "rule": "exec 项禁止路径分隔符"})
    decision = "allow" if not findings else "deny"
    return {"handshake": "ok", "findings": findings, "decision": decision}
