#!/usr/bin/env python3
"""权限越界检测 —— 代码实际行为 vs manifest 声明的权限。

为什么必须有这一层：
  光有「声明」没用 —— 谁都可以声明得规规矩矩，然后在代码里干别的。
  声明只有配上**静态核查**才有意义。

判断原则
  1. **声明之外的能力 = 越界**（critical）。不声明的能力，运行时一律不给。
  2. **静态解析不出来的**不算通过也不算越界，单独报 medium 让人复核。
     宁可让人看一眼，也不假装检查过了。
  3. **声明了但没用**报 low（声明过宽 = 该收窄）。

局限（诚实写在报告里）
  **不做真正的数据流分析**。只做「本文件内的变量 → 路径」的简单映射。
  跨文件、函数返回值、运行时拼接出来的路径，本模块只能标"无法静态确定"。
  这是**第一道筛子**，不是最后一道。运行时沙箱仍然是必需的。
"""
from __future__ import annotations

import fnmatch
import json
import os
import re
import sys
from pathlib import Path

CAPS = ["fs:read", "fs:write", "net:out", "exec", "env", "listen"]

TEXT_EXT = {".py", ".js", ".mjs", ".cjs", ".ts", ".sh", ".bash", ".ps1", ".bat", ".cmd"}

# 包自己的目录默认可读写，不需要声明
PACK_DIR_HINT = re.compile(r"(HERE|SELF|PACK|ROOT|BASE|DIR|PWD)", re.I)
PACK_DIR_VALUE = "$INSTALL_DIR"

STR_LIT = re.compile(r"""^[fbru]{0,2}["']([^"'\n]*)["']$""")


# ─────────────────────────────────────── 小工具：解析一行

def _split_top(expr: str) -> list[str]:
    """按顶层逗号切分（不切进括号和字符串里）。"""
    out, depth, start, q = [], 0, 0, None
    for i, ch in enumerate(expr):
        if q:
            if ch == q and expr[i - 1] != "\\":
                q = None
            continue
        if ch in "\"'":
            q = ch
        elif ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        elif ch == "," and depth == 0:
            out.append(expr[start:i])
            start = i + 1
    out.append(expr[start:])
    return [x.strip() for x in out if x.strip()]


def _args_of(line: str, lp: int) -> list[str]:
    """lp 指向 '(' 的位置，返回该括号内的顶层参数。"""
    depth, start, q = 0, lp + 1, None
    for i in range(lp, len(line)):
        ch = line[i]
        if q:
            if ch == q and line[i - 1] != "\\":
                q = None
            continue
        if ch in "\"'":
            q = ch
        elif ch == "(":
            depth += 1
            if depth == 1:
                start = i + 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return _split_top(line[start:i])
    return []


def _lit(s: str) -> str | None:
    m = STR_LIT.match(s.strip())
    return m.group(1) if m else None


def _receiver_before(line: str, idx: int) -> str:
    """取 idx 之前那个方法调用的接收者表达式。"""
    j, depth = idx, 0
    while j > 0:
        ch = line[j - 1]
        if ch in ")]}":
            depth += 1
        elif ch in "([{":
            if depth == 0:
                break
            depth -= 1
        elif ch in "=,;" and depth == 0:
            break
        j -= 1
    return line[j:idx].strip()


def _path_from(expr: str, varmap: dict) -> str | None:
    """把表达式解析成路径；解析不出返回 None（= 无法静态确定）。"""
    e = expr.strip().strip("()").strip()
    if not e:
        return None

    lit = _lit(e)
    if lit is not None:
        return lit

    # 变量 → 查本文件内的映射
    if re.match(r"^[A-Za-z_]\w*$", e):
        return varmap.get(e)

    # Path("x")
    m = re.match(r"""^Path\(\s*([^)]+?)\s*\)$""", e)
    if m:
        return _path_from(m.group(1), varmap)

    # Path(__file__).resolve().parent 之类 → 包目录
    if "__file__" in e and ".parent" in e:
        return PACK_DIR_VALUE

    # 用 / 拼起来的：Path.home()/"a"/"b"  或  HERE/"a"
    if "/" in e:
        parts = _split_top(e.replace(" / ", "/")) if " / " in e else None
        if parts is None:
            parts = [p for p in e.split("/")]
        parts = [p.strip() for p in parts if p.strip()]
        if parts:
            head = parts[0]
            segs = []
            for p in parts[1:]:
                l = _lit(p)
                if l is None:
                    return None
                segs.append(l)
            if "Path.home()" in head or head in ("HOME", "home"):
                return "~/" + "/".join(segs)
            if head in varmap and varmap[head] == PACK_DIR_VALUE:
                return f"{PACK_DIR_VALUE}/" + "/".join(segs) if segs else PACK_DIR_VALUE
            if PACK_DIR_HINT.search(head) and re.match(r"^[A-Za-z_]\w*$", head):
                return f"{PACK_DIR_VALUE}/" + "/".join(segs) if segs else PACK_DIR_VALUE
    return None


