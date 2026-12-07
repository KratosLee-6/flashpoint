#!/usr/bin/env python3
"""闪光站 —— 终端侧：注册 + 取任务 + 下载 + 安装 + 自检 + 上报。

跑在**你自己的机器**上。启动后它会：
  1. 向平台注册这台机器（拿到 terminal_id，落盘复用）
  2. 长轮询等任务
  3. 收到任务 → 下载整个包装到本地目录 → 跑 install → 跑 verify
  4. 把 verify 的真实输出原样上报

铁律：**只有 verify 退出码为 0，才上报成功。**「下完了」不算。

    python agent.py --server http://127.0.0.1:8321
    python agent.py --server http://127.0.0.1:8321 --name "我的台式机"
    python agent.py --once        # 只跑一轮，做冒烟测试用
"""
from __future__ import annotations

import argparse
import getpass
import hashlib
import json
import os
import platform
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

# 设备密钥（DPoP 风格）。**导入本身不会失败** —— 缺 cryptography 时
# devicekey.HAVE_CRYPTO=False，agent 退化成只带 token 并如实告知用户。
import devicekey                                        # noqa: E402
# 安装确认：把权限清单翻成人话，让用户点同意（防线第③道）
import consent                                          # noqa: E402
# 沙箱：第④道防线。**等级是量出来的，不是声称的**（见 sandbox.py 顶部纪律）
import sandbox                                          # noqa: E402
# 环境指纹：自我进化的地基 —— 让平台知道"这台机器的模型换了"
import env_probe                                        # noqa: E402

# 启动时采一次，随注册和每次上报一起送出去。
# 用户改了 .env 里的模型 → 重启 agent → 指纹变 → 平台安排重测（见 retest.py）。
# **只看模型名，绝不看任何值**（env_probe 里有三重保证）。
ENV_FP: dict = {}

DEFAULT_ROOT = Path.home() / ".shinehub"
STATE_FILE = "terminal.json"


# ---------------------------------------------------------------- HTTP 小工具

def _req(method: str, url: str, payload: dict | None = None, timeout: float = 40,
         token: str | None = None, key_pem: str | None = None):
    data = None
    headers = {"Accept": "application/json"}
    if token:
        # 第一道锁：终端 token
        headers["Authorization"] = f"Bearer {token}"
    if key_pem:
        # 第二道锁：用本机私钥签名（绑定 方法+路径+时间+一次性随机数）。
        # 光有 token 不够 —— token 复制走就能用；私钥出不了这台机器。
        try:
            headers["DPoP"] = devicekey.make_proof(key_pem, method, url)
        except Exception as e:
            print(f"[!] 签名失败（{e}）—— 这台终端会退化成只带 token")
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read()
    try:
        return json.loads(raw.decode("utf-8"))
    except Exception:
        return {"_raw": raw}


def _download(url: str, dest: Path, timeout: float = 60) -> int:
    dest.parent.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(url, timeout=timeout) as r:
        blob = r.read()
    dest.write_bytes(blob)
    return len(blob)


# ---------------------------------------------------------------- 终端身份

def load_state(root: Path) -> dict:
    f = root / STATE_FILE
    if f.is_file():
        try:
            return json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def save_state(root: Path, st: dict) -> None:
    root.mkdir(parents=True, exist_ok=True)
    (root / STATE_FILE).write_text(
        json.dumps(st, ensure_ascii=False, indent=2), encoding="utf-8")


def default_name() -> str:
    node = platform.node() or "unknown"
    return f"{node} ({platform.system()})"


# ---------------------------------------------------------------- 装 + 验

def allowed_env_of(man: dict) -> list[str]:
    """这个包**被允许看到哪些环境变量**。

    只放行它声明过的 —— 不然它能看到 agent 进程里全部变量（实测 202 个，
    其中 12 个是 API key / 飞书 / 微信凭据）。**这是 Windows 上最实在的一道隔离。**
    """
    perms = man.get("permissions") or {}
    names = set(perms.get("env") or [])
    for c in (man.get("credentials") or []):
        if c.get("key"):
            names.add(c["key"])
        for a in (c.get("aliases") or []):
            names.add(a)
    return sorted(names)


