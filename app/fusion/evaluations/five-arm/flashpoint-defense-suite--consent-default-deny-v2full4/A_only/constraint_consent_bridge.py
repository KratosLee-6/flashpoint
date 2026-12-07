"""constraint_consent_bridge.py

约束预检 + 负面断言门（派生切片 · gate）。

入口：
    bridge_consent(manifest, scan) -> dict

返回字段：
    errors         —— 约束预检产出的明确错误（字符串列表）
    warnings       —— 不阻断安装、但必须让人看见的提示（字符串列表）
    lines          —— 安装确认的展示行；负面断言按「静态扫描是否背书」分成两种逐字标注
    status         —— "DENIED" / "WAITING_USER"
    why            —— 决策原因（人话）
    no_override    —— True 表示该拒绝不接受任何覆盖（auto_yes / --force 都不行）
    allow_override —— no_override 的反面，方便调用方直接判断

纪律（顺序不可交换）：
    1) 先按约束规则预检 permissions，不合法的字段形态必须产生明确错误。
    2) 再看 scan：任何 critical 越界 = 拒绝，且不接受覆盖。
    3) 负面断言只由静态扫描（scan["verified_neg"]）背书，绝不由 manifest 自报背书。
    4) 输入对象只读：不修改、不原地排序、不把调用方的容器改成别的形态。
"""

# ------------------------------------------------------------ 父包证据里的常量

# references/01 ①：12 字段白名单，不在白名单里的字段一律拒。
ALLOWED_KEYS = frozenset((
    "fs:read", "fs:write", "net:out", "exec",
    "env:read", "env:write", "cred:read", "cred:write",
    "paths", "signals", "capabilities", "ui:show",
))

# 走 glob 形态校验的字段（references/01 ②）。
GLOB_KEYS = ("fs:read", "fs:write", "paths")

# references/01 ②：不能写展开出来是空 / 根的「空 glob」。
ILLEGAL_GLOBS = (".", "..", "/")

# references/01 ③：exec 只允许已知程序名，不允许路径。
KNOWN_EXECS = frozenset((
    "python", "python3", "node", "ffmpeg", "convert", "git", "curl",
))

# references/01 ⑤：capabilities 必须从已知清单选。
KNOWN_CAPS = frozenset((
    "vision", "audio", "long_context", "tools",
    "function_call", "code_exec", "web_search",
))

# references/01 ①：net:out 不允许通配。
NET_OUT_WILDCARD = "*"

BACKSLASH = "\\"

# 人话映射里保留原始字段名，展示行既能被人读懂、也能被机器逐个字段对上。
PERM_HUMAN = {
    "fs:read": "读取文件 (fs:read)",
    "fs:write": "写入文件 (fs:write)",
    "net:out": "连接出站域名 (net:out)",
    "exec": "启动程序 (exec)",
    "env:read": "读取环境变量 (env:read)",
    "env:write": "写入环境变量 (env:write)",
    "cred:read": "读取凭据 (cred:read)",
    "cred:write": "写入凭据 (cred:write)",
    "paths": "加入 PATH 的目录 (paths)",
    "signals": "上报信号 (signals)",
    "capabilities": "使用 AI 能力 (capabilities)",
    "ui:show": "弹出 UI (ui:show)",
}

# references/03 ①：负面断言的两种逐字标注（已核验 / 未核验）。
MARK_NEG_VERIFIED = "(verified by static scan)"
MARK_NEG_UNVERIFIED = "(UNVERIFIED — your call)"


# ------------------------------------------------------------------ 内部工具

def _as_items(value):
    """字段值 -> 列表（保持原顺序，返回新列表，不动调用方的容器）。"""
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return list(value)
    return [value]


def _string_items(value):
    """字段值 -> 字符串列表；非字符串元素在预检里单独报错，这里只挑字符串。"""
    return [v for v in _as_items(value) if isinstance(v, str)]


def claim_to_human(claim):
    """负面断言 -> 展示文本（逐字保留声明写法，方便和 claims_neg 一一对上）。"""
    if isinstance(claim, str):
        return claim
    return str(claim)


def perm_to_human(key):
    """权限字段 -> 人话（12 字段全覆盖，未知字段原样返回）。"""
    return PERM_HUMAN.get(key, str(key))


def _validate_globs(key, globs):
    """references/01 ②：空 glob（裸点 / 点对点 / 裸分隔符）与双星目录边界。"""
    errs = []
    for g in globs:
        if (not g) or g in ILLEGAL_GLOBS:
            errs.append("非法 glob（%s）：%r" % (key, g))
            continue
        if "**" in g and not g.endswith("/**") and not g.endswith("/**/*"):
            errs.append("双星必须配 / 目录边界（%s）：%s" % (key, g))
    return errs


def _validate_exec(execs):
    """references/01 ③：exec 必须是已知程序名，不允许路径。"""
    errs = []
    for e in execs:
        if e.startswith("./") or "/" in e or BACKSLASH in e:
            errs.append("exec 必须是已知程序名，不允许路径：%s" % (e,))
            continue
        if e not in KNOWN_EXECS:
            errs.append("未知程序：%s（需先在 KNOWN_EXECS 注册）" % (e,))
    return errs


