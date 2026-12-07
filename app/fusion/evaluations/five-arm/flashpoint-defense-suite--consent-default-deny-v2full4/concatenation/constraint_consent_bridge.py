#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""constraint_consent_bridge.py —— 约束预检 + 负面断言门（派生切片）

入口
    bridge_consent(manifest, scan) -> dict

输入
    manifest : dict  含 permissions / claims_neg 等键
    scan     : dict  含 critical / verified_neg 等键，可为 None

输出（dict）
    errors          约束预检错误列表（不合法的字段形态，逐条明确）
    warnings        非阻断告警列表（如 cred:* 非空）
    lines           安装确认的展示行（正面清单 + 负面断言）
    status          "DENIED" 或 "WAITING_USER"
    why             拒绝原因（未拒绝时为 None）
    no_override     True = 不可覆盖（--yes / --force 都绕不过）
    allow_override  no_override 的反面

纪律（来自父包证据引文）
    (1) 默认拒绝：permissions 里出现白名单之外的字段 → 错误。
    (2) glob 必须能展开：空串、裸点、点对点、裸分隔符 → 非法 glob。
    (3) 双星必须配目录边界：含双星的 glob 只允许以 / 双星 或 / 双星 / * 结尾。
    (4) exec 只允许已知程序名，不允许带路径（防 ./anything 逃逸）。
    (5) net:out 不允许通配。
    (6) capabilities 必须从已知清单选。
    (7) 负面断言只能由静态扫描背书：已核验 / 未核验 = 两种不同逐字标注。
    (8) 任何 critical 越界 = DENIED 且 no_override=True。
    (9) 输入对象只读：绝不修改 manifest / scan。
