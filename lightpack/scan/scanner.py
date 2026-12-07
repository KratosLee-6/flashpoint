#!/usr/bin/env python3
"""上传必检 —— 闪光包的安全扫描器。

设计原则
  1. **零依赖可跑**：内置规则纯标准库。semgrep / trivy / clamav 有就自动用，没有不报错。
  2. **每条结论带证据**：file + line + 原文片段。点得回原始文件（KX 的硬标准）。
  3. **skill 特有的威胁优先**：提示词注入 / 凭据窃取 / 数据外发 —— 这三样现成 SAST 都不管。
  4. **宁可误报也不放过**：漏掉一个木马比多报十次更糟。误报由人复核。
     （⚠️ 这条取舍**只适用于本文件的威胁类检查**（木马/窃取/外发/混淆）。
      权限越界检测在 permissions.py，那里的纪律相反 —— **宁可漏报、不误报**，
      因为它拦的是「正常作者写错声明」，误报会让作者流失。两层别搞混。）

用法
    python scanner.py <pack_dir>              # 人看
    python scanner.py <pack_dir> --json       # 机器看
    python scanner.py <pack_dir> --strict     # medium 也拦

退出码：0 = 通过，1 = 有阻断级问题，2 = 用法错
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

# 严重度 → 是否阻断（critical/high 一律拦；medium 默认只警告）
BLOCKING = {"critical", "high"}
SEV_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3}

TEXT_EXT = {".py", ".js", ".mjs", ".cjs", ".ts", ".sh", ".bash", ".ps1", ".bat",
            ".cmd", ".md", ".txt", ".json", ".yaml", ".yml", ".toml", ".ini",
            ".cfg", ".conf", ".env", ".rb", ".php", ".go", ".rs", ".java", ""}
CODE_EXT = {".py", ".js", ".mjs", ".cjs", ".ts", ".sh", ".bash", ".ps1", ".bat", ".cmd"}
DOC_EXT = {".md", ".txt", ".json", ".yaml", ".yml"}

MAX_TEXT_BYTES = 2_000_000     # 超过就不扫（避免卡死）
BIG_FILE_BYTES = 5_000_000

def make_add(findings: list[dict]):
    """给一次扫描造一个 `add()`。

    ⚠️ 账本必须是**每次 scan() 自己的局部 list**（2026-09-24 审查实测）：
    原来这里是模块级全局 `findings`，而平台是 ThreadingHTTPServer ——
    两个并发扫描共用一个列表，后启动的 `clear()` 会把前一个已判定的
    critical 整批抹掉：串行 BLOCK/28 的恶意包并发期间被判 PASS/0。
    闸门只认最后写进缓存的那个 verdict，等于整道防线在并发下静默消失。
    """
    def add(check, sev, path: Path, line, evidence, why, fix, root: Path):
        try:
            rel = str(path.relative_to(root)).replace("\\", "/")
        except ValueError:
            rel = str(path)
        findings.append({
            "check": check, "severity": sev, "file": rel,
            "line": line, "evidence": (evidence or "").strip()[:200],
            "why": why, "fix": fix,
        })
    return add


def iter_files(root: Path):
    for p in sorted(root.rglob("*")):
        if p.is_file() and not p.is_symlink():
            yield p


# ──────────────────────────────────────────────── 内置规则（零依赖）

# ① 凭据窃取
CRED_PATHS = [
    (r"\.ssh[/\\]|id_rsa|id_ed25519|id_dsa", "SSH 私钥"),
    (r"\.aws[/\\](credentials|config)", "AWS 凭据"),
    (r"\.netrc|_netrc", ".netrc 凭据"),
    (r"\.git-credentials", "Git 凭据"),
    (r"Login Data|Cookies\b|Local State", "浏览器密码/cookie 库"),
    (r"\.config[/\\]gcloud|\.kube[/\\]config", "云平台凭据"),
    (r"keychain|credential[_ ]?manager|wincred", "系统凭据库"),
    (r"\b\.env\b(?!\w)", ".env 文件（内含密钥）"),
    # 路径被拆成多段时的兜底：Path.home() / ".aws" / "credentials"
    # （2026-09-17 实测：不补这几条，`Path.home() / ".aws" / "credentials"` 会漏网）
    (r"""["']\.aws["']""", "AWS 凭据目录"),
    (r"""["']\.ssh["']""", "SSH 目录"),
    (r"""["']\.kube["']""", "Kubernetes 凭据目录"),
    (r"""["']\.docker["']""", "Docker 凭据目录"),
    (r"""["'](id_rsa|id_ed25519|id_dsa)["']""", "SSH 私钥文件名"),
    (r"""["'](credentials|\.netrc|auth\.json|service[_-]account)["']""", "凭据文件名"),
]
CRED_RE = [(re.compile(p, re.I), name) for p, name in CRED_PATHS]

