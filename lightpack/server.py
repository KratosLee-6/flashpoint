#!/usr/bin/env python3
"""闪光站 —— 平台侧：终端注册 + 推送安装。

设计铁律（对应 19-分账合规与正反馈.md §5.1）：
  「已推送」和「已下载」都不算成功；只有终端上报 verify 通过才算成功。
  所以本服务**从不自己把 job 标成 success** —— 它只等终端回话。

只用标准库，零依赖。

    python server.py            # 默认 http://127.0.0.1:8321
    python server.py --port 8321
"""
from __future__ import annotations

import argparse
import json
import mimetypes
import os
import secrets
import sys
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs

ROOT = Path(__file__).resolve().parent
# 数据目录可用 SHINEHUB_DATA 覆盖 —— **测试必须用这个**（见 tests/harness.py）。
# 不隔离的话，回归每跑一遍就往演示数据里灌一批"受害者终端/攻击者终端"，
# 以及它们上报的"安装成功"。最坏的一次界面上显示「24 个真装」，
# 那全是测试痕迹 —— **那就是虚报数据**。（2026-09-18 实际踩到）
DATA = Path(os.environ.get("SHINEHUB_DATA") or (ROOT / "data"))
PACKS = ROOT / "packs"
DATA.mkdir(parents=True, exist_ok=True)

# ── 信号分级（防刷）────────────────────────────────────────────────
# 设计见 05_建设规划/22-信号环防刷设计.md。v0.3 只做三条零成本规则 + 证据分级，
# 抽查机制（AUDITED）与信誉分留给 v0.5。
sys.path.insert(0, str(ROOT))
from signals import (SignalBook, pack_hashes, payload_files,   # noqa: E402
                     LEVELS, SOCIAL_KINDS)

SIGNALS = SignalBook(DATA / "signals.json")

# ── 排序（让好东西自己浮上来）──────────────────────────────────────────
# 权重**从数据涌现**（哪种社交行为能预测"真的有人装"），样本不够就用缺省并如实标注。
# 2026-09-24 审查：不落盘 WeightStore —— feed() 每次现算（数据量小，现算更便宜，
# 也永远不会有「落盘的旧权重压过新数据」这种不一致）。ranking.WeightStore 留给测试。
import ranking                                          # noqa: E402


def ranking_rows() -> list[dict]:
    """把信号账本整理成排序用的行。

    **所有计数都用「去重人数」** —— 次数连点就能刷，人数不行。
    尤其是 `verified`（地面真值）用的是**去重终端数**，跟防刷层同一个口径。
    """
    ids = {s["pack_id"] for s in SIGNALS.data["signals"]}
    ids |= {s["pack_id"] for s in SIGNALS.data["social"]}
    rows = []
    for pid in sorted(ids):
        st = SIGNALS.pack_stats(pid)
        sc = SIGNALS.social_stats(pid)
        ts = [s.get("ts", 0) for s in SIGNALS.data["signals"] if s["pack_id"] == pid]
        ts += [s.get("ts", 0) for s in SIGNALS.data["social"] if s["pack_id"] == pid]
        rows.append({
            "pack_id": pid,
            "verified": st["distinct_terminals"],
            "like": sc["by_kind"]["like"]["people"],
            "save": sc["by_kind"]["save"]["people"],
            "comment": sc["by_kind"]["comment"]["people"],
            "share": sc["by_kind"]["share"]["people"],
            "latest_ts": max(ts) if ts else 0,
        })
    return rows


def feed() -> dict:
    """曝光位：按分数排好序的闪光列表 + **这个排序是怎么来的**。

    排序是最容易被怀疑"暗箱"的地方，所以这里把每个包的分**逐项拆开**，
    并说清权重是"从数据学出来的"还是"缺省值"。
    """
    rows = ranking_rows()
    w, source, meta = ranking.derive_weights(rows)      # 现算，不依赖落盘
    ranked = ranking.rank(rows, w)                      # why 由 rank() 一起给出
    return {"feed": ranked, "weights": w, "weights_source": source,
            "weights_meta": meta, "level_labels": LEVELS}

# ── 设备密钥（DPoP 风格）────────────────────────────────────────────
# 解决"偷走 token 就能冒充这台终端"：光有 token 没用，还得有那台机器上的私钥。
# 服务器只存**公钥** → 库泄漏不会连累任何终端。
# 设计见 devicekey.py 顶部注释（含"为什么不用 MAC 地址"的实测理由）。
import devicekey                                        # noqa: E402

PROOF_REPLAY = devicekey.ReplayCache()
# 活跃终端上限：一个 owner 最多几台（0 = 不限）。
# 这是真正卡住"注册无限个独立终端刷分"的地方 —— 密钥对防不住批量生成，
# **账号/机主维度的上限才防得住**，因为它有成本（手机验证等）。
MAX_ACTIVE_TERMINALS = int(os.environ.get("SHINEHUB_MAX_TERMINALS", "3"))
ACTIVE_DAYS = int(os.environ.get("SHINEHUB_ACTIVE_DAYS", "30"))


def _note(msg: str) -> None:
    """服务端日志。用于「不影响主流程但必须留痕」的事（如信号被降级）。"""
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)

# 安全扫描器（上传必检）
sys.path.insert(0, str(ROOT / "scan"))
try:
    import scanner as secscan
except Exception as _e:                      # 扫描器不在也不该让平台起不来
    secscan = None
    print(f"[!] 安全扫描器没加载：{_e!r}")

_LOCK = threading.Lock()
# 长轮询等待中的终端：terminal_id -> threading.Event
_WAITERS: dict[str, threading.Event] = {}


# ---------------------------------------------------------------- 存储

def store_path(name: str) -> Path:
    return DATA / f"{name}.json"


def load(name: str, default):
    p = store_path(name)
    if not p.exists():
        return default
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return default


def save(name: str, obj) -> None:
    p = store_path(name)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(p)


# ---------------------------------------------------------------- 业务

def pack_files(d: Path) -> list[str]:
    """包里该分发哪些文件（**口径的唯一权威在 signals.payload_files**）。

    排除编译垃圾与元数据 —— 2026-09-17 实测：payload/__pycache__/*.pyc 被打进了包，
    下载清单里混进了 3 个无用文件。分发物必须干净。
    2026-09-24：与 signals.pack_hashes()（发布哈希基线）收敛到同一个函数 ——
    两边口径不一致时，含 .log/.idea 的包会被「缺少平台发布的文件」误判 UNVERIFIED。
    """
    return payload_files(d)


def list_packs() -> list[dict]:
    out = []
    for d in sorted(PACKS.iterdir()):
        mf = d / "manifest.json"
        if not mf.is_file():
            continue
        try:
            m = json.loads(mf.read_text(encoding="utf-8"))
        except Exception as e:
            m = {"pack_id": d.name, "name": d.name, "error": f"manifest 解析失败: {e}"}

        # ⚠️ **目录名是唯一权威的包标识**，不是 manifest 里的 pack_id。
        # 因为服务端解析包路径用的是目录名（PACKS / pack_id）。
        # 两者不一致时，UI 拿 manifest 的 id 去推，服务端就找不到包。
        # （2026-09-17 实测踩到：夹具目录叫 evil-fixture，manifest 写 evil-skill。）
        declared = m.get("pack_id")
        if declared and declared != d.name:
            m["_pack_id_mismatch"] = (
                f"目录名是「{d.name}」，但 manifest.pack_id 写的是「{declared}」。"
                f"本服务以**目录名**为准；请把 manifest.pack_id 改成「{d.name}」，否则别处会找不到这个包。")
        m["pack_id"] = d.name
        m["_declared_pack_id"] = declared
        m["_dir"] = d.name
        m["_payload_files"] = pack_files(d)
        m["_size_bytes"] = sum(
            (d / f).stat().st_size for f in m["_payload_files"]
        )
        out.append(m)
    return out


# ── 换代重测（自我进化）────────────────────────────────────────────
# 设计见 05_建设规划/25-换代重测.md 与总纲 §3.2。
# 一句话：**终端报上环境指纹，平台比对；变了就把台上装过的包自动重测一遍。**
# 没有这个机制，"模型升级了"产品永远不会知道 —— 所谓自我进化就只是口号。
import env_probe                                        # noqa: E402
import retest                                           # noqa: E402


def _envs() -> dict:
    return load("env", {}) or {}


def _snaps() -> dict:
    return load("snaps", {}) or {}


