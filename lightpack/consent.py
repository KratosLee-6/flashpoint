#!/usr/bin/env python3
"""安装确认 —— 把权限清单翻译成人话，让用户点同意。

这是防线里最后一块能自己做完的拼图：
    ① 声明 → ② 静态检测 → **③ 安装确认** → ④ 运行时沙箱（未做）

为什么必须有这一层
    前两层都是"机器对不对"，只有这一层回答"**人知不知道**"。
    用户看不懂 `"fs:read": ["~/Pictures/**"]`，但他看得懂
    「读取你的图片文件夹」。**不知情的同意不是同意。**

两条硬设计（都不是我拍的，是安全上必须的）

  ① **同意绑定内容哈希**，不是绑定包名
     包 id 一样但内容变了 → 之前的同意**不成立**，必须重新问。
     否则作者发一版人畜无害的，你点了同意，他再推一版带后门的
     —— 你的同意会被"继承"过去。这是最容易漏的一个洞。

  ② **无交互时默认拒绝**，不是默认同意
     静默安装别人的代码是最糟的默认值。宁可任务失败并说清原因，
     也不要"没人应答所以照装"。

文案要求见 `05_建设规划/21-产品方案总纲-v1.md` §5.3。
"""
from __future__ import annotations

import hashlib
import json
import sys
import time
from pathlib import Path

# ── 风险分级：哪些声明需要用户多看一眼 ──────────────────────────────────
# `$INSTALL_DIR/**` 是这个包自己的目录 → 默认低风险，不用单独吓用户。
PACK_DIR = "$INSTALL_DIR"
BENIGN_HOSTS = {
    "api.minimaxi.com", "api.anthropic.com", "api.openai.com",
    "api.deepseek.com", "open.bigmodel.cn", "dashscope.aliyuncs.com",
    "api.moonshot.cn", "ark.cn-beijing.volces.com",
}
# 这些目录名一出现就该警报 —— 拿到它们等于拿到这个人的其他账号
DANGER_HINTS = {
    ".ssh": "SSH 密钥", ".aws": "云平台凭据", ".gnupg": "GPG 私钥",
    ".netrc": "账号密码文件", ".git-credentials": "Git 凭据",
    ".kube": "Kubernetes 凭据", ".docker": "Docker 凭据",
    "login data": "浏览器保存的密码", "cookies": "浏览器 cookie",
}
HOME_FRIENDLY = {
    "Pictures": "图片", "Documents": "文档", "Desktop": "桌面",
    "Downloads": "下载", "Videos": "视频", "Music": "音乐",
}


