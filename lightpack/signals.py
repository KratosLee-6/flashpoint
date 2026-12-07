#!/usr/bin/env python3
"""信号分级与防刷 —— 三条零成本规则 + 四档信号。

对应 `05_建设规划/22-信号环防刷设计.md` §4 / §7 / §11（v0.3）。

**为什么先做这一层**：防刷里最有效的两条恰恰不花钱 ——
    ① 作者自装自己的包 → 权重 0
    ② 同一个人的多台终端 → 只算 1 个 distinct
这两条干掉最高频的刷法（T1 作者自刷 / T2 互刷的低级形态），
且**不需要挑战、不需要抽查、不需要信誉分**，零成本、零摩擦。

核心设计准则（贯穿全文）：
    **摩擦只加在「换钱换权」的那一个信号上。**
    点赞 / 收藏 / 评论 / 转发 —— 一律不设任何门槛。
    只有 `安装并跑通` 走分级。

四档（本文件实现前三档；AUDITED 要抽查机制，v0.5 才上）：

    SELF_TEST    作者自己装自己的包        weight 0.0   不能换繁殖权
    SAME_OWNER   同一用户名下另一台终端    weight 0.0   且只算 1 个 distinct
    REPEAT       同一终端重复装同一个包    weight 0.0   只算一次
    UNVERIFIED   上报了但证据不全          weight 0.3   不能换繁殖权
    VERIFIED     证据完整且哈希对得上      weight 0.6   不能换繁殖权
    AUDITED      抽查通过（v0.5）          weight 1.0   ✅ 能换繁殖权

**设计要点：刷能拿到的最好结果只是「排序好看」**（排序是零成本资源），
真钱和繁殖权需要 AUDITED —— 那条路要求攻击者维持真实可运行的机器。
"""
from __future__ import annotations

import hashlib
import json
import threading
import time
from pathlib import Path

# ── 四档信号 ────────────────────────────────────────────────────────────
LEVELS = {
    "SELF_TEST":  {"weight": 0.0, "distinct": False, "can_bred": False,
                   "label": "作者自测（不计分）"},
    "SAME_OWNER": {"weight": 0.0, "distinct": False, "can_bred": False,
                   "label": "同一用户名下其它终端（不计分）"},
    "REPEAT":     {"weight": 0.0, "distinct": False, "can_bred": False,
                   "label": "同一终端重复安装（只算一次）"},
    "UNVERIFIED": {"weight": 0.3, "distinct": True,  "can_bred": False,
                   "label": "未验证（证据不全）"},
    "VERIFIED":   {"weight": 0.6, "distinct": True,  "can_bred": False,
                   "label": "已验证（哈希与时间线通过）"},
    "AUDITED":    {"weight": 1.0, "distinct": True,  "can_bred": True,
                   "label": "已抽查（可换繁殖权）"},
}


# ── 分发物口径（**全库唯一权威**）────────────────────────────────────────
# ⚠️ 2026-09-24 审查实测：这里曾经只有 pack_hashes 一套自己的跳过规则（只跳目录），
#    而 server.pack_files() 另有一套（还跳 .log/.tmp/.DS_Store/.idea…）。
#    于是发布哈希基线里含 .log/.idea 等文件，但它们从不被分发 —— 诚实终端的
#    上报永远缺这几个文件，被判 UNVERIFIED，理由还写着「缺少平台发布的文件」。
#    收敛成一个函数，两边共用，这个接缝才不可能再裂开。
SKIP_DIRS = {"__pycache__", ".git", ".svn", ".idea", ".vscode",
             "node_modules", ".venv", "venv"}
SKIP_EXT = {".pyc", ".pyo", ".pyd", ".log", ".tmp"}
SKIP_NAMES = {".DS_Store", "Thumbs.db"}


def payload_files(pack_dir: Path) -> list[str]:
    """包里**该分发**的文件（相对路径，posix 分隔）。

    server.pack_files()（下载清单）与本文件的 pack_hashes()（发布哈希基线）
    都以它为准 —— 同一个口径，比对才有意义。
    """
    out = []
    for p in sorted(pack_dir.rglob("*")):
        if not p.is_file() or p.name in SKIP_NAMES or p.suffix.lower() in SKIP_EXT:
            continue
        rel = p.relative_to(pack_dir)
        if any(part in SKIP_DIRS for part in rel.parts):
            continue
        out.append(rel.as_posix())
    return out


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for blk in iter(lambda: f.read(65536), b""):
            h.update(blk)
    return "sha256:" + h.hexdigest()