def note_env(tid: str, rec: dict, fp: dict) -> dict | None:
    """收到一台终端的环境指纹 → 存下、比对、必要时**安排重测**。

    返回 diff（只有"变了"才返回，没变返回 None —— 不制造无事发生的记录）。
    """
    if not (fp or {}).get("fp"):
        return None
    with _LOCK:
        envs = _envs()
        old = envs.get(tid)
        d = env_probe.diff(old, fp)
        if not d["changed"]:
            return None
        envs[tid] = {**fp, "at": time.time(),
                     "at_h": time.strftime("%Y-%m-%d %H:%M:%S")}
        save("env", envs)

    # 这台机器装过什么 → 那些包要重测
    todo = _installed_packs(rec)
    plan = retest.plan(todo, d)
    if not plan["needed"]:
        _note(f"「{rec.get('name', tid)}」环境变了（{plan['why']}），"
              f"但它还没装过任何包 —— 不用重测")
        return d

    _note(f"环境变了（{plan['why']}）→ 给「{rec.get('name', tid)}」安排 "
          f"{len(todo)} 件重测")
    try:
        # ⚠️ 签名是 `create_jobs(pack_id, terminal_ids)` —— **一个包一个任务**。
        #    一开始写成 `create_jobs(plan["packs"], [tid])`（参数传反），
        #    `plan["packs"]` 是个**列表**，于是 job["pack_id"] 变成了 ['huayu-eval']，
        #    结果 agent 那边 `packs.get(['huayu-eval'])` 直接
        #    **TypeError: unhashable type: 'list'** 崩掉。
        #    更值得记住的是：这个 bug 在调试输出里已经露出来了 ——
        #    `job_3d8e4b517c ['huayu-eval'] DISPATCHED`，包名外面带着中括号。
        #    看见了却没认出来，多花了好几轮。**输出里形状不对的地方要停一下。**
        made = []
        for pid in plan["packs"]:
            r = create_jobs(pid, [tid])
            made.extend(r.get("jobs", []))
        # 标成 retest（跟用户主动推的安装区分开）—— 报告里要能分辨
        # ⚠️ create_jobs 自己会拿锁并释放，所以这里是**再拿一次**（不是嵌在里面 ——
        #    _LOCK 是普通 Lock 不可重入，嵌套会死锁）
        with _LOCK:
            jobs = load("jobs", {}) or {}
            for j in made:
                if j["job_id"] in jobs:
                    jobs[j["job_id"]]["kind"] = "retest"
                    jobs[j["job_id"]]["why"] = plan["why"]
            save("jobs", jobs)
    except Exception as e:
        _note(f"安排重测失败：{e}")
    return d


def _installed_packs(rec: dict) -> list[str]:
    """从终端记录里取出"它装过哪些包"。

    ⚠️ 坑：`installed` 存的是**字典列表**
        `[{"job_id":..., "pack_id":..., "at":..., "where":...}]`，
    **不是包名列表**。一开始直接 `for p in installed` 把字典当包名用 →
    `PACKS / {dict}` 抛 `TypeError`。

    更糟的是那个异常**逃出了 note_env**，把 agent 的注册请求打成 500 ——
    观测层把主流程搞挂了。所以除了这里修对，调用方也加了 try（见 register_terminal）。
    """
    out = []
    for x in (rec.get("installed") or []):
        pid = x.get("pack_id") if isinstance(x, dict) else x
        if isinstance(pid, str) and pid and _pack_exists(pid) and pid not in out:
            out.append(pid)
    return out


def _pack_exists(pid) -> bool:
    """这个包还在台上吗。**容错** —— 传进来不是字符串就返回 False，绝不抛。"""
    if not isinstance(pid, str) or not pid or "/" in pid or "\\" in pid:
        return False
    try:
        return (PACKS / pid / "manifest.json").is_file()
    except Exception:
        return False


def _sandbox_rank(level) -> int:
    """隔离等级 → 数值（sandbox.LEVELS：0=NONE 1=ENV_ONLY 2=PROCESS_JAIL）。"""
    import sandbox as _sb
    rev = {v: k for k, v in _sb.LEVELS.items()}
    return rev.get(level or "", 0)


def record_retest(job: dict, body: dict) -> tuple[str, str] | None:
    """一次执行结束 → 跟这台机器上次跑同一个包的结果比，判它算变了没有。

    **每个包在每个终端上的每次执行都会留下快照** —— 因为"有没有变"
    只有跟自己的上一次比才知道。这也是为什么第一次装不算重测（没有上一次）。
    沙箱隔离等级也在这里比：**降级了必须写进理由**（总纲 §5.2 防线④
    「禁止静默降级」—— 2026-09-24 审查：之前没有任何地方做这个比较）。
    """
    tid, pid = job.get("terminal_id"), job.get("pack_id")
    if not tid or not pid:
        return None
    after = retest.snapshot(body)
    with _LOCK:
        snaps = _snaps()
        per = snaps.setdefault(tid, {})
        before = per.get(pid)
        state, why = retest.classify(before, after)
        if before and _sandbox_rank(after.get("sandbox_level")) < _sandbox_rank(before.get("sandbox_level")):
            why += (f"；⚠️ 沙箱隔离从 {before.get('sandbox_level')} "
                    f"降到 {after.get('sandbox_level')} —— 降级了却不说，"
                    f"等于骗用户说「有沙箱保护」")
        after["state"] = state
        after["at_h"] = time.strftime("%Y-%m-%d %H:%M:%S")
        per[pid] = after
        save("snaps", snaps)

        # 第一次装没有"上一次"可比 —— 不写进重测历史（写了就是凑数）
        if before:
            hist = load("retests", []) or []
            done_ids = {h.get("job_id") for h in hist}
            # 任务可能被重派（见 take_pending 的 REDISPATCH_AFTER）——
            # 同一个 job_id 只记一条，否则一次安装会变成两条记录
            if job.get("job_id") in done_ids:
                return state, why
            hist.append({
                "at": time.time(),
                "at_h": time.strftime("%Y-%m-%d %H:%M:%S"),
                "terminal_id": tid, "pack_id": pid,
                "job_id": job.get("job_id"),
                "kind": job.get("kind") or "install",
                "state": state, "reason": why,
                "env_fp": (after or {}).get("env_fp", {}).get("fp")
                          if isinstance(after.get("env_fp"), dict) else None,
            })
            save("retests", hist[-1000:])
            if state in ("BROKEN", "REGRESSED"):
                _note(f"⚠️ 重测「{pid}」→ {state}：{why}")
    return state, why


def retest_view() -> dict:
    """换代重测的界面数据：环境变更史 + 重测报告。"""
    envs = _envs()
    hist = load("retests", []) or []
    rep = retest.report(hist[-200:])
    terms = load("terminals", {}) or {}
    env_rows = []
    for tid, e in envs.items():
        env_rows.append({
            "terminal_id": tid,
            "name": (terms.get(tid) or {}).get("name", tid),
            "at_h": e.get("at_h"),
            "models": e.get("models") or {},
            "fp": e.get("fp"),
        })
    env_rows.sort(key=lambda x: x.get("at_h") or "", reverse=True)
    return {
        **rep,
        "states": {k: {"label": v["label"], "desc": v["desc"],
                       "sev": v["sev"]} for k, v in retest.STATES.items()},
        "env_rows": env_rows[:20],
        "n_hist": len(hist),
    }