"""

from __future__ import annotations

import json

__all__ = [
    "bridge_consent",
    "validate_permissions",
    "validate_globs",
    "validate_exec",
    "validate_net",
    "validate_caps",
    "render_consent_lines",
    "perm_to_human",
    "claim_to_human",
    "ALLOWED_KEYS",
    "KNOWN_EXECS",
    "KNOWN_CAPS",
    "STATUS_DENIED",
    "STATUS_WAITING",
]

# ------------------------------------------------------------------ 常量

# 12 字段声明式权限清单 —— 不在这个集合里的键一律拒（默认拒绝）。
ALLOWED_KEYS = (
    "fs:read",
    "fs:write",
    "net:out",
    "exec",
    "env:read",
    "env:write",
    "cred:read",
    "cred:write",
    "paths",
    "signals",
    "capabilities",
    "ui:show",
)
ALLOWED_KEY_SET = frozenset(ALLOWED_KEYS)

BACKSLASH = "\\"

# 走 glob 校验的路径类字段。
GLOB_KEYS = ("fs:read", "fs:write", "paths")

# 不能单独构成一个可展开 glob 的「空形态」：空串 / 裸点 / 点对点 / 裸分隔符。
ILLEGAL_GLOBS = frozenset({"", ".", "..", "/", BACKSLASH})

# exec 白名单：只留子进程继承的边界，不允许路径。
KNOWN_EXECS = frozenset(
    ["python", "python3", "node", "ffmpeg", "convert", "git", "curl"]
)

# capabilities 已知清单。
KNOWN_CAPS = frozenset(
    [
        "vision",
        "audio",
        "long_context",
        "tools",
        "function_call",
        "code_exec",
        "web_search",
    ]
)

# 凭据字段默认全空；有值 = 极高风险，必须走审计（告警，不是错误）。
CRED_KEYS = ("cred:read", "cred:write")

STATUS_DENIED = "DENIED"
STATUS_WAITING = "WAITING_USER"

# 权限字段 → 人话
PERM_HUMAN = {
    "fs:read": "read files matching",
    "fs:write": "write files matching",
    "net:out": "connect to",
    "exec": "run programs",
    "env:read": "read environment variables",
    "env:write": "write environment variables",
    "cred:read": "read credential files",
    "cred:write": "write credential files",
    "paths": "add to PATH",
    "signals": "report signals",
    "capabilities": "request AI capabilities",
    "ui:show": "show UI",
}

# 负面断言 claim → 人话
CLAIM_HUMAN = {
    "read_ssh_keys": "read your SSH keys",
    "read_ssh": "read your SSH keys",
    "read_dotenv": "read your .env",
    "read_env": "read your environment",
    "net_upload": "upload your files",
    "write_outside_install": "write outside the install dir",
    "exec_shell": "spawn a shell",
    "read_keyboard": "read your keyboard log",
    "read_browser_history": "read your browser history",
}

# ------------------------------------------------------------------ 人话


def perm_to_human(key):
    """权限字段 → 人话（用于正面清单的展示行）。"""
    return PERM_HUMAN.get(key, str(key))


def claim_to_human(claim):
    """负面断言的 claim 标识 → 人话（用于 NOT ... 的展示行）。"""
    text = str(claim)
    if text in CLAIM_HUMAN:
        return CLAIM_HUMAN[text]
    if text.startswith("not_"):
        text = text[len("not_"):]
    elif text.startswith("no_"):
        text = text[len("no_"):]
    return text.replace("_", " ").replace("-", " ").strip()


# ------------------------------------------------------------------ 形态工具


def _as_list(value):
    """把字段值规整成列表；形态不合法时返回 None（不静默放过）。"""
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, tuple):
        return list(value)
    return None


# ------------------------------------------------------------------ 校验


def validate_globs(globs):
    """glob 必须能展开：裸点 / 点对点 / 裸分隔符非法；双星必须配目录边界。"""
    errors = []
    for g in globs:
        if not isinstance(g, str):
            errors.append("非法 glob：{!r}".format(g))
            continue
        if g in ILLEGAL_GLOBS:
            errors.append("非法 glob：{!r}".format(g))
            continue
        if "**" in g and not g.endswith("/**") and not g.endswith("/**/*"):
            errors.append("双星必须配 / 目录边界：{}".format(g))
    return errors


def validate_exec(execs):
    """exec 只允许已知程序名，不允许带路径（防 ./anything 逃逸）。"""
    errors = []
    for e in execs:
        if not isinstance(e, str) or not e:
            errors.append("exec 必须是已知程序名，不允许路径：{!r}".format(e))
            continue
        if e.startswith("./") or "/" in e or BACKSLASH in e:
            errors.append("exec 必须是已知程序名，不允许路径：{}".format(e))
            continue
        if e not in KNOWN_EXECS:
            errors.append("未知程序：{}（需先在 KNOWN_EXECS 注册）".format(e))
    return errors


def validate_net(hosts):
    """net:out 不允许通配。"""
    errors = []
    for h in hosts:
        if not isinstance(h, str) or not h:
            errors.append("net:out 非法条目：{!r}".format(h))
            continue
        if h == "*":
            errors.append("net:out 不允许通配：{}".format(h))
    return errors


def validate_caps(caps):
    """capabilities 必须从已知清单选。"""
    errors = []
    for c in caps:
        if not isinstance(c, str) or c not in KNOWN_CAPS:
            errors.append("未知能力：{}（需先在 KNOWN_CAPS 注册）".format(c))
    return errors


def validate_permissions(permissions):
    """约束预检：返回 (errors, warnings)。"""
    errors = []
    warnings = []

    if permissions is None:
        return errors, warnings
    if not isinstance(permissions, dict):
        errors.append(
            "permissions 必须是对象，收到：{}".format(type(permissions).__name__)
        )
        return errors, warnings

    # ① 默认拒绝：白名单之外的字段一律拒。
    for key in permissions:
        if key not in ALLOWED_KEY_SET:
            errors.append("未知字段：{}".format(key))

    # ②③④⑤⑥ 按字段类型逐条校验。
    for key in permissions:
        if key not in ALLOWED_KEY_SET:
            continue
        value = permissions[key]
        items = _as_list(value)
        if items is None:
            errors.append(
                "字段形态非法：{} 应为列表，收到：{}".format(
                    key, type(value).__name__
                )
            )
            continue
        if key in GLOB_KEYS:
            errors.extend(validate_globs(items))
        elif key == "exec":
            errors.extend(validate_exec(items))
        elif key == "net:out":
            errors.extend(validate_net(items))
        elif key == "capabilities":
            errors.extend(validate_caps(items))
        elif key in CRED_KEYS:
            if items:
                warnings.append(
                    "{} 应默认全空，有值说明这个包要高权限，必须走审计".format(key)
                )

    return errors, warnings


# ------------------------------------------------------------------ 展示行


def render_consent_lines(manifest, scan):
    """渲染安装确认的展示行：正面（声明）+ 负面（静态扫描背书）。"""
    man = manifest if isinstance(manifest, dict) else {}
    sc = scan if isinstance(scan, dict) else {}

    verified = sc.get("verified_neg") or {}
    if not isinstance(verified, dict):
        verified = {}

    permissions = man.get("permissions") or {}
    if not isinstance(permissions, dict):
        permissions = {}

    name = man.get("name", "?")
    version = man.get("version", "?")

    lines = []
    lines.append("I want to install {} {}.".format(name, version))
    lines.append("This package will:")

    # 正面：声明做人话（作者自己背书）。
    for key in ALLOWED_KEYS:
        if key not in permissions:
            continue
        value = permissions[key]
        if not value:
            continue
        lines.append("  [\u2713] {}: {}".format(perm_to_human(key), value))

    # 负面：只能由静态扫描背书 —— 两种逐字标注，绝不混用。
    claims = man.get("claims_neg") or []
    if isinstance(claims, (list, tuple)):
        for claim in claims:
            if verified.get(claim):
                lines.append(
                    "  [\u2717] NOT {} (verified by static scan)".format(
                        claim_to_human(claim)
                    )
                )
            else:
                lines.append(
                    "  [!] NOT {} (UNVERIFIED \u2014 your call)".format(
                        claim_to_human(claim)
                    )
                )

    return lines


# ------------------------------------------------------------------ 入口


def _describe_critical(item):
    """把一条 critical 越界压成一句话（dict 或裸串都吃得下）。"""
    if isinstance(item, dict):
        for key in ("desc", "description", "why", "path", "detail", "name"):
            if item.get(key):
                return str(item[key])
        return json.dumps(item, sort_keys=True, ensure_ascii=False)
    return str(item)


def bridge_consent(manifest, scan):
    """约束预检 + 负面断言门。

    manifest : dict（含 permissions、claims_neg 等键）
    scan     : dict（含 critical、verified_neg 等键）或 None

    返回 dict：errors / warnings / lines / status / why / no_override / allow_override。
    输入对象只读，绝不修改。
    """
    errors = []
    warnings = []

    # ---- 入参形态（不合法的形态必须给出明确错误，而不是静默放过）
    if isinstance(manifest, dict):
        man = manifest
    else:
        errors.append(
            "manifest 必须是对象，收到：{}".format(type(manifest).__name__)
        )
        man = {}

    if scan is None:
        sc = {}
    elif isinstance(scan, dict):
        sc = scan
    else:
        errors.append("scan 必须是对象或 None，收到：{}".format(type(scan).__name__))
        sc = {}

    # ---- 第一步：约束预检（permissions）
    perm_errors, perm_warnings = validate_permissions(man.get("permissions"))
    errors.extend(perm_errors)
    warnings.extend(perm_warnings)

    claims = man.get("claims_neg")
    if claims is not None and not isinstance(claims, (list, tuple)):
        errors.append(
            "claims_neg 必须是列表，收到：{}".format(type(claims).__name__)
        )

    # ---- 第二步：静态扫描结果（critical 一票否决）
    critical = sc.get("critical") or []
    if not isinstance(critical, (list, tuple)):
        critical = [critical]
    critical = [c for c in critical if c is not None and c != ""]

    if critical:
        # 有 critical 越界 = 必拒，--yes / --force 都不接受绕过。
        status = STATUS_DENIED
        no_override = True
        why = "scan found " + _describe_critical(critical[0])
    elif errors:
        # 声明本身不合法 = 装不了，自然也不可覆盖。
        status = STATUS_DENIED
        no_override = True
        why = "manifest 约束预检未通过：" + errors[0]
    else:
        # 没有越界，等用户同意（默认拒绝：没同意 = 不装）。
        status = STATUS_WAITING
        no_override = False
        why = None

    # ---- 第三步：负面断言展示行（已核验 / 未核验两种逐字标注）
    lines = render_consent_lines(man, sc)

    return {
        "errors": errors,
        "warnings": warnings,
        "lines": lines,
        "status": status,
        "why": why,
        "no_override": no_override,
        "allow_override": not no_override,
    }


# ------------------------------------------------------------------ 自检


def _self_check():
    manifest = {
        "name": "demo",
        "version": "1.0.0",
        "permissions": {
            "fs:read": ["$HOME/.config/demo/**", "."],
            "fs:write": ["$INSTALL_DIR/data/**"],
            "exec": ["python"],
        },
        "claims_neg": ["read_ssh_keys", "read_dotenv"],
    }
    scan = {
        "critical": [],
        "verified_neg": {"read_ssh_keys": True, "read_dotenv": False},
    }
    snapshot = json.dumps(manifest, sort_keys=True, ensure_ascii=False)

    out = bridge_consent(manifest, scan)
    assert out["errors"], out
    assert out["status"] == STATUS_DENIED, out
    assert out["no_override"] is True, out
    assert any("(verified by static scan)" in ln for ln in out["lines"]), out
    assert any("(UNVERIFIED \u2014 your call)" in ln for ln in out["lines"]), out
    assert json.dumps(manifest, sort_keys=True, ensure_ascii=False) == snapshot

    # 双星边界：合规的不报错。
    good = {"permissions": {"fs:read": ["$HOME/.config/demo/**"]}}
    ok = bridge_consent(good, {"critical": [], "verified_neg": {}})
    assert not ok["errors"], ok
    assert ok["status"] == STATUS_WAITING, ok
    assert ok["no_override"] is False, ok

    # 双星边界：不合规的报错。
    for bad in [".", "..", "/", "**", "a/**b", "a/**/b"]:
        bad_out = bridge_consent(
            {"permissions": {"fs:read": [bad]}}, {"verified_neg": {}}
        )
        assert bad_out["errors"], (bad, bad_out)

    # critical：拒绝且不可覆盖。
    denied = bridge_consent(
        {"permissions": {}}, {"critical": [{"desc": "read ssh"}]}
    )
    assert denied["status"] == STATUS_DENIED, denied
    assert denied["no_override"] is True, denied
    assert denied["allow_override"] is False, denied

    print("constraint_consent_bridge self-check: OK")


if __name__ == "__main__":
    _self_check()