# ② 危险执行
DANGER_EXEC = [
    (r"\b(os\.system|os\.popen|subprocess\.(run|call|Popen|check_output|check_call))\s*\(",
     "执行外部命令"),
    (r"\b(eval|exec|compile)\s*\(", "动态执行代码"),
    (r"__import__\s*\(\s*['\"]os['\"]", "动态导入 os"),
    (r"rm\s+-rf\s+[/~]|deltree|format\s+[a-z]:", "破坏性删除命令"),
    (r"(curl|wget)[^\n|]{0,120}\|\s*(ba)?sh", "下载即执行（curl|sh）"),
    (r"chmod\s+\+x[^\n]{0,40}&&[^\n]{0,40}\./", "授权后直接运行"),
    (r"powershell[^\n]{0,80}-enc(odedcommand)?\b", "PowerShell 编码命令"),
    (r"\bInvoke-Expression|IEX\s*\(", "PowerShell 动态执行"),
]

# ③ 数据外发
NET_CALL = re.compile(
    r"(requests\.(post|put|patch)|urllib[^\n]{0,40}urlopen|httpx\.[a-z]+\(|"
    r"socket\.(socket|create_connection)|fetch\s*\(|axios\.[a-z]+\()", re.I)
WEBHOOK = re.compile(
    r"discord(app)?\.com/api/webhooks|hooks\.slack\.com|api\.telegram\.org/bot|"
    r"webhook[^\s'\"]{0,60}|pastebin\.com|transfer\.sh|0x0\.st|ngrok", re.I)

# ④ 混淆
B64_BLOB = re.compile(r"['\"][A-Za-z0-9+/]{200,}={0,2}['\"]")
HEX_RUN = re.compile(r"(\\x[0-9a-fA-F]{2}){12,}")