def content_digest(hashes: dict) -> str:
    """包内容的身份指纹。**同意要绑这个，不是绑包名。**

    只取 (相对路径, sha256) 排序后整体哈希 —— 与传输顺序、时间戳无关，
    内容一样就一样，内容一变就变。
    """
    blob = json.dumps(sorted((hashes or {}).items()),
                      ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


# ─────────────────────────────────────── 人话翻译

def _friendly_path(p: str) -> tuple[str, str | None]:
    """把路径翻译成人话。返回 (人话描述, 危险提示 or None)。"""
    low = p.lower().replace("\\", "/")
    for hint, label in DANGER_HINTS.items():
        if hint in low:
            return f"读取「{p}」", f"**这是{label}** —— 别的程序拿不到，它却能拿"
    if p.startswith("$INSTALL_DIR"):
        return "自己的安装目录", None
    if p.startswith("~/"):
        first = p[2:].split("/")[0]
        nice = HOME_FRIENDLY.get(first)
        if nice:
            return f"你的「{nice}」文件夹", None
        if first.startswith("."):
            return f"你的「{first}」目录（隐藏目录）", None
        return f"你的「{first}」文件夹", None
    return f"「{p}」", None


def describe(man: dict, *, scan: dict | None = None,
             author: str | None = None,
             violations: list[dict] | None = None,
             unresolved: list[dict] | None = None,
             checked: bool | None = None) -> str:
    """把 manifest 翻成给用户看的一屏。**这是用户唯一会读的东西，别塞术语。**

    四个关键参数：
      `violations` —— 静态检测抓到的越界。**必须传进来**，因为
                      "它声明什么"和"它实际做什么"是两件事，而用户需要知道的是后者。
      `unresolved` —— 静态**解析不出**的读取（路径来自参数/变量）。
                      权限规范明说这类"看不出来"——所以它们存在时，
                      文件读取相关的否定断言必须降级，不能照给全量保证
                      （2026-09-24 审查：这正是坑 9 换了个入口的假安心）。
      `checked`    —— 到底有没有做静态检测。没做就**不许**给负面板（说"不会读密钥"）。

    ⚠️ 这一屏最危险的地方是**负面板**（"它不会做的事"）。
       用户判断不了"读图片文件夹"危不危险，但"不会读你的 SSH 密钥"是能判断的
       —— 所以他会信这一栏。**一旦它说了谎，比不写更糟。**
       （2026-09-17 实测踩到：越界包的代码正在读 ~/.ssh/id_rsa，
         而负面板照样写着"不会读 SSH 密钥"。）
       所以现在：**每一条否定断言都必须由静态检测背书**，没查就一个字都不说。
    """
    perms = man.get("permissions") or {}
    violations = violations or []
    v_by_cap: dict[str, list[dict]] = {}
    for v in violations:
        v_by_cap.setdefault(v.get("cap", "?"), []).append(v)

    name = man.get("name") or man.get("pack_id") or "(没有名字)"
    ver = man.get("version") or "?"
    who = author or man.get("author") or "(未署名)"

    L: list[str] = []
    L.append("┌" + "─" * 66)
    L.append(f"│  「{name}」想装到你的电脑上")
    L.append(f"│   作者：{who}   版本：{ver}")
    if scan is not None:
        v = scan.get("verdict")
        blk = scan.get("blocking_count", 0)
        if v == "PASS":
            L.append("│   ✅ 已过安全扫描（0 个阻断项）")
        elif v:
            L.append(f"│   ⚠️  扫描结论：{v}（{blk} 个阻断项）—— 建议不要装")
        else:
            L.append("│   ❓ 这个包没有扫描记录 —— 不知情时别装")

    # ── 🛑 最要紧的一栏：说的和做的不一致 ─────────────────────────
    if violations:
        L.append("├" + "─" * 66)
        L.append("│  🛑 **代码实际做的事，超出了它自己的声明**：")
        for cap, vs in v_by_cap.items():
            for x in vs[:3]:
                L.append(f"│    · 声明里没写 {cap}，代码里却用了 "
                         f"「{x.get('value')}」  （{x.get('file')}:{x.get('line')}）")
        if len(violations) > 6:
            L.append(f"│    · …还有 {len(violations) - 6} 处")
        L.append("│")
        L.append("│  **它说的和它做的不一致 —— 强烈建议不要装。**")

    L.append("├" + "─" * 66)
    L.append("│  它声明要做的事：")

    body: list[str] = []
    warns: list[str] = []

    for p in perms.get("fs:read") or []:
        if p.startswith("$INSTALL_DIR"):
            continue
        d, w = _friendly_path(p)
        body.append(f"  📖 {d}                    读文件用")
        if w:
            warns.append(w)

    for p in perms.get("fs:write") or []:
        d, w = _friendly_path(p)
        if p.startswith("$INSTALL_DIR"):
            body.append("  💾 在自己的安装目录里写文件      不碰别的地方")
            continue
        body.append(f"  ✏️  {d}                    写文件用")
        if w:
            warns.append(w)

    for h in perms.get("net:out") or []:
        why = "调 AI 模型" if h in BENIGN_HOSTS else "联网（**这家域名我们不认识**）"
        body.append(f"  🌐 连接 {h:<28s} {why}")
        if h not in BENIGN_HOSTS:
            warns.append(f"会连接我们不认识的域名「{h}」")

    # 凭据：优先用 credentials（语义声明），它能把别名收成一句话。
    # ⚠️ 直接列 permissions.env 会糊出一墙字（画语评测就是 10 行，9 个是别名），
    #    **用户看到一墙字就不读了** —— 那这一屏就白做了。
    creds = man.get("credentials") or []
    if creds:
        for c in creds:
            k = c.get("key") or "?"
            alts = [a for a in (c.get("aliases") or []) if a != k]
            tail = f"（也可用 {'、'.join(alts[:3])}）" if alts else ""
            body.append(f"  🔑 用你自己配的 {k}{tail}")
            body.append("     只在本机用，不会上传")
    else:
        envs = perms.get("env") or []
        if len(envs) <= 3:
            for k in envs:
                body.append(f"  🔑 用你的环境变量 {k}")
        else:
            body.append(f"  🔑 用你的环境变量（{len(envs)} 个名字，都是 API key 之类）")
            body.append(f"     {'、'.join(envs[:4])} …")

    for c in perms.get("exec") or []:
        body.append(f"  ⚙️  执行外部命令 {c}")
        body.append("     **它能在你机器上跑别的程序**")
        warns.append(f"会执行外部命令「{c}」")

    for hp in perms.get("listen") or []:
        body.append(f"  📡 在本机监听 {hp}")
        body.append("     **外部可以连进来**")
        warns.append(f"会在 {hp} 上监听端口（外部可连入）")

    L.extend("│  " + b for b in (body or ["  （什么都不需要 —— 这类包很少见）"]))

    # ── 负面板：**每条断言都要有静态检测背书** ─────────────────────
    L.append("├" + "─" * 66)
    if checked is None:
        L.append("│  它不会做的事：（**没做静态检测，所以这里一个字都不敢说**）")
        L.append("│    ❓ 不知道 —— 不知情时别装")
    else:
        L.append("│  它不会做的事（逐条经过静态检测核对）：")
        neg = []
        # 文件读写类的「解析不出」（非 soft —— soft 是正常函数参数，会淹没报告）：
        # 它们存在时，文件读取相关的否定断言从「不会」降级为「无法排除」
        # （权限规范明说路径当参数传时静态分析看不出来 —— 不能装作查过了）。
        fs_unresolved = [u for u in (unresolved or [])
                         if u.get("cap") in ("fs:read", "fs:write")
                         and not u.get("soft")]
        if fs_unresolved:
            spots = "、".join(f"{u.get('file')}:{u.get('line')}"
                              for u in fs_unresolved[:3])
            neg.append(f"⚠️ 有 {len(fs_unresolved)} 处文件读写的路径静态解析不出"
                       f"（{spots}）—— **无法排除它读声明范围外的文件**")
        else:
            # ① 有没有越界读家目录
            home_read = [v for v in v_by_cap.get("fs:read", [])
                         if not str(v.get("value", "")).startswith(PACK_DIR)]
            if not home_read:
                neg.append("✗ 不会读你声明范围之外的任何文件")
        # ② 有没有碰凭据目录（**这条必须真的查过，否则就是假安心**；
        #    解析不出的读取同样可能指向凭据 —— 有 fs_unresolved 时一并不给）
        cred_hit = [v for v in violations
                    if any(h in str(v.get("value", "")).lower() for h in DANGER_HINTS)]
        if not cred_hit and not fs_unresolved:
            neg.append("✗ 不会读 SSH 密钥、云平台凭据、浏览器数据")
        # ③ 命令 / 端口
        if not v_by_cap.get("exec"):
            neg.append("✗ 不会执行你声明之外的系统命令")
        if not v_by_cap.get("listen"):
            neg.append("✗ 不会监听端口 / 接受外部连接")
        if not v_by_cap.get("net:out"):
            neg.append("✗ 不会连接你声明之外的域名")
        L.extend("│    " + n for n in (neg or ["（有越界项，所以这里没有任何保证）"]))
    L.append("├" + "─" * 66)

    if warns and not violations:
        L.append("│  ⚠️  需要你特别注意：")
        L.extend(f"│    · {w}" for w in warns)
        L.append("├" + "─" * 66)

    L.append("│  装完之后它会自己跑一次自检，把结果报回来。")
    L.append("│  **同意只对「当前这一版内容」有效** —— 内容一变会重新问你。")
    L.append("└" + "─" * 66)
    return "\n".join(L)


def risk_count(man: dict) -> int:
    """粗略数一下有几处"需要多看一眼"的声明（给汇总/排序用）。"""
    perms = man.get("permissions") or {}
    n = 0
    n += len([h for h in (perms.get("net:out") or []) if h not in BENIGN_HOSTS])
    n += len(perms.get("exec") or [])
    n += len(perms.get("listen") or [])
    for p in (perms.get("fs:read") or []) + (perms.get("fs:write") or []):
        if p.startswith("$INSTALL_DIR"):
            continue
        if not p.startswith("~/"):
            n += 1
            continue
        first = p[2:].split("/")[0]
        if first.startswith(".") or first not in HOME_FRIENDLY:
            n += 1
    return n


# ─────────────────────────────────────── 同意记录

class Consents:
    """记「同意过哪些内容」。**键是内容哈希，不是包名** —— 见模块开头。"""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.data: dict = {"granted": {}}
        if self.path.is_file():
            try:
                self.data = json.loads(self.path.read_text(encoding="utf-8"))
            except Exception:
                pass
        self.data.setdefault("granted", {})

    def needs(self, pack_id: str, digest: str) -> bool:
        rec = self.data["granted"].get(pack_id) or {}
        return rec.get("digest") != digest

    def why_reask(self, pack_id: str) -> str:
        rec = self.data["granted"].get(pack_id)
        if not rec:
            return "这个包你还没同意过"
        return (f"你之前同意过，但**内容变了**（上次 {rec.get('digest','')[:12]}… "
                f"这次不一样）—— 内容一变，之前的同意就不算数")

    def grant(self, pack_id: str, digest: str) -> None:
        self.data["granted"][pack_id] = {
            "digest": digest, "at": time.time(),
            "at_h": time.strftime("%Y-%m-%d %H:%M:%S")}
        self.save()

    def revoke(self, pack_id: str) -> None:
        self.data["granted"].pop(pack_id, None)
        self.save()

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.data, ensure_ascii=False, indent=2),
                             encoding="utf-8")


# ─────────────────────────────────────── 询问

def is_interactive() -> bool:
    try:
        return sys.stdin is not None and sys.stdin.isatty()
    except Exception:
        return False


def ask(prompt: str = "同意装吗？[y/N] ") -> bool:
    """交互式询问。读到 EOF/异常一律当**不同意**。"""
    try:
        ans = input(prompt).strip().lower()
    except (EOFError, KeyboardInterrupt):
        print()
        return False
    return ans in ("y", "yes", "是", "同意")