def _norm_path(p: str) -> str:
    """路径归一化：反斜杠 → 正斜杠、去尾斜杠、`~` → 真实主目录。

    ⚠️ **两侧都要归一**（2026-09-24 审查实测）：pattern 侧展开 `~` 而 actual 侧
    不展开的话，AST 引擎产出的字面 `~/Pictures/a.txt`（pyast 对 Path.home() 的
    表示）永远匹配不上展开后的 `C:/Users/…/Pictures/**` —— 按 docs/权限规范.md
    推荐写法声明的干净包会被判 critical 越界 + 声明过宽（自相矛盾）。
    """
    p = p.replace("\\", "/").rstrip("/")
    if p.startswith("~"):
        p = str(Path.home()).replace("\\", "/") + p[1:]
    return p


def match_path(patterns: list[str], actual: str) -> bool:
    a = _norm_path(actual)
    if a.startswith(PACK_DIR_VALUE):
        return True                      # 包自己的目录，默认放行
    for pat in patterns or []:
        p = _norm_path(pat)
        base = p[:-3] if p.endswith("/**") else p
        if p.endswith("/**"):
            if a == base or a.startswith(base + "/"):
                return True
        elif any(c in p for c in "*?["):
            if fnmatch.fnmatch(a, p):
                return True
        elif a == p or a.startswith(p + "/"):
            return True
    return False


# ─────────────────────────────────────── 主：提取实际用到的能力

METHODS_PATH = ("read_text", "read_bytes", "write_text", "write_bytes",
                "mkdir", "unlink", "touch", "rmdir")
WRITE_METHODS = {"write_text", "write_bytes", "mkdir", "unlink", "touch", "rmdir"}
NET_CALL_RE = re.compile(
    r"""urllib\.request|urlopen|requests\.(get|post|put|delete|patch|request)|"""
    r"""httpx\.(get|post|put|delete|patch|Client|AsyncClient)|socket\.(socket|create_connection)""")
URL_RE = re.compile(r"""(https?://([A-Za-z0-9._-]+))""")
OPEN_IPC = re.compile(r"""\bopen\s*\(""")
SUB_CALL = re.compile(
    r"""subprocess\.(run|call|Popen|check_output|check_call)\(\s*|os\.system\(\s*|os\.popen\(\s*""")
ENV_RE = re.compile(
    r"""os\.environ(?:\.get)?\s*[\[(]\s*["']([A-Z][A-Z0-9_]{2,})["']|getenv\s*\(\s*["']([A-Z][A-Z0-9_]{2,})["']""")
LISTEN_RE = re.compile(r"""(?:HTTPServer|ThreadingHTTPServer|serve)\(\s*\(\s*["']([^"']+)["']\s*,\s*(\d+)""")


def _varmap(lines: list[str]) -> dict:
    """本文件内 `NAME = <路径表达式>` 的简单映射（不跨文件、不跨函数作用域）。"""
    vm: dict[str, str] = {}
    for ln in lines:
        m = re.match(r"^\s*([A-Za-z_]\w*)\s*=\s*(.+?)\s*$", ln)
        if not m:
            continue
        name, rhs = m.group(1), m.group(2)
        if "__file__" in rhs and ".parent" in rhs:
            vm[name] = PACK_DIR_VALUE
            continue
        p = _path_from(rhs, vm)
        if p and p != PACK_DIR_VALUE:
            vm[name] = p
        elif PACK_DIR_HINT.search(name) and "Path" in rhs:
            vm[name] = PACK_DIR_VALUE
    return vm