def register_terminal(body: dict, req_token: str = "",
                      req_proof: str = "") -> tuple[dict, int]:
    """注册 / 更新终端。返回 (记录, HTTP 状态码)。

    ⚠️ 2026-09-17 修两个洞（都属"看着安全、其实裸奔"）：
      ① **token 只在注册时签发，全代码库没有一处校验它** ——
         于是任何人可以轮询任意终端的任务、冒充任意终端上报结果，
         **直接绕过整层防刷**（伪造 VERIFIED 信号）。校验已加到所有终端作用域端点。
      ② **重注册一个已知 terminal_id 会把它的 token 原样返回** ——
         等于"知道 id 就拿到钥匙"。已注册过的终端必须带对 token 才能更新。
    另外：owner 一经设定不可改，否则等于可以随时换个身份规避防刷规则①③。
    （**已知残留**：owner 仍是自报值 —— 根治要靠 device flow + 账号登录，
      让 owner 变成认证过的账号 id 而不是字符串。写在 docs 里，别假装已解决。）
    """
    with _LOCK:
        terms = load("terminals", {})
        tid = body.get("terminal_id")
        if not tid:
            tid = "term_" + uuid.uuid4().hex[:10]
        rec = terms.get(tid, {})

        # 洞②：已注册过的终端，必须带对 token 才能更新
        if rec:
            have = rec.get("token") or ""
            if not req_token or not secrets.compare_digest(req_token, have):
                return ({"error": "这个终端已经注册过了。更新它需要带上原来的 token"
                                   "（Authorization: Bearer <token>）。"
                                   "如果你确实要一台新终端，请不要传 terminal_id。"}, 401)
            # 而且要**带设备签名** —— 光有 token 的人不该能改这台终端的登记信息
            if rec.get("device_pubkey"):
                ok, why = devicekey.verify_proof(
                    rec["device_pubkey"], req_proof, "POST", "/api/terminals",
                    PROOF_REPLAY)
                if not ok:
                    return ({"error": f"更新终端登记需要设备签名，校验失败：{why}"}, 401)

        # owner 不可变（防"换身份规避规则"）
        if rec and rec.get("owner") and body.get("owner") and body["owner"] != rec["owner"]:
            return ({"error": f"这台终端的机主已经登记为「{rec['owner']}」，不能改成"
                               f"「{body['owner']}」。防刷规则靠它判定「同一人多台机器」，"
                               f"允许随时改等于规则形同虚设。要换身份请新开一台终端。"}, 409)

        owner = rec.get("owner") or body.get("owner") or ""

        # ── 活跃终端上限（新终端才查；老终端更新不受影响）──────────
        if not rec and owner and MAX_ACTIVE_TERMINALS > 0:
            act = active_terminals_of(terms, owner)
            if len(act) >= MAX_ACTIVE_TERMINALS:
                names = "、".join(
                    f"{t.get('name', t['terminal_id'])}（{_ago(t.get('last_seen', 0))}前见过）"
                    for t in act)
                return ({
                    "error": f"机主「{owner}」已经有 {len(act)} 台活跃终端"
                             f"（上限 {MAX_ACTIVE_TERMINALS} 台）：{names}。"
                             f"防刷规则靠「一个机主算一个独立用户」成立，"
                             f"所以不能无限加机器。请先退役一台："
                             f"在要退役的机器上跑 `python agent.py --retire`，"
                             f"或者删掉 platform 上 data/terminals.json 里那条记录。",
                    "active_terminals": [
                        {"terminal_id": t["terminal_id"], "name": t.get("name"),
                         "last_seen": t.get("last_seen")} for t in act],
                }, 409)

        pub = body.get("device_pubkey") or rec.get("device_pubkey") or ""
        rec.update({
            "terminal_id": tid,
            "owner": owner,
            "name": body.get("name") or rec.get("name") or tid,
            "os": body.get("os") or rec.get("os") or "(未知)",
            "install_root": body.get("install_root") or rec.get("install_root") or "",
            "token": rec.get("token") or secrets.token_urlsafe(32),
            # 设备公钥：**只在第一次登记，之后不可改**
            # （允许改 = 偷到 token 的人可以换成自己的公钥，等于这个机制白做）
            "device_pubkey": rec.get("device_pubkey") or pub,
            "registered_at": rec.get("registered_at") or time.time(),
            "last_seen": time.time(),
            "seen_count": int(rec.get("seen_count", 0)),
            "installed": rec.get("installed", []),
        })
        terms[tid] = rec
        save("terminals", terms)
    # ⚠️ 必须在 with _LOCK **之外**调 —— _LOCK 是不可重入的普通 Lock，
    #    而 note_env 要自己拿锁（它还会调 create_jobs，那个也拿锁）。
    #    在锁里调它会直接死锁：整个平台卡住，且没有任何报错。
    #
    # ⚠️ 而且**必须包 try** —— 重测是观测层，观测层出 bug 绝不能让"注册"失败。
    #    （2026-09-18 实际踩到：note_env 里一个 TypeError 把注册打成了 500。
    #      那类 bug 最坏的地方是它伪装成"网络问题"，你去查网络查半天。）
    try:
        note_env(tid, rec, body.get("env_fp") or {})
    except Exception as e:
        _note(f"环境指纹/重测安排失败（**不影响注册**）：{e!r}")
    return (rec, 201 if not body.get("terminal_id") else 200)


def active_terminals_of(terms: dict, owner: str) -> list[dict]:
    """某机主名下**仍然活跃**的终端（最近 ACTIVE_DAYS 天有心跳，且未退役）。"""
    cut = time.time() - ACTIVE_DAYS * 86400
    return [t for t in terms.values()
            if t.get("owner") == owner
            and not t.get("retired_at")
            and t.get("last_seen", 0) >= cut]


def retire_terminal(tid: str) -> dict:
    """退役一台终端：**不再算进活跃名额**，但保留它的信号历史。

    为什么不删记录：那些"安装并跑通"是真实发生过的，删掉会让历史账目对不上。
    退役只改一件事 —— 它不再占名额、也不能再上报。
    """
    with _LOCK:
        terms = load("terminals", {})
        rec = terms.get(tid)
        if not rec:
            return {"error": f"没有这个终端：{tid}"}
        rec["retired_at"] = time.time()
        terms[tid] = rec
        save("terminals", terms)
    return {"ok": True, "terminal_id": tid, "owner": rec.get("owner", ""),
            "install_root": rec.get("install_root", ""),
            "retired_at": rec["retired_at"]}


def _ago(ts: float) -> str:
    d = max(0, time.time() - ts)
    for unit, n in (("天", 86400), ("小时", 3600), ("分钟", 60)):
        if d >= n:
            return f"{int(d // n)} {unit}"
    return "刚刚"


def touch_terminal(tid: str) -> None:
    with _LOCK:
        terms = load("terminals", {})
        if tid in terms:
            terms[tid]["last_seen"] = time.time()
            terms[tid]["seen_count"] = int(terms[tid].get("seen_count", 0)) + 1
            save("terminals", terms)


def scan_cache() -> dict:
    return load("scans", {})


def run_scan(pack_id: str) -> dict:
    """跑一遍上传必检，结果缓存下来。"""
    if secscan is None:
        return {"error": "扫描器模块没加载，检查 scan/scanner.py 在不在"}
    d = PACKS / pack_id
    if not d.is_dir():
        return {"error": f"没有这个包：{pack_id}"}
    r = secscan.scan(d, run_external=True)
    r["scanned_at"] = time.time()
    cache = scan_cache()
    cache[pack_id] = {
        "verdict": r["verdict"],
        "counts": r["counts"],
        "blocking_count": r["blocking_count"],
        "files_scanned": r["files_scanned"],
        "scanned_at": r["scanned_at"],
        "external": [{"engine": e["engine"], "available": e.get("available")}
                     for e in (r.get("external") or [])],
        # 只留阻断级的明细，避免缓存膨胀
        "blocking": [
            {"severity": f["severity"], "check": f["check"], "file": f["file"],
             "line": f["line"], "why": f["why"], "evidence": f["evidence"],
             "fix": f["fix"]}
            for f in r["findings"] if f["severity"] in secscan.BLOCKING
        ][:20],
        "warnings": [
            {"severity": f["severity"], "check": f["check"], "file": f["file"],
             "line": f["line"], "why": f["why"]}
            for f in r["findings"] if f["severity"] not in secscan.BLOCKING
        ][:20],
    }
    # **过检即登记发布哈希** —— 这是防刷哈希比对的基准。
    # 只有过了检的包才登记：没过检的包本来就不许上台，登记了反而给攻击者一个比对基准。
    # （2026-09-17：没有这一步的话 published_hashes() 永远返回空，
    #   哈希校验会被静默跳过 —— 看着有防护，实际什么也没查。）
    # 哈希只存一处（pack_hashes.json），避免扫描缓存和它两份数据打架。
    if r["verdict"] == "PASS":
        r["published_hashes"] = publish_hashes(pack_id)
    with _LOCK:
        save("scans", cache)
    return r


def gate_check(pack_id: str) -> str | None:
    """上传必检的闸门。返回 None = 放行，返回字符串 = 拒绝理由。

    设计铁律（见 05_建设规划/20-审核扫描与收款归属.md §2.6）：
      **未过检不许上台；过检但有阻断项也不许上台。**
    扫描器缺席时同样拒绝（fail-closed，2026-09-24 审查改）：
    「扫不成」和「没扫过」在闸门口是同一件事 —— 之前这里返回 None 放行，
    扫描器一旦加载失败整道防线就静默消失，UI 里只剩一个没人看的字段。
    """
    if secscan is None:
        return ("安全扫描器没加载成功 —— 无法过检。按「未过检不许上台」拒绝。"
                "检查 scan/scanner.py 是否在、能否 import（服务端启动日志里有原因）。")
    sc = scan_cache().get(pack_id)
    if not sc:
        return (f"「{pack_id}」还没过安全扫描。按规范，**未过检不许上台** —— "
                f"先调 POST /api/scan 扫一遍。")
    if sc["verdict"] == "BLOCK":
        return (f"「{pack_id}」安全扫描未通过（{sc['blocking_count']} 个阻断项），"
                f"不许上台。明细见 GET /api/state 里该包的 _scan。")
    return None