def pack_hashes(pack_dir: Path) -> dict:
    """算出**分发物**的哈希（口径见 payload_files —— 与下载清单一致）。"""
    return {rel: sha256_file(pack_dir / rel) for rel in payload_files(pack_dir)}


# ── 证据校验 ────────────────────────────────────────────────────────────
# ⚠️ 时间门槛的分寸（2026-09-17 实测踩过）：
#   一开始把 verify 下限设成 300ms，结果**画语评测的 verify 只要 257ms**，
#   一个诚实用户直接被降级成 UNVERIFIED。
#   教训：**拍脑袋定的安全门槛，误伤的是正常用户** —— 而误伤的代价是
#   "真实安装被少算"，这比漏掉几个假上报严重得多。
#   所以现在分两档：
#     · 硬下限（20ms）→ 阻断级：快到这个程度不可能真跑过
#     · 软下限（300ms）→ **只是提醒**，不降级，留痕供抽查
#   真正干活的是**哈希比对**（必须真下载过才能对上），时间只是辅助。
HARD_VERIFY_MS = 20
SOFT_VERIFY_MS = 300
MAX_TOTAL_MS = 30 * 60 * 1000


def check_proof(proof: dict, published: dict, *,
                hard_ms: int = HARD_VERIFY_MS,
                soft_ms: int = SOFT_VERIFY_MS) -> dict:
    """校验证据包。返回 {ok, reasons, notes}。

    **ok 只由强证据决定**：哈希对不对得上、下载后有没有被篡改、verify 退没退 0。
    时间只是辅助（进 notes），因为它是弱证据且容易误伤。

    **诚实标注**：这里**证明不了模型被调用过**（设计文档 §2 说清了为什么不可能）。
    能证明的只有三件事：
      ① 终端确实下载了正确的包（哈希对得上）
      ② 终端确实装了它（安装后的哈希与发布版一致）
      ③ 没有明显的结构性问题
    """
    reasons, notes = [], []

    if not isinstance(proof, dict):
        return {"ok": False, "reasons": ["证据包不是对象"], "notes": []}

    # ① 安装后的哈希 vs 平台发布的哈希（**最强的一道**）
    ph = proof.get("pack_hashes") or {}
    if not ph:
        reasons.append("没有 pack_hashes —— 无法确认装的是什么")
    elif not published:
        notes.append("平台没有该版本的哈希记录，跳过比对（首次上报）")
    else:
        missing = [k for k in published if k not in ph]
        mismatch = [k for k, v in published.items() if k in ph and ph[k] != v]
        extra = [k for k in ph if k not in published]
        if mismatch:
            reasons.append(f"文件哈希不符：{mismatch[:5]}")
        if missing:
            reasons.append(f"缺少平台发布的文件：{missing[:5]}")
        if extra:
            notes.append(f"多出未发布的文件（install 生成的正常）：{extra[:5]}")

    # ② downloaded vs installed 是否一致（能抓到"下载后篡改"）
    dh = proof.get("downloaded_hashes") or {}
    if dh and ph:
        changed = [k for k in ph if k in dh and ph[k] != dh[k]]
        if changed:
            reasons.append(f"下载后内容被改动：{changed[:5]}")

    # ③ timeline 结构完整性（**只查结构，不用时间卡人**）
    tl = proof.get("timeline") or []
    if not isinstance(tl, list) or len(tl) < 3:
        reasons.append("timeline 不完整（下载/安装/自检三步都要有）")
    else:
        steps = {t.get("step"): t.get("ms") for t in tl if isinstance(t, dict)}
        for need in ("download", "install", "verify"):
            if need not in steps:
                reasons.append(f"timeline 缺 {need}")
            elif not isinstance(steps[need], (int, float)) or steps[need] < 0:
                reasons.append(f"timeline 的 {need} 耗时非法")
        v = steps.get("verify")
        if isinstance(v, (int, float)):
            if v < hard_ms:
                reasons.append(f"verify 只跑了 {v}ms —— 快到这个程度不可能真跑过")
            elif v < soft_ms:
                notes.append(f"verify 偏快（{v}ms < 软下限 {soft_ms}ms）—— 已留痕，抽查时复核")
            if v > MAX_TOTAL_MS:
                reasons.append("verify 耗时异常长")

    # ④ 自检结论
    # None（字段缺失）放行：兼容旧版 agent —— 它们不带 verify_exit，
    # 不能因为升级平台就把所有历史终端判成 UNVERIFIED（宁可少算，不可误伤）。
    if proof.get("verify_exit") not in (0, "0", None):
        reasons.append(f"verify 退出码 {proof.get('verify_exit')} ≠ 0")

    return {"ok": not reasons, "reasons": reasons, "notes": notes}