def _extract_usages_regex(root: Path) -> list[dict]:
    uses: list[dict] = []
    for p in sorted(root.rglob("*")):
        if not p.is_file() or p.suffix.lower() not in TEXT_EXT:
            continue
        try:
            lines = p.read_text(encoding="utf-8", errors="ignore").splitlines()
        except Exception:
            continue
        rel = str(p.relative_to(root)).replace("\\", "/")
        vm = _varmap(lines)

        def rec(cap, val, why, ln, i, resolvable=True):
            uses.append({"cap": cap, "value": val, "file": rel, "line": i,
                         "evidence": ln.strip()[:180], "why": why,
                         "resolvable": resolvable})

        for i, ln in enumerate(lines, 1):
            # ── fs: open(路径, 模式)
            for m in OPEN_IPC.finditer(ln):
                args = _args_of(ln, ln.index("(", m.start()))
                if not args:
                    continue
                path = _path_from(args[0], vm)
                mode = _lit(args[1]) if len(args) > 1 else ""
                write = bool(mode) and any(c in mode for c in "wax")
                cap = "fs:write" if write else "fs:read"
                if path:
                    rec(cap, path, "以写模式打开" if write else "读取文件", ln, i)
                else:
                    rec(cap, "(无法静态确定)", f"open({args[0][:40]}) 的路径不是字面量", ln, i, False)

            # ── fs: 路径对象上的方法
            for meth in METHODS_PATH:
                for m in re.finditer(r"\." + meth + r"\s*\(", ln):
                    recv = _receiver_before(ln, m.start())
                    path = _path_from(recv, vm)
                    cap = "fs:write" if meth in WRITE_METHODS else "fs:read"
                    if path:
                        rec(cap, path, f"调用 .{meth}()", ln, i)
                    elif recv and recv not in ("self", "cls"):
                        rec(cap, "(无法静态确定)", f".{meth}() 的接收者 {recv[:40]} 解析不出路径",
                            ln, i, False)

            # ── net
            for m in URL_RE.finditer(ln):
                rec("net:out", m.group(2), "发起网络请求", ln, i)
            if NET_CALL_RE.search(ln) and not URL_RE.search(ln):
                rec("net:out", "(无法静态确定)", "目标主机来自变量或配置", ln, i, False)

            # ── exec
            for m in SUB_CALL.finditer(ln):
                lp = ln.index("(", m.start())
                args = _args_of(ln, lp)
                if not args:
                    continue
                a0 = args[0].strip()
                tgt = None
                if a0.startswith("["):
                    inner = _split_top(a0[1:-1] if a0.endswith("]") else a0[1:])
                    if inner:
                        if "sys.executable" in inner[0] or "__file__" in inner[0]:
                            tgt = "(自解释器)"
                        else:
                            tgt = _lit(inner[0])
                else:
                    l = _lit(a0)
                    if l:
                        tgt = os.path.basename(l.split()[0]) if l.split() else l
                    elif a0 == "sys.executable" or "__file__" in a0:
                        tgt = "(自解释器)"
                    elif re.match(r"^[A-Za-z_]\w*$", a0) and a0 in vm:
                        tgt = os.path.basename(str(vm[a0]).split()[0])
                if tgt:
                    rec("exec", tgt, "执行外部命令", ln, i)
                else:
                    rec("exec", "(无法静态确定)", f"命令来自变量 {a0[:40]}", ln, i, False)

            # ── env
            for m in ENV_RE.finditer(ln):
                rec("env", m.group(1) or m.group(2), "读取环境变量", ln, i)

            # ── listen
            m = LISTEN_RE.search(ln)
            if m:
                rec("listen", f"{m.group(1)}:{m.group(2)}", "监听端口", ln, i)

    seen, uniq = set(), []
    for u in uses:
        k = (u["cap"], u["value"], u["file"])
        if k in seen:
            continue
        seen.add(k)
        uniq.append(u)
    return uniq


# ─────────────────────────────────────── 引擎选择

def extract_usages(root: Path, engine: str = "auto") -> list[dict]:
    """提取能力使用点。

    两个引擎并存，是为了让"换引擎有没有变好"**可量化**：

      · `ast`（默认）—— 语法级。分得清"第 1 个参数是路径、第 2 个是模式"、
        知道路径在**接收者**上、能求值 `A / B` 拼接。**无结构性误报。**
      · `regex` —— 旧实现。保留做对照（`--engine regex`），也是 AST 解析
        失败时的兜底。

    什么时候该退回 regex：文件语法错误到 `ast.parse` 都过不去 ——
    这时候**报出来**比静默跳过强（pyast 会把这类文件报成一条 unresolved）。
    """
    if engine in ("auto", "ast"):
        try:
            import pyast
            return pyast.extract(root)
        except ImportError as e:
            print(f"[!] pyast 模块缺失（{e}），退回正则引擎", file=sys.stderr)
        except Exception as e:
            if engine == "ast":
                raise
            print(f"[!] AST 引擎出错，退回正则引擎：{e!r}", file=sys.stderr)
    return _extract_usages_regex(root)