def create_jobs(pack_id: str, terminal_ids: list[str]) -> dict:
    """建任务。返回 {jobs, warnings}。

    如果目标终端当前离线，仍然建任务（它上线后会领走），但**必须当场告诉调用方**
    —— 否则用户点一下没有任何反馈，会以为坏了。
    （2026-09-17 实测：KX 连点两次都石沉大海，就是因为服务端默默排队不出声。）
    """
    now = time.time()
    window = float(os.environ.get("SHINEHUB_ONLINE_WINDOW", "45"))
    with _LOCK:
        terms = load("terminals", {})
        jobs = load("jobs", {})
        created, warnings = [], []
        for tid in terminal_ids:
            t = terms.get(tid)
            if not t:
                warnings.append(f"终端 {tid} 不存在，已跳过")
                continue
            if (now - t.get("last_seen", 0)) >= window:
                warnings.append(
                    f"终端「{t.get('name', tid)}」当前离线（{now - t.get('last_seen', 0):.0f} 秒没心跳）。"
                    f"任务已排队，但它上线后才会被领走 —— 需要那台机器上跑着 agent。")
            jid = "job_" + uuid.uuid4().hex[:10]
            jobs[jid] = {
                "job_id": jid,
                "pack_id": pack_id,
                "terminal_id": tid,
                "status": "PENDING",     # PENDING → DISPATCHED → VERIFIED / FAILED
                "created_at": now,
                "dispatched_at": None,
                "finished_at": None,
                "result": None,
            }
            created.append(jobs[jid])
        save("jobs", jobs)
    for tid in terminal_ids:
        ev = _WAITERS.get(tid)
        if ev:
            ev.set()
    return {"jobs": created, "warnings": warnings}


# 派发出去了、但迟迟没有回报的任务，**重新派一次**。
#
# 为什么必须有（2026-09-18 实际踩到）：终端的**长轮询响应可能丢**
# （连接被断、进程重启、客户端超时、中间设备掐连接）。原来 take_pending
# 只发 PENDING —— 所以任务一旦标成 DISPATCHED，**就永远不会再发第二次**。
# 用户看到的现象是：点了"装到我的终端"，界面显示「已派发」，
# 然后**什么都不发生，而且没有任何报错**。
#
# 这个项目最怕的就是这种静默失败（口径：**「已推送」「已下载」都不算成功**）。
# 代价是任务可能被送两次 —— 那个可以接受（install/verify 是可重跑的，
# 而且"跑两次"远比"永远不跑"好）。重测记录那边按 job_id 去重。
REDISPATCH_AFTER = float(os.environ.get("SHINEHUB_REDISPATCH_AFTER", "90"))


def take_pending(tid: str) -> list[dict]:
    """取出该终端的待派发任务，并把状态推进到 DISPATCHED。

    两类会被取走：
      · PENDING              —— 新的
      · DISPATCHED 且超时     —— **派过但没回报，重派**（见上面 REDISPATCH_AFTER）
    """
    now = time.time()
    with _LOCK:
        jobs = load("jobs", {})
        out = []
        for j in jobs.values():
            if j["terminal_id"] != tid:
                continue
            st = j["status"]
            if st == "PENDING":
                j["status"] = "DISPATCHED"
                j["dispatched_at"] = now
                j["attempts"] = int(j.get("attempts", 0)) + 1
                out.append(j)
            elif (st == "DISPATCHED"
                  and now - (j.get("dispatched_at") or 0) > REDISPATCH_AFTER):
                j["dispatched_at"] = now
                j["attempts"] = int(j.get("attempts", 0)) + 1
                j["redelivered"] = True
                out.append(j)
        if out:
            save("jobs", jobs)
    return out


def job_result(jid: str, body: dict) -> dict | None:
    # ⚠️ sandbox_level 走**独立通道**：它不在 proof 里，所以防刷层不会因为它
    #    没带来就判不通过。声明一下免得后面有人以为漏了字段。
    #    （隔离等级是"环境事实"，不是"这次安装的证据"。）
    with _LOCK:
        jobs = load("jobs", {})
        j = jobs.get(jid)
        if not j:
            return None
        # 只有终端的 verify 结果能决定终态；服务端不替它宣布成功
        j["status"] = body.get("status") or j["status"]
        j["result"] = {
            "ok": bool(body.get("verify_ok")),
            "steps": body.get("steps", []),
            "log": (body.get("log") or "")[-8000:],
            "verify_output": (body.get("verify_output") or "")[-4000:],
            "reported_at": time.time(),
            # 隔离等级**如实记录**（终端量出来的，不是我们声称的）。
            # 降级了却不说 = 骗用户说"有沙箱保护"（KX 定的口径）。
            "sandbox_level": body.get("sandbox_level") or "NONE",
            "sandbox_desc": body.get("sandbox_desc") or "",
            "refused": body.get("refused") or None,
        }
        j["finished_at"] = time.time()
        jobs[jid] = j
        save("jobs", jobs)

        terms = load("terminals", {})
        t = terms.get(j["terminal_id"])
        if t and body.get("verify_ok"):
            inst = [x for x in t.get("installed", []) if x.get("job_id") != jid]
            inst.append({
                "job_id": jid, "pack_id": j["pack_id"],
                "at": time.time(),
                "where": body.get("install_dir", ""),
            })
            t["installed"] = inst
            save("terminals", terms)

    # ── 信号分级（防刷）────────────────────────────────────────────
    # 放在锁外面：读包哈希要算 sha256，不该占着 _LOCK 让所有终端等着。
    # **失败也不许影响上报** —— 信号层炸了不能让人装完的包报不了成功。
    if body.get("verify_ok"):
        try:
            grade_signal_for(j, body, terms)
        except Exception as e:
            _note(f"信号分级失败（不影响安装结果）：{e!r}")

    # ── 换代重测：跟这台机器上次跑同一个包的结果比 ──────────────────
    # 同样放锁外面（record_retest 自己拿锁，嵌在 _LOCK 里会死锁）。
    # **失败了也不能影响安装结果** —— 重测是观测，不是主流程。
    try:
        state_why = record_retest(j, body)
        if state_why:
            j["retest_state"], j["retest_reason"] = state_why
    except Exception as e:
        _note(f"换代重测判定失败（不影响安装结果）：{e!r}")

    return j


def grade_signal_for(j: dict, body: dict, terms: dict) -> dict:
    """把一次成功的上报变成一条**分级后的**信号。"""
    pack_id = j["pack_id"]
    terminal_id = j["terminal_id"]

    # 包作者：从 manifest 读（目录名是权威包标识，与 list_packs 一致）
    author = ""
    mf = PACKS / pack_id / "manifest.json"
    if mf.is_file():
        try:
            author = (json.loads(mf.read_text(encoding="utf-8")) or {}).get("author", "") or ""
        except Exception:
            author = ""

    t = terms.get(terminal_id) or {}
    owner = t.get("owner") or ""
    same_owner_terms = [k for k, v in terms.items()
                        if v.get("owner") and v.get("owner") == owner and k != terminal_id]

    published = published_hashes(pack_id)
    sig = SIGNALS.grade(
        pack_id=pack_id, terminal_id=terminal_id,
        terminal_owner=owner or None, pack_author=author or None,
        terminal_ids_of_owner=same_owner_terms,
        proof=body.get("proof"),
        published_hashes=published,
    )
    _note(f"信号 {sig['level']} · {sig['label']} · 权重 {sig['weight']}"
          + (f" —— {sig['note']}" if sig.get("note") else ""))
    return sig


def published_hashes(pack_id: str) -> dict:
    """平台发布包时记录的内容哈希。没有记录就返回空（首次上报时跳过比对）。"""
    reg = load("pack_hashes", {})
    return reg.get(pack_id) or {}


def publish_hashes(pack_id: str) -> dict:
    """把当前包内容哈希登记为「平台发布的版本」。"""
    d = PACKS / pack_id
    if not d.is_dir():
        return {}
    with _LOCK:
        reg = load("pack_hashes", {})
        reg[pack_id] = pack_hashes(d)
        save("pack_hashes", reg)
    return reg[pack_id]