def run_step(cmd: list[str], cwd: Path, timeout: int = 300,
             allowed_env: list[str] | None = None) -> dict:
    """在**能拿到的最强隔离**下跑一步（见 sandbox.py）。

    返回里带 `sandbox_level` —— **要如实上报到平台**。
    降级了却不说，等于骗用户说"有沙箱保护"（KX 定的口径）。
    """
    r = sandbox.run(cmd, cwd, allowed_env or [], timeout=timeout)
    if r["sandbox_level"] in ("NONE", "ENV_ONLY"):
        print(f"    [!] 隔离等级 {r['sandbox_level']} —— {r['sandbox_desc']}")
    return {
        "cmd": " ".join(cmd), "exit": r["exit"],
        "out": (r["out"] or "")[-4000:], "err": (r["err"] or "")[-2000:],
        "seconds": r["seconds"],
        "sandbox_level": r["sandbox_level"],
        "sandbox_desc": r["sandbox_desc"],
        "primitives": r.get("primitives") or {},
    }


def local_check(dest: Path, man: dict) -> tuple[list[dict], list[dict], bool]:
    """在**终端本地**跑一遍越界检测，返回 (越界项, 解析不出的读取, 是否真的跑成了)。

    为什么要在本地再跑一遍：用户不该只凭平台一句话就相信"这个包安全"。
    检测器是**纯标准库**的，跟着 agent 一起分发，跑一次很便宜。
    跑不成就如实返回 False，**让文案闭嘴**（负面板一个字都不敢说）——
    比"猜它没问题"安全得多。

    2026-09-24：把 `permissions-unresolved`（静态解析不出的读取）也带回去 ——
    权限规范明说这类「看不出来」，负面板拿到它们才能把「不会读……」降级成
    「无法排除」，否则又是给用户假的安心（坑 9 的另一个入口）。
    """
    try:
        here = Path(__file__).resolve().parent
        if str(here / "scan") not in sys.path:
            sys.path.insert(0, str(here / "scan"))
        import permissions as perm                      # noqa: PLC0415
        findings, _stats = perm.check(dest, man)
        return ([f for f in findings if f["check"] == "permission-violation"],
                [f for f in findings if f["check"] == "permissions-unresolved"],
                True)
    except Exception as e:
        print(f"    [!] 本地越界检测没跑成（{type(e).__name__}）—— 文案会如实说不知道")
        return [], [], False


