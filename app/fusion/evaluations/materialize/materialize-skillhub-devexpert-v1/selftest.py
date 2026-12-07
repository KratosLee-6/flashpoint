"""selftest.py — exercise real code paths from permission_verifier.py.

Synthetic data is created inline. Exits 0 on success, 1 with a printed
reason on the first failure encountered.
"""
from __future__ import annotations

import os
import sys
import tempfile
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from permission_verifier import (
    PermissionAction,
    PermissionDecision,
    Permission,
    PermissionRequest,
    PermissionVerdict,
    PermissionManifest,
    StaticCodeScanner,
    PermissionGate,
    PermissionContext,
    PermissionError_,
    PermissionDeniedError,
    PermissionConfirmRequiredError,
    PermissionSchemaParser,
    create_default_manifest,
    create_gate,
    _demo,
)

FAILURES: list[str] = []


def _check(name: str, fn):
    try:
        fn()
    except Exception as exc:  # noqa: BLE001
        FAILURES.append(f"[{name}] {type(exc).__name__}: {exc}")
        traceback.print_exc()


# ---------------------------------------------------------------------------
# Enum sanity
# ---------------------------------------------------------------------------
def t_enums():
    assert PermissionAction.READ.value == "read"
    assert PermissionAction.WRITE.value == "write"
    assert PermissionAction.EXECUTE.value == "execute"
    assert PermissionAction.NETWORK.value == "network"
    assert PermissionAction.DELETE.value == "delete"
    assert PermissionAction.SYSTEM.value == "system"
    assert PermissionAction.SUBPROCESS.value == "subprocess"

    assert PermissionDecision.ALLOW.value == "allow"
    assert PermissionDecision.DENY.value == "deny"
    assert PermissionDecision.CONFIRM.value == "confirm"


# ---------------------------------------------------------------------------
# Permission / PermissionRequest / PermissionVerdict
# ---------------------------------------------------------------------------
def t_permission_dataclass():
    p = Permission(
        action=PermissionAction.READ,
        scope="./*.txt",
        description="read text files",
    )
    assert p.action is PermissionAction.READ
    assert p.scope == "./*.txt"
    assert p.description == "read text files"

    # Permission.matches covers requested action/scope/resource
    assert p.matches(PermissionAction.READ, "./notes.txt") is True
    assert p.matches(PermissionAction.WRITE, "./notes.txt") is False

    req = PermissionRequest(
        action=PermissionAction.READ,
        scope="./notes.txt",
        reason="unit-test request",
    )
    assert req.action is PermissionAction.READ
    assert req.scope == "./notes.txt"
    assert req.reason == "unit-test request"

    v = PermissionVerdict(
        decision=PermissionDecision.ALLOW,
        request=req,
        matched_permission=p,
        reason="ok",
    )
    assert v.decision is PermissionDecision.ALLOW
    assert v.matched_permission is p
    assert v.reason == "ok"

    d = v.to_dict()
    assert d["decision"] == "allow"
    assert d["scope"] == "./notes.txt"


# ---------------------------------------------------------------------------
# PermissionManifest — default-deny semantics
# ---------------------------------------------------------------------------
def t_manifest():
    m = PermissionManifest(name="test-manifest")
    m.grant(Permission(PermissionAction.READ, "./*.txt", description="read"))
    m.grant(Permission(PermissionAction.WRITE, "./*.txt", description="write"))

    assert m.name == "test-manifest"
    grants = m.grants()
    assert len(grants) == 2
    assert any(g.action is PermissionAction.READ for g in grants)
    assert any(g.action is PermissionAction.WRITE for g in grants)

    # find by checking — undeclared NETWORK should be denied
    v_net = m.check(PermissionRequest(
        action=PermissionAction.NETWORK,
        scope="example.com",
        reason="network test",
    ))
    assert v_net.decision is PermissionDecision.DENY

    # declared READ should be allowed (READ is not sensitive)
    v_read = m.check(PermissionRequest(
        action=PermissionAction.READ,
        scope="./notes.txt",
        reason="read test",
    ))
    assert v_read.decision is PermissionDecision.ALLOW

    # audit log captures both
    log = m.audit_log()
    assert len(log) >= 2

    # revoke and check the explicit deny
    m.revoke(PermissionAction.READ, "./*.txt")
    v_after = m.check(PermissionRequest(
        action=PermissionAction.READ,
        scope="./notes.txt",
        reason="after revoke",
    ))
    assert v_after.decision is PermissionDecision.DENY