def snapshot() -> dict:
    terms = load("terminals", {})
    jobs = load("jobs", {})
    now = time.time()
    # ⚠️ 在线阈值必须 **大于** agent 的长轮询间隔（默认 25s），否则健康的 agent
    #    会在两次心跳之间被显示成"离线"——界面撒谎比不显示更糟。
    #    （2026-09-17 实测踩过：阈值 15s + 轮询 25s → 常驻 agent 大部分时间显示离线。）
    ONLINE_WINDOW = float(os.environ.get("SHINEHUB_ONLINE_WINDOW", "45"))
    for t in terms.values():
        t["online"] = (now - t.get("last_seen", 0)) < ONLINE_WINDOW
        t["online_window"] = ONLINE_WINDOW
        # **如实标出来**：这台终端有没有设备签名保护。
        # 不标出来 = 让人以为所有终端都一样强。降级了却不说，等于骗人。
        t["has_device_key"] = bool(t.get("device_pubkey"))
        t["retired"] = bool(t.get("retired_at"))
        t.pop("token", None)          # token 不该出现在界面/接口里（会进日志、截图）
    packs = list_packs()
    sc = scan_cache()
    for p in packs:
        c = sc.get(p["pack_id"])
        p["_scan"] = ({
            "verdict": c["verdict"], "counts": c["counts"],
            "blocking_count": c["blocking_count"],
            "scanned_at": c["scanned_at"],
        } if c else None)
        # 信号（防刷分级后的）—— 排序用 score，展示用 by_level
        p["_signals"] = SIGNALS.pack_stats(p["pack_id"])
    return {
        "packs": packs,
        "terminals": sorted(terms.values(), key=lambda x: x.get("registered_at", 0)),
        "jobs": sorted(jobs.values(), key=lambda x: x.get("created_at", 0), reverse=True)[:50],
        "signals": SIGNALS.data["signals"][-80:],
        "social": SIGNALS.data["social"][-80:],
        "retest": retest_view(),
        "levels": {k: v["label"] for k, v in LEVELS.items()},
        "now": now,
        "scanner_available": secscan is not None,
    }


# ---------------------------------------------------------------- HTTP