def install_job(server: str, base: Path, job: dict, man: dict,
                *, auto_yes: bool = False,
                consents: "consent.Consents") -> dict:
    """consents 是必填的（2026-09-24 审查改）：没有同意账本就没有防线③。

    之前的默认值 `consents=None` 会整段跳过安装确认直接 install ——
    「无交互时默认拒绝」的默认值绝不能是「跳过这道防线」。
    """
    if consents is None:            # 有人显式传 None 也按「未取得同意」处理
        return {"status": "FAILED", "verify_ok": False, "steps": [],
                "log": "没有同意账本（consents=None）—— 按「无交互默认拒绝」处理，未执行 install。",
                "verify_output": "", "install_dir": str(base / "packs" / (job.get("pack_id") or "?")),
                "refused": "no-consent"}
    pack_id = job["pack_id"]
    dest = base / "packs" / pack_id
    steps: list[dict] = []
    log: list[str] = []
    # 这个包被允许看到哪些环境变量（它没声明的，一律不给 —— 见 sandbox.build_env）
    allowed_env = allowed_env_of(man)

    # ── 证据包（防刷）──────────────────────────────────────────────
    # 设计见 05_建设规划/22-信号环防刷设计.md §5.1。
    # **诚实标注**：这里证明不了"模型真的被调用过"——纯本地架构下做不到。
    # 能证明的只有：① 确实下载了正确的包 ② 确实装了它 ③ 耗时不像空手填表。
    timeline: list[dict] = []
    proof: dict = {"pack_hashes": {}, "downloaded_hashes": {},
                   "timeline": timeline, "nonce": job.get("nonce", "")}

    # ---- 1. 下载
    t0 = time.time()
    files = man.get("_payload_files") or []
    log.append(f"准备下载 {len(files)} 个文件 → {dest}")
    got = 0
    for rel in files:
        url = f"{server}/packs/{pack_id}/{rel}"
        try:
            n = _download(url, dest / rel)
            got += 1
            steps.append({"cmd": f"download {rel}", "exit": 0,
                          "out": f"{n} bytes", "err": "", "seconds": 0})
        except Exception as e:
            steps.append({"cmd": f"download {rel}", "exit": 1,
                          "out": "", "err": repr(e), "seconds": 0})
    timeline.append({"step": "download", "ms": int((time.time() - t0) * 1000)})
    # 下载完立刻算哈希 —— 与"安装后"的哈希对比，能抓到"下载后篡改"
    proof["downloaded_hashes"] = _hash_tree(dest, files)
    log.append(f"下载完成 {got}/{len(files)}")
    # ⚠️ 部分失败也必须停（2026-09-24 审查修：之前只在 got==0 时停，
    #    缺 1 个文件照样跑 install/verify —— 与「install 是前置条件」同一个原则：
    #    前置条件不满足就不该继续，更不能报成功）。
    if got < len(files):
        missing = [rel for rel in files if rel not in proof["downloaded_hashes"]]
        return {"status": "FAILED", "verify_ok": False, "steps": steps,
                "log": "\n".join(log + [f"下载不完整（{got}/{len(files)}），"
                                        f"缺：{missing[:5]} —— 不执行 install/verify"]),
                "verify_output": "", "install_dir": str(dest)}

    # ---- 1.5 安装确认（**必须在 install 之前**）────────────────────
    # 顺序是有意的：先下载（只是把文件写下来，**不执行任何东西**），
    # 拿到**真实内容哈希**，用它问用户同意，最后才 install。
    #
    # ⚠️ 同意绑**内容哈希**、不绑包名 —— 否则作者发一版人畜无害的拿到同意，
    #    再推一版带后门的，就能"继承"那次同意。这是最容易漏的洞。
    digest = consent.content_digest(proof["downloaded_hashes"])
    if consents.needs(pack_id, digest):
        why = consents.why_reask(pack_id)
        viol, unresolved, checked = local_check(dest, man)
        print()
        print(consent.describe(man, scan=man.get("_scan"), violations=viol,
                               unresolved=unresolved,
                               checked=(True if checked else None)))
        print(f"\n  （为什么要问你：{why}）")

        if viol:
            # **抓到越界就自动拒绝，不提供绕过参数。**
            # 理由：它说的和它做的不一致 —— 这已经不是"要不要信任"的问题，
            # 是"它在骗你"。给一个 --force 参数只会让这个洞变成一个开关。
            print(f"\n  🛑 拒绝安装：代码的行为超出了它自己的声明（{len(viol)} 处）。")
            print("     这不是「要不要冒险」的问题 —— 是它在骗你。请让作者修。")
            return {"status": "FAILED", "verify_ok": False, "steps": steps,
                    "log": "\n".join(log + [f"安装被拒：静态检测抓到 {len(viol)} 处越界"]
                                    + [f"  {v['cap']} = {v['value']}" for v in viol[:8]]),
                    "verify_output": "", "install_dir": str(dest),
                    "refused": "permission-violation"}

        if auto_yes:
            approved = True
            log.append("--yes：跳过询问（用户已预先同意）")
        elif consent.is_interactive():
            approved = consent.ask("\n  同意装吗？[y/N] ")
        else:
            approved = False
            log.append("没有可交互的终端，按**默认拒绝**处理。"
                       "（静默安装别人的代码是最糟的默认值）"
                       "要装请在前台跑 agent，或者显式加 --yes。")

        if not approved:
            print("\n  已取消。这个包没有装到你机器上。")
            return {"status": "FAILED", "verify_ok": False, "steps": steps,
                    "log": "\n".join(log + ["用户没有同意安装 → 未执行 install"]),
                    "verify_output": "", "install_dir": str(dest),
                    "refused": "no-consent"}

        consents.grant(pack_id, digest)
        print("  ✓ 已同意（只对当前这一版内容有效）\n")
        log.append(f"用户已同意（内容指纹 {digest[:12]}…）")

    # ---- 2. install（前置条件：它失败就不该继续，更不能报成功）
    t0 = time.time()
    entry = man.get("entry") or {}
    if entry.get("install"):
        r = run_step([sys.executable, entry["install"]], dest,
                     allowed_env=allowed_env)
        steps.append(r)
        log.append(f"install.py exit={r['exit']}")
        if r["exit"] != 0:
            timeline.append({"step": "install", "ms": int((time.time() - t0) * 1000)})
            log.append("install 失败 → 直接判失败，不再跑 verify。"
                       "（2026-09-17 修：之前 install 退了 1 仍被报成 VERIFIED，"
                       "等于闸门形同虚设）")
            return {
                "status": "FAILED", "verify_ok": False, "steps": steps,
                "log": "\n".join(log),
                "verify_output": (r["out"] or "") + (("\n[stderr]\n" + r["err"]) if r["err"] else ""),
                "install_dir": str(dest),
            }
    timeline.append({"step": "install", "ms": int((time.time() - t0) * 1000)})

    # ---- 3. verify（唯一能决定成败的一步）
    t0 = time.time()
    verify_out = ""
    verify_ok = False
    verify_exit = None
    if entry.get("verify"):
        r = run_step([sys.executable, entry["verify"]], dest,
                     allowed_env=allowed_env)
        steps.append(r)
        verify_out = (r["out"] or "") + (("\n[stderr]\n" + r["err"]) if r["err"] else "")
        verify_ok = (r["exit"] == 0)
        verify_exit = r["exit"]
        log.append(f"verify.py exit={r['exit']} → {'通过' if verify_ok else '未通过'}")
    else:
        # 没有 verify 的包一律判失败 —— 没有自检能力就不配被分发
        log.append("这个包没有提供 verify —— 按规范直接判失败")
    timeline.append({"step": "verify", "ms": int((time.time() - t0) * 1000)})

    # 安装后的哈希（install.py 可能写了新文件，比下载后的哈希更准）
    proof["pack_hashes"] = _hash_tree(dest, files)
    proof["verify_exit"] = verify_exit
    proof["verify_stdout"] = verify_out[-4000:]

    # 隔离等级取各步里**最弱的**那个 —— 整体强度由最弱的一环决定，
    # 拿最强的那个上报等于虚报。
    order = ["NONE", "ENV_ONLY", "PROCESS_JAIL", "PARTIAL_OS", "FULL_OS"]
    lv = [s.get("sandbox_level") for s in steps if s.get("sandbox_level")]
    sandbox_level = min(lv, key=lambda x: order.index(x)) if lv else "NONE"
    sandbox_desc = next((s.get("sandbox_desc", "") for s in steps
                         if s.get("sandbox_level") == sandbox_level), "")
    log.append(f"隔离等级：{sandbox_level}")

    return {
        "status": "VERIFIED" if verify_ok else "FAILED",
        "verify_ok": verify_ok,
        "steps": steps,
        "log": "\n".join(log),
        "verify_output": verify_out,
        "install_dir": str(dest),
        "proof": proof,
        # 隔离等级**如实上报**（量出来的，不是声称的）。见 sandbox.py。
        "sandbox_level": sandbox_level,
        "sandbox_desc": sandbox_desc,
        # 环境指纹：平台拿它判断"是不是换了模型" → 决定要不要安排重测
        "env_fp": ENV_FP,
    }