def check(root: Path, manifest: dict) -> tuple[list[dict], dict]:
    findings: list[dict] = []
    perms = manifest.get("permissions")
    if perms is None:
        findings.append({
            "check": "permissions", "severity": "critical", "file": "manifest.json",
            "line": None, "evidence": "没有 permissions 段",
            "why": "包没有声明它要用哪些能力 —— 不许上台",
            "fix": "补 permissions 段（六个字段都要写，空数组 = 明确不要）",
        })
        return findings, {"usages": 0, "out_of_scope": 0, "unresolved": 0, "overbroad": 0}

    missing = [k for k in CAPS if k not in perms]
    if missing:
        findings.append({
            "check": "permissions", "severity": "critical", "file": "manifest.json",
            "line": None, "evidence": f"缺字段：{missing}",
            "why": "permissions 六个字段都要写（空数组 = 明确不要，不能省略）",
            "fix": f"补上 {missing}，值可以是 []",
        })

    cred_keys = {c.get("key") for c in (manifest.get("credentials") or [])}
    cred_keys |= {a for c in (manifest.get("credentials") or []) for a in (c.get("aliases") or [])}
    cred_keys.discard(None)
    env_perm = set(perms.get("env") or [])
    for k in sorted(cred_keys - env_perm):
        findings.append({
            "check": "permissions", "severity": "high", "file": "manifest.json",
            "line": None, "evidence": f"credentials 有 {k}，permissions.env 没有",
            "why": "两处声明必须一致，否则运行时不知道给不给它",
            "fix": f"把 {k} 加进 permissions.env",
        })

    uses = extract_usages(root)
    out_of_scope = unresolved = overbroad = soft_unresolved = 0
    used: set[tuple[str, str]] = set()

    for u in uses:
        cap, val = u["cap"], u["value"]
        allowed = perms.get(cap) or []

        if val == "(自解释器)":
            used.add((cap, val))
            continue

        if not u["resolvable"]:
            # **两种"解析不出"必须分开**（2026-09-17）：
            #   soft（参数/循环变量）→ low，纯提醒。每个函数都有参数，
            #     全报成 medium 的话报告会被几十条"无法静态确定"淹掉 ——
            #     **一栏全是噪音，等于没有这一栏。**
            #   非 soft（真的算不出来）→ medium，值得看一眼。
            soft = bool(u.get("soft"))
            if soft:
                soft_unresolved += 1
            else:
                unresolved += 1
            findings.append({
                "check": "permissions-unresolved",
                "severity": "low" if soft else "medium",
                "value": val,
                "file": u["file"], "line": u["line"], "evidence": u["evidence"],
                "why": (f"{u['why']}，但这是**函数参数或循环变量**（正常写法）"
                        if soft else
                        f"{u['why']}，但静态解析不出来 —— 可能没问题，也可能越界"),
                "fix": ("不用管；想让报告更干净，可在函数入口加一次路径断言"
                        if soft else
                        "改成字面量，或确认这一处确实在声明范围内；运行时沙箱会兜底"),
            })
            continue

        ok = False
        if cap in ("fs:read", "fs:write"):
            ok = match_path(allowed, val)
        elif cap == "net:out":
            ok = any(val == h or val.endswith("." + h) for h in allowed)
        elif cap in ("exec", "env", "listen"):
            ok = val in allowed or (cap == "listen" and val.split(":")[-1] in allowed)

        if ok:
            used.add((cap, val))
        else:
            out_of_scope += 1
            findings.append({
                "check": "permission-violation", "severity": "critical",
                "value": val, "cap": cap,
                "file": u["file"], "line": u["line"], "evidence": u["evidence"],
                "why": f"用了 {cap} = {val}，但 manifest 只声明了 {allowed or '（空）'}",
                "fix": f"要么把 {val} 加进 permissions.{cap}（并说明为什么需要），"
                       f"要么把代码改成不碰它",
            })

    # 「声明了但代码里没用到」：用**语义匹配**判，不能用字符串相等 ——
    # 声明写 `~/Pictures/**`、代码用 `Path.home()/"Pictures"/x` 时，
    # actual 是展开后的绝对路径，跟声明原文永远对不上（2026-09-24 审查实测：
    # 同一个包曾同时拿到「越界 critical」+「声明过宽 low」两条互斥结论）。
    for cap in ("fs:read", "fs:write", "net:out", "exec"):
        used_vals = {v for c, v in used if c == cap}
        for val in (perms.get(cap) or []):
            if val == PACK_DIR_VALUE + "/**":
                continue
            if cap in ("fs:read", "fs:write"):
                in_use = any(match_path([val], v) for v in used_vals)
            else:
                in_use = val in used_vals
            if not in_use:
                overbroad += 1
                findings.append({
                    "check": "permission-overbroad", "severity": "low",
                    "value": val, "cap": cap,
                    "file": "manifest.json", "line": None, "evidence": f"{cap}: {val}",
                    "why": f"声明了 {cap}={val} 但代码里没用到",
                    "fix": "收窄声明 —— 声明范围越小，用户越敢装",
                })

    return findings, {"usages": len(uses), "out_of_scope": out_of_scope,
                      "unresolved": unresolved, "soft_unresolved": soft_unresolved,
                      "overbroad": overbroad}


if __name__ == "__main__":
    root = Path(sys.argv[1]).resolve()
    man = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    f, st = check(root, man)
    print(json.dumps({"findings": f, "stats": st}, ensure_ascii=False, indent=2))