# ── 信号簿 ──────────────────────────────────────────────────────────────
# ── 社交信号（点赞 / 收藏 / 评论 / 转发）────────────────────────────
# **它们只影响排序，永远不影响繁殖权和分账。**
# 设计准则（`22-信号环防刷设计.md` §3）：
#     **摩擦只加在「换钱换权」的那一个信号上。**
#     点赞/收藏/评论/转发 —— 一律不需要任何证明。
# 所以它们不走分级、不进证据链，也**绝不能**换繁殖权。
SOCIAL_KINDS = ("like", "save", "comment", "share")
SOCIAL_LABEL = {"like": "点赞", "save": "收藏", "comment": "评论", "share": "转发"}
# 同一个人对同一个包的这几种**只算一次**（防连点刷屏）；评论/转发可以多次
SOCIAL_ONCE = {"like", "save"}


class SignalBook:
    """信号账本。持久化到 JSON（v0.3 够用；数据模型定稿后换 SQLite）。

    ⚠️ 2026-09-24 审查改了两处（模块自述里自己写的教训：「记录一丢 = 安全漏洞」）：
      ① 写盘改**原子替换**（tmp + replace）—— 之前 write_text 半途被杀
         或两个请求同时保存，signals.json 会变半截；
      ② 读盘解析失败**不再静默当空账本** —— 把坏文件改名保留 + 打印告警，
         否则规则②③静默失效且界面一个字不说；
      ③ grade / record_social 加锁 —— 平台是 ThreadingHTTPServer，
         并发上报曾可能互相覆盖（非原子性的另一半）。
    """

    def __init__(self, path: Path):
        self.path = Path(path)
        self.data = {"signals": [], "audits": {}}
        self._lock = threading.Lock()
        self._load()

    def _load(self):
        if self.path.is_file():
            try:
                self.data = json.loads(self.path.read_text(encoding="utf-8"))
            except Exception as e:
                # 坏文件改名留证，从空账本继续（服务得起不来比缺历史更糟），
                # 但必须**喊出来** —— 静默清空等于让防刷规则无声失效。
                kept = self.path.with_suffix(
                    self.path.suffix + f".corrupt-{time.strftime('%Y%m%d-%H%M%S')}")
                try:
                    self.path.rename(kept)
                except Exception:
                    kept = None
                print(f"[!] 信号账本 {self.path} 解析失败（{e!r}）—— "
                      f"{'已把坏文件改名为 ' + str(kept) if kept else '改名失败，原样保留'}，"
                      f"从空账本继续。**历史信号已丢，规则②③对新上报重新起算。**",
                      flush=True)
        self.data.setdefault("signals", [])
        self.data.setdefault("audits", {})
        # 社交信号（点赞/收藏/评论/转发）—— 只影响排序
        self.data.setdefault("social", [])

    def _save(self):
        """原子写：先写临时文件再替换（与 server.save 同一套路）。"""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=2),
                       encoding="utf-8")
        tmp.replace(self.path)

    # ── 三条零成本规则 ──────────────────────────────────────────────
    def grade(self, *, pack_id: str, terminal_id: str,
              terminal_owner: str | None, pack_author: str | None,
              terminal_ids_of_owner: list[str] | None = None,
              proof: dict | None = None, published_hashes: dict | None = None) -> dict:
        """给一次「安装并跑通」上报定级，**并落盘**。

        ⚠️ 落盘必须在**所有**路径上都发生（2026-09-17 实测踩过）：
           早返回的三条零成本规则（SELF_TEST / REPEAT / SAME_OWNER）曾漏掉 _save()，
           于是它们只活在内存里，服务一重启就全丢。
           **这不只是显示问题** —— 规则②③靠读历史信号判断"这台终端装过没有"，
           记录一丢，同一个终端在重启后再装一次就又能算分（安全漏洞）。
           所以现在统一在 grade() 的唯一出口落盘，_decide() 一律不存。
        """
        with self._lock:
            sig = self._decide(
                pack_id=pack_id, terminal_id=terminal_id,
                terminal_owner=terminal_owner, pack_author=pack_author,
                terminal_ids_of_owner=terminal_ids_of_owner,
                proof=proof, published_hashes=published_hashes)
            self._save()
        return sig

    def _decide(self, *, pack_id: str, terminal_id: str,
                terminal_owner: str | None, pack_author: str | None,
                terminal_ids_of_owner: list[str] | None = None,
                proof: dict | None = None, published_hashes: dict | None = None) -> dict:
        """只判定 + 记账，**不落盘**。落盘统一由 grade() 负责。规则顺序即优先级。"""

        ctx = {"owner": terminal_owner, "author": pack_author}

        # 规则 ① 作者自装自己的包 → 0（最高频的刷法，零成本干掉）
        if terminal_owner and pack_author and terminal_owner == pack_author:
            return self._mk(pack_id, terminal_id, "SELF_TEST", proof,
                            note="作者自己的终端装自己的包 —— 只给作者看，不计分", **ctx)

        # 规则 ② 这台终端已经装过这个包 → 只算一次
        # ⚠️ 必须排在规则 ③ **之前**：一台终端重复上报时，
        #    "我自己装过了"是比"同名下别的机器装过了"更准确的原因。
        #    两者权重都是 0，但理由说错了会误导用户和排查。
        dup = [s for s in self.data["signals"]
               if s["pack_id"] == pack_id and s["terminal_id"] == terminal_id]
        if dup:
            return self._mk(pack_id, terminal_id, "REPEAT", proof,
                            note="这台终端已经装过这个包 —— 重复安装不计分", **ctx)

        # 规则 ③ 同一用户名下已有别的终端装过这个包 → 0，且不算 distinct
        if terminal_owner and terminal_ids_of_owner:
            prior = [s for s in self.data["signals"]
                     if s["pack_id"] == pack_id
                     and s["level"] != "SELF_TEST"
                     and s["terminal_id"] in terminal_ids_of_owner
                     and s["terminal_id"] != terminal_id
                     and s["terminal_owner"] == terminal_owner]
            if prior:
                return self._mk(pack_id, terminal_id, "SAME_OWNER", proof,
                                note=f"同一用户名下已有终端装过：{prior[0]['terminal_id']}", **ctx)

        # 证据分级
        if proof:
            chk = check_proof(proof, published_hashes or {})
            lvl = "VERIFIED" if chk["ok"] else "UNVERIFIED"
            sig = self._mk(pack_id, terminal_id, lvl, proof,
                           note="; ".join(chk["reasons"]) or "证据完整", **ctx)
            if chk["notes"]:
                sig["notes"] = chk["notes"]
        else:
            sig = self._mk(pack_id, terminal_id, "UNVERIFIED", None,
                           note="没带证据包（旧版 agent，或上报被截断）", **ctx)

        # 规则 ①③的前提检查：终端没登记 owner 时，那两条规则**根本无法判定**。
        # 2026-09-24 审查实测：不填 owner 的作者自装拿过 VERIFIED + distinct
        #（填了反而 SELF_TEST 0 分）—— 默认路径上防刷是关着的，而且账面上看不出。
        # 处置取向与 §12 坑3 一致：**宁可少算，不可虚高** ——
        # 无法排除「这就是作者自己/同人多机」的信号，不给她计独立终端，
        # 并打上 owner_missing 标记（平台界面据此明示「规则未生效」）。
        if not terminal_owner:
            sig["owner_missing"] = True
            sig["distinct"] = False
            sig["note"] = (sig.get("note") or "") + \
                "；终端没登记机主（owner）—— 无法排除作者自装/同人多机，不计独立"
        return sig

    def _mk(self, pack_id, terminal_id, level, proof, note="",
            owner=None, author=None) -> dict:
        spec = LEVELS[level]
        sig = {
            "pack_id": pack_id,
            "terminal_id": terminal_id,
            # ⚠️ 这两个字段必须真的写进去 —— 规则 ①② 靠它们判断。
            # 2026-09-17：曾经写成 None，导致 SAME_OWNER 规则**静默失效**，
            # 场景测试才抓出来。改这里之前先跑 tests/test_signals.py。
            "terminal_owner": owner,
            "pack_author": author,
            "level": level,
            "weight": spec["weight"],
            "distinct": spec["distinct"],
            "can_bred": spec["can_bred"],
            "label": spec["label"],
            "note": note,
            "at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "ts": int(time.time()),
        }
        if proof and "pack_hashes" in proof:
            sig["hashes_ok"] = level == "VERIFIED"
        self.data["signals"].append(sig)
        return sig

    # ── 社交信号 ────────────────────────────────────────────────────
    def record_social(self, pack_id: str, kind: str, by: str,
                      text: str = "") -> dict:
        """记录一条社交信号（点赞/收藏/评论/转发）。

        **它只影响排序，永远不会影响繁殖权或分账。**
        这是有意的：这些信号最容易刷，所以只让它们影响**零成本资源**（排序/曝光），
        碰不到真钱和繁殖权（见 `22-信号环防刷设计.md` §7）。
        """
        if kind not in SOCIAL_KINDS:
            return {"error": f"未知的信号类型：{kind}（可选 {list(SOCIAL_KINDS)}）"}
        by = (by or "").strip() or "anon"

        with self._lock:
            if kind in SOCIAL_ONCE:
                dup = [s for s in self.data["social"]
                       if s["pack_id"] == pack_id and s["kind"] == kind
                       and s["by"] == by]
                if dup:
                    return {"ok": True, "duplicate": True, "kind": kind,
                            "pack_id": pack_id,
                            "note": f"你{ SOCIAL_LABEL[kind] }过了 —— 同一个人只算一次"}

            rec = {"pack_id": pack_id, "kind": kind, "by": by,
                   "text": (text or "")[:500], "at": time.strftime("%Y-%m-%d %H:%M:%S"),
                   "ts": int(time.time())}
            self.data["social"].append(rec)
            self._save()
        return {"ok": True, "duplicate": False, **{k: rec[k] for k in
                                                   ("pack_id", "kind", "by")},
                "note": f"已记录{ SOCIAL_LABEL[kind] }"}

    def social_stats(self, pack_id: str) -> dict:
        """一个包的社交信号统计。

        ⚠️ **统计「去重人数」，不是次数** —— 这是社交信号最基本的防刷，
        而且零成本：次数连点就能刷，人数不行（至少得有多个不同的来源）。
        """
        ss = [s for s in self.data["social"] if s["pack_id"] == pack_id]
        by_kind = {}
        for k in SOCIAL_KINDS:
            people = {s["by"] for s in ss if s["kind"] == k}
            by_kind[k] = {"people": len(people),
                          "times": len([s for s in ss if s["kind"] == k])}
        return {"pack_id": pack_id, "by_kind": by_kind,
                "people_total": len({s["by"] for s in ss}),
                "records": len(ss)}

    def social_feed(self, pack_id: str, limit: int = 20) -> list[dict]:
        """评论/转发的原文（给界面看）。点赞收藏没有正文。"""
        ss = [s for s in self.data["social"]
              if s["pack_id"] == pack_id and s["kind"] in ("comment", "share")]
        return ss[-limit:]

    # ── 统计 ────────────────────────────────────────────────────────
    def pack_stats(self, pack_id: str) -> dict:
        """一个包的信号统计。**distinct 口径只认 distinct=True 的信号。**"""
        ss = [s for s in self.data["signals"] if s["pack_id"] == pack_id]
        counted = [s for s in ss if s["distinct"]]
        return {
            "pack_id": pack_id,
            "reports": len(ss),
            "distinct_terminals": len({s["terminal_id"] for s in counted}),
            "score": round(sum(s["weight"] for s in counted), 3),
            "can_bred": any(s["can_bred"] for s in ss),
            "by_level": {lv: len([s for s in ss if s["level"] == lv]) for lv in LEVELS},
            "excluded": len([s for s in ss if not s["distinct"]]),
        }

    def leaderboard(self) -> list[dict]:
        packs = sorted({s["pack_id"] for s in self.data["signals"]})
        rows = [self.pack_stats(p) for p in packs]
        rows.sort(key=lambda r: (-r["score"], -r["distinct_terminals"], r["pack_id"]))
        return rows
