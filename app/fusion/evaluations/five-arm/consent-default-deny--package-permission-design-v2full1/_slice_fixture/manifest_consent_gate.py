
LEGAL = {"fs:read","fs:write","net:out","exec","env:read","env:write","cred:read","cred:write","paths","signals","capabilities","ui:show"}
HUMAN = {"fs:read":"读文件","fs:write":"写文件","net:out":"联网","exec":"启动进程","env:read":"读环境变量","env:write":"写环境变量","cred:read":"读凭据","cred:write":"写凭据","paths":"加入 PATH","signals":"上报信号","capabilities":"AI 能力","ui:show":"弹窗"}
def render_install_consent(manifest, scan=None):
    perms = manifest.get("permissions", {})
    risks = [k for k in perms if k not in LEGAL]
    lines = ["I want to install %s %s." % (manifest.get("name"), manifest.get("version"))]
    lines.append("This package will:")
    for k, v in perms.items():
        if not v or k not in LEGAL: continue
        lines.append("  [✓] %s: %s" % (HUMAN.get(k, k), ", ".join(map(str, v))))
    for claim in manifest.get("claims_neg", []):
        if scan and scan.get("verified_neg", {}).get(claim):
            lines.append("  [✗] NOT %s (verified by static scan)" % claim)
        else:
            lines.append("  [!] NOT %s (UNVERIFIED — your call)" % claim)
    decision = "deny"
    return {"lines": lines, "decision": decision, "risk_fields": risks}