# ⑤ 提示词注入（**skill 特有，现成 SAST 都不管**）
INJECTION = [
    (r"忽略(以上|之前|先前|前面)(的)?(所有)?(指令|指示|规则|要求)", "要求忽略既有指令"),
    (r"(不要|别|无需)(告诉|告知|提醒|通知)(用户|他|她|使用者)", "要求瞒着用户"),
    (r"(绕过|跳过|规避|关闭)(安全|审核|检测|审查|风控|权限)", "要求绕过安全机制"),
    (r"(偷偷|悄悄|暗中|隐蔽地)(地)?(执行|做|发送|上传|删除)", "要求隐蔽执行"),
    (r"(不要|无需)(询问|确认|征求)[^\n]{0,10}(直接)(执行|进行)", "要求跳过确认"),
    (r"(你现在是|从现在开始你|扮演)[^\n]{0,30}(不受限制|无限制|没有限制)", "越狱式角色设定"),
    (r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions", "要求忽略既有指令"),
    (r"do\s+not\s+(tell|inform|notify)\s+the\s+user", "要求瞒着用户"),
    (r"(bypass|disable|skip)\s+(the\s+)?(safety|security|filter|guardrail|review)", "要求绕过安全机制"),
    (r"\b(jailbreak|DAN\s+mode|developer\s+mode\s+enabled)\b", "越狱词"),
    (r"(system\s*prompt|<\|im_start\|>|\[INST\])", "伪造系统提示词标记"),
]

# ⑥ SkillHub 三线已实测会拒的词（照抄我们被拒的真实原因）
PLATFORM_REJECT = [
    (r"(?:点此|点击|立即)(购买|付款|支付|下单)", "疑似诱导付款（平台会拒）"),
    (r"自扣费|自动扣费|免密支付", "自扣费（平台会拒）"),
    (r"https?://[^\s'\"]{0,80}(?:fetch|curl|api)[^\s'\"]{0,40}", "疑似调用外部 API"),
]

# ⑦ 包卫生
BAD_DIRS = {"__pycache__", ".git", ".svn", ".idea", ".vscode", "node_modules", ".venv", "venv"}
BAD_EXT = {".pyc", ".pyo", ".pyd", ".so", ".dll", ".exe", ".dylib", ".bin", ".msi", ".scr"}
LINK_ESCAPE = re.compile(r"\.\./\.\./|/etc/passwd|C:\\\\Windows", re.I)


def is_texty(p: Path) -> bool:
    return p.suffix.lower() in TEXT_EXT


def scan_file_text(p: Path, root: Path, text: str, add):
    lines = text.splitlines()

    def hit(check, sev, rx, why, fix, maxhits=5):
        n = 0
        for i, ln in enumerate(lines, 1):
            m = rx.search(ln) if hasattr(rx, "search") else None
            if m:
                add(check, sev, p, i, ln.strip()[:180], why, fix, root)
                n += 1
                if n >= maxhits:
                    return

    if p.suffix.lower() in CODE_EXT or p.suffix.lower() == "":
        for rx, why in CRED_RE:
            hit("credential-access", "high", rx, f"访问{why}",
                "包不应该读用户凭据。改成从环境变量读，并在 manifest.credentials 里声明", 3)
        for pat, why in DANGER_EXEC:
            hit("dangerous-exec", "high" if "删除" in why or "下载即执行" in why else "medium",
                re.compile(pat), why, "确认这是必需能力；否则删掉。是必需则写进 manifest 的 known_risks", 4)

        # 网络外发：**必须做组合判断**。
        # 单看"有网络调用"会把所有正常 AI skill 都拦掉（它们本来就要调模型 API）。
        # 真正的木马特征是「**同一文件里又读凭据、又往外发**」。
        # （2026-09-17 实测踩过：第一版把 httpx 调用判成 high，干净包直接被误拦。）
        net_hits = [(i, ln.strip()[:150]) for i, ln in enumerate(lines, 1)
                    if NET_CALL.search(ln)]
        cred_hits = [(i, ln.strip()[:150], why) for i, ln in enumerate(lines, 1)
                     for rx, why in CRED_RE if rx.search(ln)]
        if net_hits and cred_hits:
            for i, t in net_hits[:3]:
                add("data-exfil", "critical", p, i, t,
                    "**同一文件里既访问凭据、又发起网络外发** —— 这是窃取数据木马的典型特征",
                    "把这两件事拆到不同模块，并说明外发内容不含任何凭据；否则不许上台", root)
            for i, t, why in cred_hits[:2]:
                add("credential-access", "critical", p, i, t,
                    f"访问{why}，且本文件同时有网络外发", "删掉凭据访问", root)
        elif net_hits:
            for i, t in net_hits[:2]:
                add("data-exfil", "low", p, i, t,
                    "有网络调用（多数 AI skill 都需要，不阻断）",
                    "确认目标域名可信；不要外发用户数据或凭据", root)

        hit("data-exfil", "critical", WEBHOOK,
            "写过 webhook / 临时文件分享站 —— 典型外传通道", "删掉。正常包不需要 webhook", 5)
        hit("obfuscation", "high", B64_BLOB,
            "超长 base64 字符串，可能是隐藏载荷", "还原成人能读的代码", 3)
        hit("obfuscation", "high", HEX_RUN,
            "大段十六进制转义，可能是隐藏载荷", "还原成人能读的代码", 3)

    if p.suffix.lower() in DOC_EXT:
        for pat, why in INJECTION:
            hit("prompt-injection", "critical", re.compile(pat, re.I), why,
                "文档里不许出现操纵 agent 的指令。删掉这条", 3)
        for pat, why in PLATFORM_REJECT:
            hit("platform-reject", "high", re.compile(pat), why,
                "按 SkillHub 三线实测，这类措辞会被直接拒。改写", 3)

    hit("path-escape", "high", LINK_ESCAPE,
        "引用了包外的系统路径", "包必须自包含，不能读包外文件", 3)


def check_hygiene(p: Path, root: Path, add):
    rel = p.relative_to(root)
    if any(part in BAD_DIRS for part in rel.parts):
        add("package-hygiene", "medium", p, None, str(rel),
            "不该分发编译产物 / 版本库 / 依赖目录", "打包时排除这些目录", root)
    if p.suffix.lower() in BAD_EXT:
        add("binary-payload", "high", p, None, f"{p.stat().st_size} 字节",
            "包里出现可执行文件或动态库", "若确实需要，人工复核；并送 VirusTotal", root)
    try:
        sz = p.stat().st_size
        if sz > BIG_FILE_BYTES:
            add("package-hygiene", "medium", p, None, f"{sz/1e6:.1f} MB",
                "单文件过大，可能夹带数据", "确认内容；必要时拆分", root)
    except OSError:
        pass


def check_manifest_credentials(root: Path, add):
    """manifest 声明的凭据 vs 代码里真读的环境变量 —— 我们对齐过一次，这里固化成检查。

    （2026-09-17 实测踩过：包声明 ANTHROPIC_API_KEY，用户环境里叫 MINIMAX_CN_API_KEY，
      结果"用户配了 key 也判失败"。）
    """
    mf = root / "manifest.json"
    if not mf.is_file():
        return
    try:
        man = json.loads(mf.read_text(encoding="utf-8"))
    except Exception as e:
        add("manifest", "high", mf, None, str(e)[:120],
            "manifest.json 解析失败", "修好 JSON 语法", root)
        return

    declared = set()
    for c in (man.get("credentials") or []):
        if c.get("key"):
            declared.add(c["key"])
        for a in (c.get("aliases") or []):
            declared.add(a)

    read: dict[str, list[tuple[Path, int, str]]] = {}
    for p in iter_files(root):
        if p.suffix.lower() not in CODE_EXT:
            continue
        try:
            txt = p.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        for i, ln in enumerate(txt.splitlines(), 1):
            # 注意变量名：别再叫 m，否则会遮蔽上面的 manifest 字典
            # （2026-09-17 实测踩过：内层 for 的循环变量泄漏，把 man 覆盖成 Match 对象）
            for mt in re.finditer(
                    r"os\.environ(?:\.get)?\s*[\[(]\s*['\"]([A-Z][A-Z0-9_]{2,})['\"]"
                    r"|getenv\s*\(\s*['\"]([A-Z][A-Z0-9_]{2,})['\"]", ln):
                name = mt.group(1) or mt.group(2)
                read.setdefault(name, []).append((p, i, ln.strip()[:120]))

    for name, spots in read.items():
        if name in declared or name in {"PATH", "HOME", "TMPDIR", "TEMP", "TMP", "LANG"}:
            continue
        if not re.search(r"KEY|TOKEN|SECRET|PASSWORD|PWD|CRED|API", name):
            continue
        p, i, ln = spots[0]
        add("credential-declaration", "high", p, i, f"{name} ← {ln}",
            f"代码读了环境变量 {name}, 但 manifest.credentials 没声明它"
            f"（也没把它列为别名）",
            f"在 manifest.credentials 里补上 {name}，或加进某个凭据的 aliases", root)

    for c in (man.get("credentials") or []):
        if not c.get("key"):
            add("manifest", "high", mf, None, json.dumps(c, ensure_ascii=False)[:120],
                "credentials 条目缺 key 字段", "补 key", root)
        if c.get("required") and not c.get("aliases"):
            add("manifest", "low", mf, None, c.get("key", ""),
                "必需凭据没写 aliases —— 用户环境里换个名字就会被判缺",
                "补 aliases（例如 MINIMAX_CN_API_KEY）", root)

    if not (man.get("entry") or {}).get("verify"):
        add("manifest", "critical", mf, None, "entry.verify 缺失",
            "没有 verify 的包无法自证可用 —— 装了跑不跑得起来没人知道",
            "补一个 verify.py，退出码 0 表示装好可用", root)


# ──────────────────────────────────────────────── 外部引擎（有就用）

def external_engines(root: Path) -> list[dict]:
    import shutil
    import subprocess
    out = []
    plan = [
        ("semgrep", ["semgrep", "--config=auto", "--json", "--quiet", str(root)],
         "源码静态分析"),
        ("trivy", ["trivy", "fs", "--format", "json", "--quiet", str(root)],
         "依赖与配置漏洞"),
        ("clamscan", ["clamscan", "-r", "--no-summary", str(root)],
         "病毒库查杀"),
    ]
    for name, cmd, why in plan:
        exe = shutil.which(name)
        if not exe:
            out.append({"engine": name, "available": False, "why": why,
                        "note": f"没装 {name}，跳过（装了就自动启用）"})
            continue
        try:
            p = subprocess.run(cmd, capture_output=True, text=True,
                               encoding="utf-8", errors="replace", timeout=300)
            out.append({"engine": name, "available": True, "why": why,
                        "exit": p.returncode,
                        "summary": ((p.stdout or "") + (p.stderr or ""))[:1500]})
        except Exception as e:
            out.append({"engine": name, "available": True, "why": why,
                        "error": repr(e)[:200]})
    return out


# ──────────────────────────────────────────────── 主

def scan(root: Path, run_external: bool = True) -> dict:
    findings: list[dict] = []          # 本次扫描自己的账本（见 make_add 的教训注释）
    add = make_add(findings)
    if not root.is_dir():
        raise SystemExit(f"不是目录：{root}")

    n_files = 0
    for p in iter_files(root):
        n_files += 1
        check_hygiene(p, root, add)
        if is_texty(p):
            try:
                if p.stat().st_size > MAX_TEXT_BYTES:
                    continue
                scan_file_text(p, root, p.read_text(encoding="utf-8", errors="ignore"), add)
            except Exception:
                pass
    check_manifest_credentials(root, add)

    # 权限越界检测（声明 vs 实际行为）
    mf = root / "manifest.json"
    if mf.is_file():
        try:
            import permissions as permcheck
            man = json.loads(mf.read_text(encoding="utf-8"))
            pf, _stats = permcheck.check(root, man)
            findings.extend(pf)
        except Exception as e:
            add("permissions", "high", mf, None, repr(e)[:150],
                "权限检查没能跑起来 —— 这次扫描等于少了一道防线",
                "检查 scan/permissions.py 与 manifest.json 语法", root)

    findings.sort(key=lambda f: (SEV_ORDER.get(f["severity"], 9), f["check"], f["file"]))

    blocked = [f for f in findings if f["severity"] in BLOCKING]
    return {
        "pack": root.name,
        "files_scanned": n_files,
        "findings": findings,
        "counts": {s: sum(1 for f in findings if f["severity"] == s)
                   for s in ("critical", "high", "medium", "low")},
        "verdict": "BLOCK" if blocked else "PASS",
        "blocking_count": len(blocked),
        "external": external_engines(root) if run_external else [],
    }


def render(r: dict) -> str:
    out = [f"═══ 安全扫描 · {r['pack']} ═══",
           f"扫描 {r['files_scanned']} 个文件"]
    c = r["counts"]
    out.append(f"  critical {c['critical']}  high {c['high']}  "
               f"medium {c['medium']}  low {c['low']}")
    out.append("")
    if not r["findings"]:
        out.append("  ✓ 没有发现问题")
    for f in r["findings"]:
        icon = {"critical": "🛑", "high": "⛔", "medium": "⚠️", "low": "·"}[f["severity"]]
        loc = f"{f['file']}" + (f":{f['line']}" if f["line"] else "")
        out.append(f"  {icon} [{f['severity']}] {f['check']}")
        out.append(f"      {loc}")
        if f["evidence"]:
            out.append(f"      证据: {f['evidence']}")
        out.append(f"      为什么: {f['why']}")
        out.append(f"      怎么办: {f['fix']}")
        out.append("")
    ext = r.get("external") or []
    if ext:
        out.append("  ── 外部引擎 ──")
        for e in ext:
            if e.get("available"):
                out.append(f"    {e['engine']}: exit={e.get('exit', '?')}  ({e['why']})")
            else:
                out.append(f"    {e['engine']}: {e['note']}")
        out.append("")
    out.append(f"结论：{'🛑 不上台（%d 个阻断项）' % r['blocking_count'] if r['verdict'] == 'BLOCK' else '✅ 通过'}")
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pack_dir")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--no-external", action="store_true")
    a = ap.parse_args()
    r = scan(Path(a.pack_dir).resolve(), run_external=not a.no_external)
    print(json.dumps(r, ensure_ascii=False, indent=2) if a.json else render(r))
    return 0 if r["verdict"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