class Handler(BaseHTTPRequestHandler):
    server_version = "ShineHub/0.1"

    def log_message(self, fmt, *args):
        pass  # 静音，避免刷屏

    # ---- helpers
    def _json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _text(self, s, code=200, ctype="text/html; charset=utf-8"):
        body = s.encode("utf-8") if isinstance(s, str) else s
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        # 禁缓存。不加这条会真实地浪费人时间：页面是内联 JS 的单文件，
        # 浏览器会拿旧 HTML + 新接口，看到的现象是"我改的界面没生效"，
        # 然后你去查代码 —— 代码是对的，是缓存在骗你。（2026-09-18 实际踩到）
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
        self.send_header("Pragma", "no-cache")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _body(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        if not n:
            return {}
        try:
            return json.loads(self.rfile.read(n).decode("utf-8"))
        except Exception:
            return {}

    def _bearer(self) -> str:
        h = self.headers.get("Authorization") or ""
        return h[7:].strip() if h.lower().startswith("bearer ") else ""

    def _proof(self) -> str:
        return (self.headers.get("DPoP")
                or self.headers.get("X-Device-Proof") or "")

    def _auth_terminal(self, tid: str) -> dict | None:
        """校验终端身份；失败时已回好响应，调用方直接 return。

        两道锁（2026-09-17 加深）：

          **第一道 · token**（修 P0 时加的）
            原实现**从没校验过 token** —— tid 直接从 URL 取就用了。后果：
              ① 任何人拿一个 tid 就能轮询它的任务（把派给别人的包拉走）
              ② 任何人 POST {verify_ok:true} 冒充任意终端上报 →
                **整个防刷层被绕过**（伪造 VERIFIED 信号）

          **第二道 · 设备签名**（本轮加的）
            光有 token 不够 —— token 会出现在日志/代理/进程内存/本地 state.json 里，
            **复制走就能用，换台机器一样能用**。所以还要求一个用**本机私钥**签的
            proof，绑定 方法 + 路径 + 时间 + 一次性随机数。
            于是"偷到 token"不再等于"拿到这台终端"。

        **降级通道是诚实的**：没登记公钥的终端（装不上 cryptography 的老环境）
        仍然放行，但**会被如实标出来**，而不是假装它也受设备密钥保护。
        """
        rec = (load("terminals", {}) or {}).get(tid)
        if not rec:
            self._json({"error": f"没有这个终端：{tid}"}, 404)
            return None

        if rec.get("retired_at"):
            self._json({"error": f"这台终端已于 {_ago(rec['retired_at'])}前退役，"
                                 f"不能再上报。要重新启用请删掉本地 terminal.json "
                                 f"重新注册（会是一台新终端）。"}, 403)
            return None

        tok = self._bearer()
        if not tok or not secrets.compare_digest(tok, rec.get("token") or ""):
            self._json({"error": "终端身份校验失败：缺少或不匹配的 token。"
                                 "用 agent.py 启动会自动带上；手工调接口请加 "
                                 "Authorization: Bearer <token>。"}, 401)
            return None

        ok, why = True, "未登记公钥（降级通道）"
        pub = rec.get("device_pubkey") or ""
        if pub:
            ok, why = devicekey.verify_proof(
                pub, self._proof(), self.command,
                urlparse(self.path).path, PROOF_REPLAY)
        if not ok:
            self._json({
                "error": f"设备签名校验失败：{why}",
                "how_to_fix": ("用 agent.py 启动会自动带上签名。"
                               "手工调接口需要额外发 DPoP 头，"
                               "内容用本机私钥签（见 devicekey.make_proof）。"),
                "terminal_has_device_key": bool(pub),
            }, 401)
            return None
        return rec

    # ---- routes
    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        path = u.path

        if path == "/":
            return self._text(INDEX_HTML)
        if path == "/api/state":
            return self._json(snapshot())
        if path == "/api/packs":
            # 带上扫描结论：终端要拿它给用户看（"这个包过检了吗"）
            packs = list_packs()
            sc = scan_cache()
            for p in packs:
                c = sc.get(p["pack_id"])
                p["_scan"] = ({"verdict": c["verdict"], "counts": c["counts"],
                               "blocking_count": c["blocking_count"]} if c else None)
            return self._json({"packs": packs})

        # 曝光位：排好序的闪光列表（让好东西自己浮上来）
        if path == "/api/feed":
            return self._json(feed())

        # 换代重测：环境变更史 + 重测报告（自我进化看得见）
        if path == "/api/retest":
            return self._json(retest_view())

        # 终端长轮询取任务
        if path.startswith("/api/terminals/") and path.endswith("/jobs"):
            tid = path.split("/")[3]
            if self._auth_terminal(tid) is None:      # ⚠️ 不校验 = 谁都能拉走别人的任务
                return
            touch_terminal(tid)      # 心跳：每次轮询都刷新 last_seen
            wait = min(float((q.get("wait") or ["0"])[0]), 30.0)
            jobs = take_pending(tid)
            if not jobs and wait > 0:
                ev = _WAITERS.setdefault(tid, threading.Event())
                ev.clear()
                ev.wait(timeout=wait)
                jobs = take_pending(tid)
            return self._json({"jobs": jobs})

        # pack 文件下载
        if path.startswith("/packs/"):
            rel = path[len("/packs/"):]
            target = (PACKS / rel).resolve()
            try:
                target.relative_to(PACKS.resolve())
            except ValueError:
                return self._json({"error": "forbidden"}, 403)
            if target.is_dir():
                return self._json({"error": "is a directory"}, 400)
            if not target.is_file():
                return self._json({"error": "not found"}, 404)
            ctype = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
            return self._text(target.read_bytes(), ctype=ctype)

        return self._json({"error": "not found"}, 404)

    def do_POST(self):
        u = urlparse(self.path)
        path = u.path
        body = self._body()

        if path == "/api/terminals":
            rec, code = register_terminal(body, self._bearer(), self._proof())
            return self._json(rec, code)

        # 退役：释放机主的活跃终端名额（保留信号历史）
        if path.startswith("/api/terminals/") and path.endswith("/retire"):
            tid = path.split("/")[3]
            if self._auth_terminal(tid) is None:
                return
            return self._json(retire_terminal(tid))

        # 社交信号：点赞 / 收藏 / 评论 / 转发
        #
        # ⚠️ **故意不要求任何证明**（不需要 token、不需要签名）。
        #    设计准则（22-信号环防刷设计.md §3）：
        #      **摩擦只加在「换钱换权」的那一个信号上。**
        #    它们最容易刷 —— 所以只让它们影响**零成本资源**（排序/曝光），
        #    碰不到繁殖权和分账。刷点赞最多让榜单难看，骗不到钱。
        if path == "/api/signals/social":
            pack_id = (body.get("pack_id") or "").strip()
            kind = (body.get("kind") or "").strip()
            if not pack_id or kind not in SOCIAL_KINDS:
                return self._json({
                    "error": f"需要 pack_id 与 kind（可选 {list(SOCIAL_KINDS)}）",
                }, 400)
            r = SIGNALS.record_social(pack_id, kind, body.get("by") or "",
                                      body.get("text") or "")
            return self._json(r, 400 if "error" in r else 200)

        if path == "/api/scan":
            pid = body.get("pack_id")
            if not pid:
                return self._json({"error": "需要 pack_id"}, 400)
            r = run_scan(pid)
            code = 200 if "error" not in r else 400
            return self._json(r, code)

        if path == "/api/push":
            pack_id = body.get("pack_id")
            tids = body.get("terminal_ids") or []
            if not pack_id or not tids:
                return self._json({"error": "需要 pack_id 与 terminal_ids"}, 400)
            # ⭐ 上传必检闸门：未过检 / 有阻断项 → 不许上台
            reason = gate_check(pack_id)
            if reason:
                return self._json({
                    "error": reason,
                    "scan": scan_cache().get(pack_id),
                    "how_to_fix": "POST /api/scan {\"pack_id\": \"...\"} 扫一遍；"
                                  "有阻断项就先修包，再重扫。",
                }, 403)
            return self._json(create_jobs(pack_id, tids), 201)

        if path.startswith("/api/jobs/") and path.endswith("/result"):
            jid = path.split("/")[3]
            job = (load("jobs", {}) or {}).get(jid)
            if not job:
                return self._json({"error": "job not found"}, 404)
            # ⚠️ 双重校验：**任务必须属于带对的 token 的那个终端**。
            #    只校验"token 有效"不够 —— 否则 A 终端能替 B 终端上报。
            if self._auth_terminal(job["terminal_id"]) is None:
                return
            j = job_result(jid, body)
            return self._json(j)

        return self._json({"error": "not found"}, 404)


INDEX_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>闪光站 · 终端推送</title>
<style>
 :root{--bg:#faf8f5;--card:#fff;--ink:#1a1a1a;--muted:#6b6b6b;--line:#e6e1da;
       --teal:#016a71;--rose:#c0392b;--green:#1e7d5a;--amber:#b8860b}
 *{box-sizing:border-box}
 body{margin:0;background:var(--bg);color:var(--ink);
      font:14px/1.6 -apple-system,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif}
 .wrap{max-width:1080px;margin:0 auto;padding:28px 22px 60px}
 h1{font-size:21px;margin:0 0 4px}
 .sub{color:var(--muted);font-size:13px;margin-bottom:22px}
 h2{font-size:14px;color:var(--muted);letter-spacing:1px;margin:26px 0 10px;font-weight:600}
 .sig-card{border:1px solid var(--border);border-radius:10px;padding:14px 16px;margin-bottom:12px;background:var(--card)}
 .sig-head{display:flex;align-items:baseline;gap:12px;flex-wrap:wrap}
 .sig-score{font-weight:700;color:#2a7d5f}
 .sig-meta{font-size:12px;color:var(--muted)}
 .sig-levels{font-size:11px;color:var(--muted);margin:6px 0 10px;letter-spacing:.5px}
 .sig-row{display:flex;align-items:center;gap:10px;padding:5px 0;border-top:1px dashed var(--border);font-size:12px}
 .sig-row.dead{opacity:.45}
 .sig-chip{color:#fff;border-radius:4px;padding:1px 6px;font-size:10px;letter-spacing:.5px}
 .sig-w{color:var(--muted);white-space:nowrap}
 .sig-o{color:var(--fg);white-space:nowrap;font-weight:600}
 .sig-n{color:var(--muted);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
 .bars{display:flex;gap:6px;flex-wrap:wrap;margin:8px 0}
 .bar{position:relative;background:#2a7d5f;border-radius:3px;padding:2px 8px;font-size:11px;color:#fff;overflow:hidden}
 .bar i{position:absolute;left:0;top:0;bottom:0;background:rgba(255,255,255,.3)}
 .bar em{position:relative;font-style:normal}
 .acts{display:flex;gap:6px;align-items:center;flex-wrap:wrap;margin-top:8px}
 .acts button{font-size:12px;padding:3px 10px;border-radius:6px;border:1px solid var(--line);background:var(--card);color:var(--fg);cursor:pointer}
 .acts button:hover{border-color:#2a7d5f}
 .grid{display:grid;grid-template-columns:1fr 1fr;gap:12px}
 .card{background:var(--card);border:1px solid var(--line);border-radius:9px;padding:14px 16px}
 .card h3{margin:0 0 4px;font-size:15px}
 .pill{display:inline-block;font-size:11px;border-radius:20px;padding:1px 8px;
       border:1px solid var(--line);color:var(--muted);margin-right:5px}
 .on{color:var(--green);border-color:var(--green)}
 .off{color:var(--muted)}
 .sum{color:var(--muted);font-size:12.5px;margin:7px 0 10px}
 button{background:var(--teal);color:#fff;border:0;border-radius:6px;
        padding:7px 13px;font-size:13px;cursor:pointer}
 button:disabled{background:#c9c4bc;cursor:default}
 select{width:100%;padding:6px 8px;border:1px solid var(--line);border-radius:6px;
        background:#fff;font-size:13px;margin-bottom:8px}
 table{width:100%;border-collapse:collapse;font-size:13px}
 th,td{text-align:left;padding:7px 9px;border-bottom:1px solid var(--line)}
 th{color:var(--muted);font-weight:600;font-size:12px}
 .st{font-weight:600}
 .st.VERIFIED{color:var(--green)} .st.FAILED{color:var(--rose)}
 .st.PENDING,.st.DISPATCHED{color:var(--amber)}
 code{background:#f2efe9;padding:1px 5px;border-radius:4px;font-size:12px}
 .empty{color:var(--muted);font-size:13px;padding:10px 0}
 pre{background:#2b2b2b;color:#e8e8e8;padding:10px;border-radius:6px;
     font-size:11.5px;overflow:auto;max-height:180px}
 .flash{padding:10px 14px;border-radius:7px;font-size:13px;margin:0 0 16px;
        border:1px solid var(--line);line-height:1.55}
 .flash.ok{background:#eef7f2;border-color:var(--green);color:var(--green)}
 .flash.warn{background:#fdf5e6;border-color:var(--amber);color:#8a6400}
</style></head><body><div class="wrap">
<h1>闪光站 · 终端推送</h1>
<div class="sub">点「装到我的终端」，平台把任务推给你的机器。
<b>「已推送」「已下载」都不算成功 —— 只有终端 verify 通过才算。</b></div>
<div id="flash" class="flash" style="display:none"></div>

<h2>★ 曝光位（按信号排序 · <span id="wsrc"></span>）</h2>
<div id="feed"></div>

<h2>★ 换代重测（自我进化 · 环境一变就自动重跑）</h2>
<div id="retest"></div>

<h2>① 闪光（可安装单元）</h2>
<div id="packs" class="grid"></div>

<h2>② 我的终端</h2>
<div id="terms"></div>

<h2>③ 安装记录</h2>
<div id="jobs"></div>

<h2>④ 信号（防刷分级 · <code>UNVERIFIED</code> 及以上计入独立性，权重 0.3 / 0.6；只有 <code>AUDITED</code> 能换繁殖权）</h2>
<div id="signals"></div>

<div id="detail"></div>
</div>
<script>
let STATE=null;
function esc(s){return String(s==null?'':s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));}
// 访客自己的标识（还没有登录，所以是自己给自己起个名字 —— 存本地，刷新后不变）
const MY_ID=(()=>{let v=localStorage.getItem('shinehub_id');
  if(!v){v='web_'+Math.random().toString(36).slice(2,10);localStorage.setItem('shinehub_id',v);}
  return v;})();
function packCard(p,terms){
  const tid=terms.map(t=>`<option value="${t.terminal_id}">${esc(t.name)}${t.online?' · 在线':' · 离线'}</option>`).join('');
  const cred=(p.credentials||[]).map(c=>`<span class="pill">${esc(c.key)}${c.required?' *':''}</span>`).join('');
  const sc=p._scan;
  const badge = !sc ? '<span class="pill">⚪ 未过安全检</span>'
    : (sc.verdict==='PASS'
        ? '<span class="pill on">✅ 已过检</span>'
        : `<span class="pill" style="color:var(--rose);border-color:var(--rose)">🛑 ${sc.blocking_count} 个阻断项</span>`);
  return `<div class="card">
    <h3>${esc(p.name)} <span class="pill">v${esc(p.version)}</span></h3>
    <div class="sum">${esc(p.summary||'')}</div>
    <div style="margin-bottom:8px">${badge}${cred}</div>
    <div class="pill">${p._payload_files?p._payload_files.length:0} 个文件</div>
    <div class="pill">${((p._size_bytes||0)/1024).toFixed(1)} KB</div>
    <div style="margin-top:10px">
      <select id="sel-${p.pack_id}">${tid||'<option>（还没有终端注册）</option>'}</select>
      <button ${terms.length?'':'disabled'} onclick="push('${p.pack_id}')">装到我的终端</button>
      <button style="background:#6b6b6b;margin-left:6px" onclick="runScan('${p.pack_id}')">扫一遍安全</button>
      ${sc?'<button style="background:#6b6b6b;margin-left:6px" onclick="showScan(\''+p.pack_id+'\')">看扫描结果</button>':''}
    </div></div>`;
}
function termCard(t){
  const inst=(t.installed||[]).length;
  return `<div class="card" style="margin-bottom:10px">
    <h3>${esc(t.name)} <span class="pill ${t.online?'on':'off'}">${t.online?'在线':'离线'}</span></h3>
    <div class="sum"><code>${esc(t.terminal_id)}</code> · ${esc(t.os)} · 已装 ${inst} 件
    · 安装根目录 <code>${esc(t.install_root||'(未报)')}</code></div></div>`;
}
function jobRow(j){
  const r=j.result||{};
  const link=r.ok?`<a href="#" onclick="showDetail('${j.job_id}');return false">看证据</a>`:
                   (r.log||r.verify_output?`<a href="#" onclick="showDetail('${j.job_id}');return false">看失败原因</a>`:'—');
  // 排队时长 ≠ 安装时长。之前把两者混成一个"耗时"，看着像装得慢，其实是没人接单。
  const wait=(j.dispatched_at&&j.created_at)?(j.dispatched_at-j.created_at):null;
  const work=(j.finished_at&&j.dispatched_at)?(j.finished_at-j.dispatched_at):null;
  const t=(wait===null&&work===null)?'—':
     `${wait!==null?('等 '+wait.toFixed(1)+'s'):''}${(wait!==null&&work!==null)?' / ':''}${work!==null?('装 '+work.toFixed(1)+'s'):''}`;
  return `<tr><td><code>${esc(j.pack_id)}</code></td>
    <td>${esc(j.terminal_id)}</td>
    <td class="st ${j.status}">${esc(j.status)}</td>
    <td>${t}</td>
    <td>${link}</td></tr>`;
}
function showDetail(jid){
  const j=STATE.jobs.find(x=>x.job_id===jid); if(!j)return;
  const r=j.result||{};
  // 沙箱等级必须显示（总纲 §5.2 防线④：等级随上报回传，界面直接显示；
  // 2026-09-24 审查：之前只埋在 log 文本里，降级了谁也看不见）。
  const sb=r.sandbox_level?`<div class="sum">沙箱隔离等级：<b>${esc(r.sandbox_level)}</b>${r.sandbox_desc?' —— '+esc(r.sandbox_desc):''}</div>`:'';
  document.getElementById('detail').innerHTML=
   `<h2>④ 任务 ${esc(jid)} 证据</h2><div class="card">
    <div class="sum">终端的 verify 结论：<b>${r.ok?'通过 ✅':'未通过 ❌'}</b>
    （服务端不替终端宣布成功）</div>
    ${sb}
    <pre>${esc((r.steps||[]).join('\n'))}</pre>
    <pre>${esc(r.verify_output||'(无 verify 输出)')}</pre>
    <pre>${esc((r.log||'').slice(-2000))}</pre></div>`;
}
async function runScan(pack_id){
  flash('⏳ 正在扫描「'+pack_id+'」…（会跑 semgrep/trivy/clamav，没装就跳过）','ok');
  const r=await (await fetch('/api/scan',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({pack_id})})).json();
  if(r.error){ flash('⚠️ '+r.error,'warn'); refresh(); return; }
  const c=r.counts||{};
  if(r.verdict==='BLOCK'){
    flash(`🛑 「${pack_id}」不通过：${r.blocking_count} 个阻断项 `+
          `(critical ${c.critical} / high ${c.high}) —— 按规范不许上台`,'warn');
    showScan(pack_id);
  } else {
    flash(`✅ 「${pack_id}」通过（${c.medium||0} 个提醒、${c.low||0} 个提示）`,'ok');
  }
  refresh();
}
async function showScan(pack_id){
  const st=await (await fetch('/api/state')).json();
  const p=(st.packs||[]).find(x=>x.pack_id===pack_id);
  if(!p||!p._scan){ flash('这个包还没有扫描记录','warn'); return; }
  // 明细要现拿（state 里只有摘要）
  const r=await (await fetch('/api/scan',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({pack_id})})).json();
  const blocks=(r.findings||[]).filter(f=>f.severity==='critical'||f.severity==='high');
  const warns=(r.findings||[]).filter(f=>f.severity!=='critical'&&f.severity!=='high');
  const fmt=f=>`  ${f.severity==='critical'?'🛑':(f.severity==='high'?'⛔':'⚠️')} [${f.severity}] ${f.check}
      ${f.file}${f.line?':'+f.line:''}
      ${f.evidence||''}
      为什么: ${f.why}
      怎么办: ${f.fix}`;
  document.getElementById('detail').innerHTML=
   `<h2>④ 安全扫描明细 · ${esc(pack_id)}</h2><div class="card">
    <div class="sum">结论：<b>${r.verdict==='BLOCK'?'🛑 不通过':'✅ 通过'}</b>
    · 扫了 ${r.files_scanned} 个文件 · 阻断项 ${r.blocking_count}</div>
    <pre>${esc(blocks.map(fmt).join('\n') || '（无阻断项）')}</pre>
    ${warns.length?`<div class="sum">提醒（不阻断）：</div><pre>${esc(warns.map(fmt).join('\n'))}</pre>`:''}
    <div class="sum">外部引擎：${esc((r.external||[]).map(e=>e.engine+(e.available?'✓':'（未装，跳过）')).join(' · '))}</div>
    </div>`;
  window.scrollTo(0, document.body.scrollHeight);
}
async function push(pack_id){
  const sel=document.getElementById('sel-'+pack_id);
  const tid=sel&&sel.value; if(!tid)return;
  const r=await (await fetch('/api/push',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({pack_id,terminal_ids:[tid]})})).json();
  const warn=(r.warnings||[]);
  flash(warn.length?('⚠️ '+warn.join(' ')):'✓ 已推送到终端，等它接单', warn.length?'warn':'ok');
  refresh();
}
function flash(msg,kind){
  const el=document.getElementById('flash');
  el.textContent=msg;
  el.className='flash '+(kind||'ok');
  el.style.display='block';
  clearTimeout(window._ft);
  window._ft=setTimeout(()=>{el.style.display='none';}, kind==='warn'?12000:4000);
}
const LVL_COLOR={SELF_TEST:'#999',SAME_OWNER:'#999',REPEAT:'#999',
                 UNVERIFIED:'#c98a00',VERIFIED:'#2a7d5f',AUDITED:'#0a6b3d'};
const SOCIAL_KINDS=[['like','👍 点赞'],['save','⭐ 收藏'],['share','↗ 转发']];

async function social(packId, kind){
  const r = await (await fetch('/api/signals/social',{method:'POST',
    headers:{'Content-Type':'application/json'},
    body:JSON.stringify({pack_id:packId, kind:kind, by:MY_ID})})).json();
  flash(r.note || r.error || '已记录', r.error?'warn':'ok');
  loadFeed();
}
async function loadFeed(){
  const d = await (await fetch('/api/feed')).json();
  const src = d.weights_source;
  document.getElementById('wsrc').innerHTML = src==='derived'
    ? '权重<b>从数据学出来</b>'
    : '权重是<b>缺省值</b>（还没学出来）';
  const meta = d.weights_meta||{};
  const note = src==='derived'
    ? `学到 ${meta.packs} 个包的样本`
    : (meta.why||'');
  const rows=(d.feed||[]);
  document.getElementById('feed').innerHTML = `
    <div class="card" style="margin-bottom:12px">
      <div style="font-size:12px;color:var(--muted)">
        排序规则：<b>「安装并跑通」是地面真值</b>，社交信号是候选预测因子，
        谁能预测"事后真的有人装"谁就获得权重。<br>
        ⚠️ 社交信号总权重<b>封顶 40%</b> —— 它们最容易刷，而真装最难刷，
        所以真装的人至少占一半话语权。${note?`<br>当前：${esc(note)}`:''}
      </div>
    </div>` + (rows.length? rows.map(feedCard).join('')
      : '<div class="empty">还没有任何信号 —— 装一次、或点个赞，榜单就有内容了</div>');
}
function feedCard(r){
  const p=(STATE.packs||[]).find(x=>x.pack_id===r.pack_id)||{};
  const parts=r.parts||{};
  const bar=Object.entries(parts).filter(([,v])=>v>0)
    .map(([k,v])=>`<span class="bar"><i style="width:${Math.min(100,v/(r.score||1)*100)}%"></i>
      <em>${esc(k)} ${v}</em></span>`).join('');
  return `<div class="card" style="margin-bottom:10px">
    <div style="display:flex;align-items:baseline;gap:12px;flex-wrap:wrap">
      <span style="font-size:20px;font-weight:700;color:var(--muted)">#${r.rank}</span>
      <b>${esc(p.name||r.pack_id)}</b>
      <span style="font-weight:700;color:#2a7d5f">${r.score}</span>
      <span style="font-size:12px;color:var(--muted)">${esc(r.why||'')}</span>
    </div>
    <div class="bars">${bar}</div>
    <div class="acts">
      ${SOCIAL_KINDS.map(([k,label])=>
        `<button onclick="social('${r.pack_id}','${k}')">${label}</button>`).join('')}
      <span style="font-size:11px;color:var(--muted);margin-left:8px">
        真装 ${r.verified} 人 · 收藏 ${r.save} · 评论 ${r.comment} · 转发 ${r.share} · 点赞 ${r.like}
        （都按<b>去重人数</b>算，不是次数）
      </span>
    </div>
  </div>`;
}
const RETEST_COLOR={BROKEN:'#c0392b',REGRESSED:'#c0392b',STILL_FAILING:'#a0522d',
                    CHANGED:'#c98a00',IMPROVED:'#2a7d5f',UNCHANGED:'#999',
                    UNLOCKED:'#0a6b3d',NEW:'#666'};
function retestPanel(){
  const r=(STATE&&STATE.retest)||{};
  const st=r.states||{};
  const env=r.env_rows||[];
  const rows=r.rows||[];
  const head=`<div class="card" style="margin-bottom:12px">
    <div style="font-size:13px">${esc(r.headline||'还没有重测记录')}</div>
    <div style="font-size:12px;color:var(--muted);margin-top:7px;line-height:1.7">
      机制：终端上报<b>环境指纹</b>（只报模型名，不报任何值）→ 平台比对 →
      变了就把这台机器装过的包<b>自动重测</b>。<br>
      这是「<b>模型是配置不是代码</b>」能成立的地基 —— 没有它，模型升级了产品永远不知道，
      "自我进化"就只是一句口号。<br>
      ⚠️ 平台能测出<b>输出变了</b>，但测不出<b>变好了</b> ——
      好坏需要评分标准。包在 verify 里输出 <code>SCORE: x</code> 才能判变强/变弱，
      否则只能说「变了」。<b>我们不拿"新模型一定更好"这个假设当事实。</b>
    </div>
  </div>`;
  const envBox = env.length? `<div class="card" style="margin-bottom:12px">
    <h3 style="font-size:13px;margin:0 0 8px">见过的环境（${env.length} 台终端）</h3>
    ${env.map(e=>`<div class="sig-row">
      <span class="sig-w">${esc(e.name)}</span>
      <span class="sig-n">${Object.entries(e.models||{}).map(([k,v])=>
        esc(k)+'='+esc(v)).join('、')||'（没有模型配置）'}</span>
      <span class="sig-o">${esc(e.at_h||'')}</span></div>`).join('')}
    <div style="font-size:11px;color:var(--muted);margin-top:6px">
      指纹：${env.map(e=>esc((e.fp||'').slice(7,19))).join(' / ')}
      —— 只有模型清单的哈希，<b>不含任何密钥</b>
    </div>
  </div>`:'';
  const list = rows.length? rows.map(x=>{
    const s=st[x.state]||{};
    const c=RETEST_COLOR[x.state]||'#666';
    const kd=(x.kind==='retest')?'<span class="pill">换环境触发</span>':'';
    return `<div class="sig-row">
      <span class="sig-w"><span style="color:${c};font-weight:700">${esc(s.label||x.state)}</span> ${kd}</span>
      <span class="sig-n">${esc(x.pack_id)} · ${esc(x.reason||'')}</span>
      <span class="sig-o">${esc(x.at_h||'')}</span></div>`;
  }).join('') : '<div class="empty">还没有重测记录 —— 装一次，然后改 .env 里的模型再重启 agent，就会触发</div>';
  return head+envBox+`<div class="card"><h3 style="font-size:13px;margin:0 0 8px">
    重测记录（${r.n||0} 条）</h3>${list}</div>`;
}
function sigRow(s){
  const dead=!s.distinct;
  // owner_missing：这条信号是在「防刷规则①③无法判定」的状态下记的 —— 必须亮出来，
  // 不能让它看起来跟正常信号一样（2026-09-24 审查：之前账面上完全看不出）。
  const om=s.owner_missing?'<span class="pill" style="color:var(--amber);border-color:var(--amber)">⚠ 未登记机主 · 规则①③未生效</span> ':'';
  return `<div class="sig-row${dead?' dead':''}">
    <span class="sig-chip" style="background:${LVL_COLOR[s.level]||'#666'}">${esc(s.level)}</span>
    <span class="sig-w">权重 ${s.weight}</span>
    <span class="sig-o">${om}${esc(s.terminal_owner||'(没填 owner)')}</span>
    <span class="sig-n" title="${esc(s.note||'')}">${esc(s.note||'')}</span>
  </div>`;
}
function signalsPanel(){
  const sigs=STATE.signals||[];
  // 只显示有信号的包，按得分从高到低
  const packs=(STATE.packs||[]).filter(p=>((p._signals||{}).reports));
  if(!packs.length) return `<div class="empty">还没有信号 —— 往终端推一个闪光就有了。<br>
    计入「独立终端」的是 <code>UNVERIFIED</code> 及以上（权重 0.3 / 0.6）；
    作者自装 / 同人多机 / 重复装 / <b>没登记机主的终端</b>一律不计独立。</div>`;
  packs.sort((a,b)=>((b._signals.score)||0)-((a._signals.score)||0));
  return packs.map(p=>{
    const g=p._signals||{};
    const by=Object.entries(g.by_level||{}).filter(([,v])=>v).map(([k,v])=>`${k}×${v}`).join('  ');
    return `<div class="sig-card">
      <div class="sig-head">
        <b>${esc(p.name||p.pack_id)}</b>
        <span class="sig-score">得分 ${g.score}</span>
        <span class="sig-meta">真算数的独立终端 ${g.distinct_terminals} · 共上报 ${g.reports} 条 · 被排除 ${g.excluded} 条</span>
      </div>
      <div class="sig-levels">${esc(by)}</div>
      ${sigs.filter(s=>s.pack_id===p.pack_id).slice(-8).reverse().map(sigRow).join('')}
    </div>`;
  }).join('');
}
async function refresh(){
  STATE=await (await fetch('/api/state')).json();
  const terms=STATE.terminals||[];
  document.getElementById('packs').innerHTML=
    (STATE.packs||[]).map(p=>packCard(p,terms)).join('')||'<div class="empty">还没有闪光</div>';
  document.getElementById('terms').innerHTML=
    terms.map(termCard).join('')||'<div class="empty">还没有终端注册 —— 在目标机器上跑 <code>python agent.py</code></div>';
  document.getElementById('jobs').innerHTML=
    (STATE.jobs||[]).length?`<table><tr><th>闪光</th><th>终端</th><th>状态</th><th>耗时</th><th></th></tr>
      ${STATE.jobs.map(jobRow).join('')}</table>`:'<div class="empty">还没有推送记录</div>';
  document.getElementById('signals').innerHTML=signalsPanel();
  document.getElementById('retest').innerHTML=retestPanel();
  loadFeed();
}
refresh(); setInterval(refresh,3000);
</script></body></html>
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8321)
    a = ap.parse_args()
    srv = ThreadingHTTPServer((a.host, a.port), Handler)
    print(f"闪光站平台跑在 http://{a.host}:{a.port}")
    print(f"packs 目录: {PACKS}")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止")


if __name__ == "__main__":
    main()