def _sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for blk in iter(lambda: f.read(1 << 16), b""):
            h.update(blk)
    return "sha256:" + h.hexdigest()


def _hash_tree(root: Path, rels: list[str]) -> dict:
    out = {}
    for r in rels:
        p = root / r
        if p.is_file():
            out[r] = _sha256_file(p)
    return out


# ---------------------------------------------------------------- 主循环

def load_env_file(path: str | None, quiet: bool = False) -> list[str]:
    """从 KEY=VALUE 文件载入环境变量（不覆盖已存在的）。

    为什么 agent 需要这个：install / verify / run 都是**子进程**，
    它们看到的环境变量就是 agent 进程的环境。
    用户把 key 放在 .env 里，agent 就得能把它带下去 —— 否则"用户配了 key 也判失败"。

    （2026-09-17 实测踩过：hermes/.env 里叫 MINIMAX_CN_API_KEY，
      包里引擎读 ANTHROPIC_API_KEY，不带下去 verify 就报缺凭据。）
    """
    if not path:
        return []
    p = Path(path).expanduser()
    if not p.is_file():
        print(f"[!] --env-file 找不到：{p}")
        return []
    loaded = []
    for line in p.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k, v = k.strip(), v.strip().strip('"').strip("'")
        if not k or k in os.environ:
            continue          # 已存在的环境变量优先，不覆盖
        os.environ[k] = v
        loaded.append(k)
    if loaded and not quiet:
        print(f"[✓] 从 {p.name} 载入 {len(loaded)} 个环境变量："
              f"{', '.join(loaded[:6])}{' …' if len(loaded) > 6 else ''}（值不打印）")
    return loaded


