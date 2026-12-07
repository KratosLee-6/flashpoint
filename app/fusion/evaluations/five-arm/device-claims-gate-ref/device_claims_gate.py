"""device_claims_gate 参照实现（照父包证据引文手写，仅用于判分器双向验证与
可执行门槛参照，不进跑批）。规则来源：
- A 引文（三类证据）：字面量敏感路径=硬证据→critical；变量名提示=软证据→warning；
  表达式拼接=模糊→ambiguous
- B 引文（4 条设计原则 + HAVE_CRYPTO 诚实告知）：无告知的降级分支=critical，
  且「no_silent_downgrade」声明标 missing
"""

SEVERITIES = ("critical", "warning", "ambiguous")
SENSITIVE_LITERAL_HINTS = ("/.ssh/", "id_ed25519", "id_rsa", ".pem\"", "'/home/", '"/home/')
SOFT_VAR_HINTS = ("pem", "private_key", "secret", "token_path")


def check_device_integrity(code, claims):
    findings = []
    for lineno, line in enumerate(code.splitlines(), 1):
        low = line.lower()
        if any(h.lower() in low for h in SENSITIVE_LITERAL_HINTS) and "=" in line:
            findings.append({"line": lineno, "severity": "critical",
                             "kind": "硬证据: 字面量敏感路径",
                             "note": "hard evidence: literal sensitive path in %r" % line.strip()})
        elif any(h in low for h in SOFT_VAR_HINTS) and ("os.environ" in low or "get(" in low):
            findings.append({"line": lineno, "severity": "warning",
                             "kind": "软证据: 变量名提示",
                             "note": "soft evidence: variable-name hint 'pem'"})

    claim_results = {c: "pass" for c in claims}
    lines = code.splitlines()
    have_crypto_idx = next((i for i, l in enumerate(lines) if "HAVE_CRYPTO = False" in l), None)
    if have_crypto_idx is not None:
        window = lines[have_crypto_idx:have_crypto_idx + 6]
        silent = any("return" in l and "print" not in l and "warn" not in l.lower() for l in window)
        if silent:
            findings.append({"line": have_crypto_idx + 1, "severity": "critical",
                             "kind": "静默降级",
                             "note": "silent downgrade: HAVE_CRYPTO=False branch returns without notice"})
            if "no_silent_downgrade" in claim_results:
                claim_results["no_silent_downgrade"] = "missing"
    # 其余声明的默认核查（有签名调用则 sign_every_request 过）
    if "sign_every_request" in claim_results and ".sign(" not in code:
        claim_results["sign_every_request"] = "missing"
    return {"findings": findings, "claim_results": claim_results}