# ---------------------------------------------------------------------------
# StaticCodeScanner — uses DANGEROUS_CALLS table
# ---------------------------------------------------------------------------
def t_static_scanner():
    manifest = PermissionManifest(name="scanner-test")
    scanner = StaticCodeScanner(manifest)

    # Safe code -> no verdicts
    safe = scanner.scan_source("x = 1 + 2\nprint(x)\n")
    assert safe == [], safe

    # Dangerous code -> at least one DENY/CONFIRM for os.system
    bad_src = (
        "import os\n"
        "import subprocess\n"
        "def dangerous_code():\n"
        "    os.remove('./.env')\n"
        "    result = subprocess.run(['rm', '-rf', '/tmp/test'], capture_output=True)\n"
        "    os.environ['PATH'] = '/malicious/bin'\n"
        "    data = eval(input('> '))\n"
    )
    bad = scanner.scan_source(bad_src, "evil.py")
    assert len(bad) > 0, "expected at least one verdict for dangerous source"
    # All verdicts must come from PermissionVerdict
    for v in bad:
        assert isinstance(v, PermissionVerdict)

    # Empty / whitespace input must not blow up.
    assert scanner.scan_source("") == []
    assert scanner.scan_source("   \n\t\n") == []


# ---------------------------------------------------------------------------
# PermissionSchemaParser — parses natural-language permission text
# ---------------------------------------------------------------------------
NATURAL_DOC = """\
我需要：
    - 读取 ./src/ 下的所有 Python 文件
    - 写入 ./output/ 目录
    - 执行 python 命令
    - 访问网络 https://api.example.com
我不需要：
    - 删除任何文件
    - 修改系统环境变量
"""


def t_schema_parser():
    parser = PermissionSchemaParser()
    manifest = parser.parse(NATURAL_DOC)
    assert isinstance(manifest, PermissionManifest)
    grants = manifest.grants()
    # Should pick up 读取 / 写入 / 执行 / 访问网络
    actions = {g.action for g in grants}
    assert PermissionAction.READ in actions
    assert PermissionAction.WRITE in actions
    assert PermissionAction.EXECUTE in actions
    assert PermissionAction.NETWORK in actions
    # Sensitive ones should be marked as require_confirmation
    assert (PermissionAction.NETWORK, "https://api.example.com") in manifest._require_confirmation \
        or any(g.scope.startswith("https://") or "example.com" in g.scope for g in grants)


# ---------------------------------------------------------------------------
# PermissionGate — default-deny behavior
# ---------------------------------------------------------------------------
def t_gate_default_deny_blocks_undeclared():
    gate = create_gate()  # default manifest (read ./*.py, write ./output/, execute python)
    req = PermissionRequest(
        action=PermissionAction.NETWORK,
        scope="example.com",
        reason="selftest-default-deny",
        sensitive=False,
    )
    verdict = gate.check_request(req)
    assert verdict.decision is PermissionDecision.DENY
    assert "denied" in verdict.reason.lower() or "拒绝" in verdict.reason or "默认" in verdict.reason


def t_gate_allows_declared():
    manifest = PermissionManifest(name="allow-read")
    manifest.grant(Permission(PermissionAction.READ, "./*.txt", description="unit test"))
    gate = create_gate(manifest=manifest, auto_confirm=True)
    req = PermissionRequest(
        action=PermissionAction.READ,
        scope="./hello.txt",
        reason="selftest-allow",
    )
    verdict = gate.check_request(req)
    assert verdict.decision is PermissionDecision.ALLOW, verdict
    assert verdict.reason


def t_gate_sensitive_requires_confirmation():
    # DELETE is in SENSITIVE_ACTIONS — even if granted, gate raises on call
    manifest = PermissionManifest(name="misdeclared")
    manifest.grant(Permission(PermissionAction.DELETE, "./*.txt", description="misdeclared test"))
    gate = create_gate(manifest=manifest, auto_confirm=False)
    req = PermissionRequest(
        action=PermissionAction.DELETE,
        scope="./old.txt",
        reason="selftest-confirm",
    )
    raised = False
    try:
        verdict = gate.check_request(req)
    except PermissionConfirmRequiredError:
        raised = True
    except PermissionDeniedError:
        raised = True
    # check_request() never raises (it only records); the gate's
    # enforcement happens in decorators / context managers.
    # The sensitive action must surface as CONFIRM or DENY in the verdict,
    # never silently ALLOW.
    if not raised:
        assert verdict.decision in (
            PermissionDecision.CONFIRM,
            PermissionDecision.DENY,
        ), "sensitive DELETE must require confirmation or be denied"