def retire_terminal(server: str, st: dict, key_pem: str) -> None:
    """把这台终端从平台退役 —— 释放机主的活跃终端名额。

    **为什么不直接删记录**：退役保留了它的信号历史（那些"安装并跑通"是真实发生过的，
    删掉会让历史账目对不上）。退役只做一件事：不再算进"活跃终端"。
    """
    tid = st.get("terminal_id")
    if not tid:
        print("[x] 本地没有 terminal_id —— 这台机器还没注册过")
        return
    try:
        r = _req("POST", f"{server}/api/terminals/{tid}/retire", {},
                 token=st.get("token"), key_pem=key_pem or None)
    except Exception as e:
        print(f"[x] 退役失败：{e}")
        return
    if r.get("error"):
        print(f"[x] 退役失败：{r['error']}")
        return
    print(f"[✓] 已退役：{tid}")
    print(f"    机主「{r.get('owner') or '(未填)'}」的活跃终端名额已释放。")
    print(f"    这台机器想再启用，删掉 {r.get('install_root', '本地根目录')}/terminal.json "
          f"重新注册即可（会是一台新终端）。")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--server", default="http://127.0.0.1:8321")
    ap.add_argument("--name", default=None)
    ap.add_argument("--root", default=None, help="本地安装根目录（默认 ~/.shinehub）")
    ap.add_argument("--env-file", default=None,
                    help="跑 install/verify 前从这里载入 KEY=VALUE（例如你的 .env）")
    ap.add_argument("--owner", default=None,
                    help="机主身份（防刷用）。**同一个人的多台机器请填同一个值**，"
                         "否则会被当成多个独立用户算分；作者自己的机器请填 manifest 里的 author 值")
    ap.add_argument("--no-device-key", action="store_true",
                    help="不使用设备密钥签名（只带 token）。不推荐 —— 等于放弃"
                         "「偷到 token 也不能冒充这台机器」这层保护")
    ap.add_argument("--retire", action="store_true",
                    help="把这台终端从平台退役（释放机主的活跃终端名额）后退出")
    ap.add_argument("--yes", action="store_true",
                    help="预先同意安装（跳过权限清单询问）。适合你自己信得过的包 / 无人值守。"
                         "注意：**越界检测抓到问题时不适用** —— 那种情况一律拒绝，没有绕过参数")
    ap.add_argument("--once", action="store_true", help="只跑一轮，用于冒烟测试")
    ap.add_argument("--poll-wait", type=int, default=25, help="长轮询秒数")
    a = ap.parse_args()

    load_env_file(a.env_file)

    # 环境指纹 —— 采一次，之后随注册/上报送出去
    try:
        ENV_FP.update(env_probe.probe(env_file=a.env_file))
        found = ENV_FP.get("models") or {}
        if found:
            print(f"[✓] 环境指纹（只报模型名，不报任何值）："
                  + "、".join(f"{k}={v}" for k, v in found.items()))
        else:
            print("[i] 环境指纹：没发现模型配置"
                  "（.env 里没有 *MODEL* 变量？指纹为空也能正常工作）")
    except Exception as e:
        # **采不到就如实说采不到**，不让它把整个 agent 带崩
        print(f"[!] 环境指纹采集失败（{e}）—— 这台机器不会参与换代重测")
        ENV_FP.clear()

    server = a.server.rstrip("/")
    base = Path(a.root).expanduser().resolve() if a.root else DEFAULT_ROOT
    base.mkdir(parents=True, exist_ok=True)

    st = load_state(base)
    # 同意记录（防线第③道）。存在本地，**认内容哈希**，不认包名。
    consents = consent.Consents(base / "consents.json")

    # ── 设备密钥：本机生成，私钥不出机器 ────────────────────────────
    # 这是"偷到 token 也不能冒充这台终端"的那一层。
    # 缺 cryptography 时降级（只带 token），**但要如实告诉用户**，不假装有保护。
    key_pem = ""
    pub = ""
    if a.no_device_key:
        print("[!] --no-device-key：这台终端只带 token，不受设备签名保护")
    elif not devicekey.HAVE_CRYPTO:
        print("[!] 没装 cryptography，这台终端**没有设备签名**保护，只带 token。")
        print("    想要更强保护：pip install cryptography  然后重新启动")
    else:
        try:
            key_pem, pub, harden = devicekey.load_or_create(base / "device_key.pem")
            print(f"[✓] 设备密钥就绪（Ed25519，公钥 {pub[:16]}…）")
            # **如实上报权限状态** —— Windows 上 chmod 不真限制读取，
            # 收不紧就得说，不能假装收紧了。
            if harden == "windows-icacls":
                print("    私钥权限：已用 icacls 收紧到只有你本人可读")
            elif harden.startswith("posix-600"):
                print("    私钥权限：600（只有你能读）")
            else:
                print(f"    [!] 私钥权限没能收紧（{harden}）—— "
                      f"同机器上的其他账号可能读到它：{base / 'device_key.pem'}")
        except Exception as e:
            print(f"[!] 设备密钥不可用（{e}）—— 退回只带 token")

    # owner 默认值：用户名@主机名。
    # ⚠️ 2026-09-24 审查实测：owner 留空时防刷规则①③（作者自装 / 同人多机）
    #    根本无法判定，信号会被打 owner_missing 且不计独立终端。
    #    与其静默丢防刷，不如默认给一个稳定值 —— 同一个人的机器通常
    #    用户名一致，规则③反而能生效；作者想精确对齐 manifest.author
    #    仍可显式传 --owner。
    default_owner = f"{getpass.getuser()}@{platform.node()}"
    owner = a.owner or st.get("owner") or os.environ.get("SHINEHUB_OWNER", "") \
        or default_owner

    body = {
        "terminal_id": st.get("terminal_id"),
        "name": a.name or st.get("name") or default_name(),
        "os": f"{platform.system()} {platform.release()} / Python {platform.python_version()}",
        "install_root": str(base),
        "owner": owner,
        "device_pubkey": pub or st.get("device_pubkey") or "",
        "env_fp": ENV_FP,
    }
    try:
        rec = _req("POST", f"{server}/api/terminals", body,
                   token=st.get("token"), key_pem=key_pem or None)
    except Exception as e:
        print(f"[x] 连不上平台 {server}：{e}")
        sys.exit(2)

    if rec.get("error"):
        print(f"[x] 注册被拒：{rec['error']}")
        if rec.get("active_terminals"):
            print("\n    这台要退役的话，在**那台**机器上跑：python agent.py --retire")
        if not st.get("token"):
            # ⚠️ 提示里的文件名必须跟 STATE_FILE 常量走（2026-09-24 审查：
            #    这里写死 state.json，而真实文件是 terminal.json —— 用户照提示
            #    删不到任何东西）。
            print(f"\n    本地没有这台终端的 token（{base / STATE_FILE}），")
            print(f"    而平台不允许无 token 认领一个已存在的 terminal_id（这正是防冒充）。")
            print(f"    两个选择：")
            print(f"      · 删掉 {base / STATE_FILE} 重新注册一台新终端；")
            print(f"      · 或者直接删掉 platform 上 data/terminals.json 里那条旧记录。")
        sys.exit(3)

    # ⚠️ token 与公钥都要存下来：
    #    · token 不存 = 下次启动又要重新注册（而重注册需要旧 token → 死循环）
    #    · 公钥不存 = 平台已经登记过了，本地却以为没有密钥
    st.update({"terminal_id": rec["terminal_id"], "name": rec["name"],
               "owner": rec.get("owner") or body.get("owner") or "",
               "device_pubkey": rec.get("device_pubkey") or pub or "",
               "has_device_key": bool(key_pem or st.get("has_device_key")),
               "token": rec.get("token") or st.get("token") or ""})
    save_state(base, st)

    if a.retire:
        return retire_terminal(server, st, key_pem)

    print(f"[✓] 已注册终端：{rec['terminal_id']}  名字：{rec['name']}")
    print(f"    安装根目录：{base}")
    if st.get("owner"):
        print(f"    机主身份：{st['owner']}（防刷用；同一人多台机器应填同一个值）")
        if st.get("owner") == default_owner:
            print("    （这是自动默认值 用户名@主机名 —— 多台机器请用 --owner 统一）")
    if st.get("has_device_key"):
        print("    设备签名：已启用（偷到 token 也无法冒充这台机器）")
    else:
        print("    设备签名：**未启用**（只有 token 这一层）")

    print("[…] 等任务中（Ctrl+C 退出）")
    idle = 0
    while True:
        try:
            r = _req("GET",
                     f"{server}/api/terminals/{st['terminal_id']}/jobs?wait={a.poll_wait}",
                     token=st.get("token"), key_pem=key_pem or None)
        except Exception as e:
            print(f"[!] 取任务失败：{e}（{5}s 后重试）")
            time.sleep(5)
            continue

        jobs = r.get("jobs") or []
        if not jobs:
            idle += 1
            if a.once:
                print("[✓] 没有待办任务（--once 结束）")
                return
            if idle % 6 == 0:
                print("    …仍在等")
            continue

        packs = {p["pack_id"]: p for p in
                 (_req("GET", f"{server}/api/packs").get("packs") or [])}

        for job in jobs:
            pid = job["pack_id"]
            # ⚠️ 防御：pack_id 必须是字符串。服务端若因为 bug 塞了个列表进来，
            #    下面 `packs.get(pid)` 会抛 TypeError: unhashable type: 'list' ——
            #    而那个异常会**把整个 agent 循环打死**，那台终端从此永久掉线。
            #    一个坏任务不该能杀掉一台机器。（2026-09-18 实际发生过。）
            if not isinstance(pid, str) or not pid:
                print(f"[!] 任务 {job.get('job_id')} 的 pack_id 不合法（{pid!r}）—— 上报失败，不中断")
                try:
                    _req("POST", f"{server}/api/jobs/{job['job_id']}/result",
                         {"status": "FAILED", "verify_ok": False, "steps": [],
                          "log": f"pack_id 不合法：{pid!r}",
                          "verify_output": "", "env_fp": ENV_FP},
                         token=st.get("token"), key_pem=key_pem or None)
                except Exception:
                    pass
                continue
            try:
                man = packs.get(pid)
                print(f"[>] 收到任务 {job['job_id']}：装「{pid}」")
                if not man:
                    out = {"status": "FAILED", "verify_ok": False, "steps": [],
                           "log": f"平台没有这个包：{pid}", "verify_output": ""}
                else:
                    out = install_job(server, base, job, man,
                                      auto_yes=a.yes, consents=consents)
                    for s in out["steps"]:
                        print(f"    · {s['cmd']}  exit={s['exit']}  {s['seconds']}s")
            except Exception as e:
                # 同样：**一个任务炸了不许把 agent 带走**
                print(f"[!] 处理任务 {job.get('job_id')} 时出错：{e!r} —— 上报失败后继续")
                out = {"status": "FAILED", "verify_ok": False, "steps": [],
                       "log": f"agent 处理任务时异常：{e!r}", "verify_output": "",
                       "env_fp": ENV_FP}
            try:
                res = _req("POST", f"{server}/api/jobs/{job['job_id']}/result", out,
                           token=st.get("token"), key_pem=key_pem or None)
                print(f"[{'+' if out['verify_ok'] else '-'}] 上报完成：{res.get('status')}")
            except Exception as e:
                print(f"[!] 上报失败：{e}")

        if a.once:
            return


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n已退出")