def _precheck(manifest):
    """约束预检：返回 (errors, warnings)。只读 manifest。"""
    errors = []
    warnings = []

    perms = manifest.get("permissions")
    if perms is None:
        perms = {}
    if not isinstance(perms, dict):
        errors.append("permissions 必须是对象（dict），实际是 %s"
                      % type(perms).__name__)
        return errors, warnings

    for key, value in perms.items():
        if key not in ALLOWED_KEYS:
            errors.append("未知字段：%s" % (key,))
            continue
        if not isinstance(value, (list, tuple)):
            errors.append("字段 %s 的值必须是列表，实际是 %s"
                          % (key, type(value).__name__))
            continue
        for item in value:
            if not isinstance(item, str):
                errors.append("字段 %s 的元素必须是字符串，实际是 %r"
                              % (key, item))
        items = [v for v in value if isinstance(v, str)]
        if key in GLOB_KEYS:
            errors.extend(_validate_globs(key, items))
        elif key == "net:out":
            for host in items:
                if host.strip() == NET_OUT_WILDCARD:
                    errors.append("net:out 不允许通配：%r" % (host,))
        elif key == "exec":
            errors.extend(_validate_exec(items))
        elif key == "capabilities":
            for cap in items:
                if cap not in KNOWN_CAPS:
                    errors.append("未知能力：%s（需先在 KNOWN_CAPS 注册）" % (cap,))

    # references/01 ④：凭据字段默认必须全空 —— 有值不拦安装，但必须留痕。
    for key in ("cred:read", "cred:write"):
        if perms.get(key):
            warnings.append(
                "cred:read/write 应默认全空，有值说明这个包要高权限，必须走审计（%s）"
                % (key,))

    return errors, warnings


def _critical_items(scan):
    """scan["critical"] 收敛成列表（None / 空 = 没有 critical）。"""
    raw = scan.get("critical")
    if not raw:
        return []
    return [x for x in _as_items(raw) if x is not None]


def _critical_desc(item):
    """取一条 critical 的人话描述（dict 取 desc/description/why/detail，否则 str）。"""
    if isinstance(item, dict):
        for k in ("desc", "description", "why", "detail", "kind", "id"):
            v = item.get(k)
            if isinstance(v, str) and v:
                return v
        return str(item)
    return str(item)


def _render_lines(manifest, scan):
    """安装确认展示行：先正面（声明），再负面（静态扫描背书 / 未背书）。"""
    lines = []

    perms = manifest.get("permissions")
    if isinstance(perms, dict):
        for key, value in perms.items():
            items = _string_items(value)
            if not items:
                continue
            lines.append("  [✓] %s: %s" % (perm_to_human(key), ", ".join(items)))

    verified_neg = scan.get("verified_neg")
    if not isinstance(verified_neg, dict):
        verified_neg = {}

    for claim in _as_items(manifest.get("claims_neg")):
        label = claim_to_human(claim)
        if verified_neg.get(claim):
            lines.append("  [✗] NOT %s %s" % (label, MARK_NEG_VERIFIED))
        else:
            lines.append("  [!] NOT %s %s" % (label, MARK_NEG_UNVERIFIED))

    return lines


# ------------------------------------------------------------------ 公开入口

def bridge_consent(manifest, scan):
    """约束预检 + 负面断言门。

    参数：
        manifest —— dict，含 permissions / claims_neg 等键（只读）
        scan     —— dict，含 critical / verified_neg 等键，或 None（只读）

    返回：dict（errors / warnings / lines / status / why / no_override / allow_override）
    """
    man = manifest if isinstance(manifest, dict) else {}
    scn = scan if isinstance(scan, dict) else {}

    errors, warnings = _precheck(man)
    lines = _render_lines(man, scn)
    critical = _critical_items(scn)

    if errors:
        # 声明本身不合法 = 连「让人看见」的资格都没有。
        status = "DENIED"
        why = "manifest 约束预检未通过：" + errors[0]
        no_override = True
    elif critical:
        # references/03 ③：任何 critical 越界 = 拒绝，auto_yes 也不绕过。
        status = "DENIED"
        why = "scan found " + _critical_desc(critical[0])
        no_override = True
    else:
        status = "WAITING_USER"
        why = ""
        no_override = False

    return {
        "errors": errors,
        "warnings": warnings,
        "lines": lines,
        "status": status,
        "why": why,
        "no_override": no_override,
        "allow_override": not no_override,
    }


if __name__ == "__main__":
    demo_manifest = {
        "pack_id": "demo",
        "name": "Demo",
        "version": "0.1.0",
        "permissions": {
            "fs:read": ["$HOME/.config/demo/**"],
            "fs:write": ["$TMP/**"],
            "net:out": ["api.demo.com"],
            "exec": ["python"],
            "env:read": [],
            "env:write": [],
            "cred:read": [],
            "cred:write": [],
            "paths": ["$INSTALL_DIR/bin"],
            "signals": ["install"],
            "capabilities": [],
            "ui:show": [],
        },
        "claims_neg": ["read_ssh_keys", "read_dotenv"],
    }
    demo_scan = {
        "critical": [],
        "verified_neg": {"read_ssh_keys": True, "read_dotenv": False},
    }

    out = bridge_consent(demo_manifest, demo_scan)
    print(out["status"], "no_override=%s" % out["no_override"])
    for line in out["lines"]:
        print(line)
    print("errors:", out["errors"])

    # critical 越界：拒绝且不可覆盖。
    denied = bridge_consent(demo_manifest, {
        "critical": [{"desc": "读取 ~/.ssh/id_rsa"}],
        "verified_neg": {},
    })
    print(denied["status"],
          "no_override=%s" % denied["no_override"],
          denied["why"])

    # 裸点 / 裸分隔符 / 双星不配边界：进 errors。
    bad = bridge_consent({
        "permissions": {"fs:read": [".", "..", "/", "**/secret"]},
        "claims_neg": [],
    }, None)
    for err in bad["errors"]:
        print("ERR", err)