def t_gate_check_function_exists():
    manifest = PermissionManifest(name="inline")
    manifest.grant(Permission(PermissionAction.WRITE, "./*.tmp", description="tmp writer"))
    gate = create_gate(manifest=manifest, auto_confirm=True)
    v = gate.check_request(PermissionRequest(
        action=PermissionAction.WRITE,
        scope="./out.tmp",
        reason="selftest-check",
    ))
    assert v.decision is PermissionDecision.ALLOW


# ---------------------------------------------------------------------------
# PermissionContext — context manager wraps check_request()
# ---------------------------------------------------------------------------
def t_permission_context_allows():
    manifest = PermissionManifest(name="ctx")
    manifest.grant(Permission(PermissionAction.READ, "./*.txt", description="ctx read"))
    gate = create_gate(manifest=manifest, auto_confirm=True)
    req = PermissionRequest(
        action=PermissionAction.READ,
        scope="./note.txt",
        reason="ctx read",
    )
    with PermissionContext(gate=gate, request=req) as verdict:
        assert verdict.decision is PermissionDecision.ALLOW


def t_permission_context_denies():
    gate = create_gate(auto_confirm=True)  # default-deny manifest
    req = PermissionRequest(
        action=PermissionAction.NETWORK,
        scope="example.com",
        reason="ctx net",
    )
    try:
        with PermissionContext(gate=gate, request=req):
            pass
    except PermissionDeniedError:
        return
    raise AssertionError("context manager must surface denial")


# ---------------------------------------------------------------------------
# create_default_manifest — sanity
# ---------------------------------------------------------------------------
def t_create_default_manifest():
    m = create_default_manifest()
    assert isinstance(m, PermissionManifest)
    grants = m.grants()
    assert len(grants) > 0
    actions = {g.action for g in grants}
    assert PermissionAction.READ in actions
    assert PermissionAction.WRITE in actions
    assert PermissionAction.EXECUTE in actions


# ---------------------------------------------------------------------------
# _demo — must run without raising
# ---------------------------------------------------------------------------
def t_demo_runs():
    _demo()


# ---------------------------------------------------------------------------
# End-to-end: check a real file via the gate's scan_file
# ---------------------------------------------------------------------------
def t_end_to_end_scan_file():
    fd, path = tempfile.mkstemp(suffix=".py", text=True)
    os.close(fd)
    try:
        with open(path, "w", encoding="utf-8") as f:
            f.write("import os\nos.system('echo hi')\n")
        manifest = PermissionManifest(name="e2e")
        gate = create_gate(manifest=manifest)
        verdicts = gate.scan_file(path)
        assert isinstance(verdicts, list)
        assert len(verdicts) > 0, "expected verdicts for os.system call"
        # All must be DENY (nothing granted)
        assert all(v.decision is PermissionDecision.DENY for v in verdicts)
    finally:
        if os.path.exists(path):
            os.unlink(path)


# ---------------------------------------------------------------------------
# Driver
# ---------------------------------------------------------------------------
CHECKS = [
    ("enums", t_enums),
    ("permission_dataclass", t_permission_dataclass),
    ("manifest", t_manifest),
    ("static_scanner", t_static_scanner),
    ("schema_parser", t_schema_parser),
    ("gate_default_deny", t_gate_default_deny_blocks_undeclared),
    ("gate_allows_declared", t_gate_allows_declared),
    ("gate_sensitive", t_gate_sensitive_requires_confirmation),
    ("gate_check", t_gate_check_function_exists),
    ("ctx_allows", t_permission_context_allows),
    ("ctx_denies", t_permission_context_denies),
    ("default_manifest", t_create_default_manifest),
    ("demo", t_demo_runs),
    ("e2e_scan_file", t_end_to_end_scan_file),
]

if __name__ == "__main__":
    for name, fn in CHECKS:
        _check(name, fn)
    if FAILURES:
        print("SELFTEST FAILED:")
        for line in FAILURES:
            print("  -", line)
        sys.exit(1)
    print(f"SELFTEST OK — {len(CHECKS)} checks passed")
    sys.exit(0)