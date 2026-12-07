#!/usr/bin/env python3
"""2026-09-24 双轴审查修复的回归测试 —— 每条对应审查报告里的一个编号。

    python tests/test_gate_regressions.py

背景：07_代码审查/2026-09-24-spec轴.md 与 -standards轴.md 共发现 P0×4 / P1×9。
本文件给已修复的每条一个「攻击/误伤场景」级断言 —— 单测证明代码按写的跑，
场景测试证明**攻击真的失败了**（22 §12 坑1 的口径）。

对应关系（编号沿用审查报告）：
  Std P0-1  scanner 并发串台 → ①
  Std P0-2  分发物两套口径 → ②
  Std P0-3  ~ 路径归一化 → ③
  Spec P0-1 owner 空反刷失效 → ④
  Spec P1-3 闸门 fail-closed → ⑤
  Spec P1-2 / P2-1 排序可验算 + 缺省权重封顶 → ⑥
  Spec P2-3 STILL_FAILING → ⑦
  Std P1-1  负面板降级 → ⑧
  Std P1-2  consents=None 默认拒绝 → ⑨
  Spec P1-1  沙箱降级检测 → ⑩
  Std P1-4  账本损坏不再静默 → ⑪
"""
from __future__ import annotations

import os
import sys
import tempfile
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "scan"))

# import server 前先隔离数据目录（server 在模块级就建 SignalBook）
_TMPDATA = Path(tempfile.mkdtemp(prefix="gate-regress-"))
os.environ["SHINEHUB_DATA"] = str(_TMPDATA)

PASS, FAIL = [], []


def ck(cond: bool, label: str):
    (PASS if cond else FAIL).append(label)
    print(f"  {'✓' if cond else '✗'} {label}")


def mkpack(td: Path, files: dict[str, str]) -> Path:
    d = td / "pk"
    for rel, txt in files.items():
        p = d / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(txt, encoding="utf-8")
    return d


def proof_of(hashes: dict, verify_ms=500) -> dict:
    return {"pack_hashes": dict(hashes), "downloaded_hashes": dict(hashes),
            "timeline": [{"step": "download", "ms": 100},
                         {"step": "install", "ms": 100},
                         {"step": "verify", "ms": verify_ms}],
            "verify_exit": 0}


def main() -> int:
    td = Path(tempfile.mkdtemp(prefix="gate-fixtures-"))

    # ── ① Std P0-1：并发扫描不得互相污染 ───────────────────────────
    print("① 并发扫描隔离（Std P0-1）")
    import scanner as SC
    evil = HERE / "scan" / "testdata" / "evil-skill"
    base_v, base_b = (lambda r: (r["verdict"], r["blocking_count"]))(
        SC.scan(evil, run_external=False))
    ck(base_v == "BLOCK" and base_b > 0, f"串行基线：BLOCK / {base_b} 阻断项")

    results = []

    def hammer():
        for _ in range(6):
            SC.scan(evil, run_external=False)

    for _ in range(3):
        th = threading.Thread(target=hammer)
        th.start()
        r = SC.scan(evil, run_external=False)
        th.join()
        results.append((r["verdict"], r["blocking_count"]))
    ck(all(v == base_v and b == base_b for v, b in results),
       f"并发期间 3 次结论与串行一致（{results}）")

    # ── ② Std P0-2：发布基线 == 分发物，诚实上报不再被降级 ──────────
    print("② 分发物口径收敛（Std P0-2）")
    import signals as S
    import server as SV
    d = mkpack(td, {"SKILL.md": "x", "run.py": "x", "sub/real.txt": "x",
                    "run.log": "x", "notes.tmp": "x", ".DS_Store": "x",
                    ".idea/workspace.xml": "x", "sub/__pycache__/x.pyc": "x"})
    ck(SV.pack_files(d) == S.payload_files(d), "server.pack_files 与 signals.payload_files 同口径")
    ck(set(S.pack_hashes(d)) == set(S.payload_files(d)),
       f"发布基线只含分发物：{sorted(S.pack_hashes(d))}")
    published = S.pack_hashes(d)
    honest = {rel: published[rel] for rel in S.payload_files(d)}
    chk = S.check_proof(proof_of(honest), published)
    ck(chk["ok"], f"诚实上报（只有分发物）判 ok=True（reasons={chk['reasons']}）")

    # ── ③ Std P0-3：规范写法 ~/… 的声明不再误拦 ────────────────────
    print("③ ~ 路径归一化（Std P0-3）")
    import permissions as PC
    clean = mkpack(td / "a", {
        "run.py": "from pathlib import Path\n"
                  "img = Path.home() / \"Pictures\" / \"a.txt\"\n"
                  "data = img.read_text(encoding='utf-8')\n"})
    man = {"permissions": {"fs:read": ["~/Pictures/**"], "fs:write": [],
                           "net:out": [], "exec": [], "env": [], "listen": []}}
    fs, _ = PC.check(clean, man)
    ck(not [f for f in fs if f["check"] == "permission-violation"],
       "声明 ~/Pictures/** + 读 Path.home()/Pictures —— 不判越界")
    ck(not [f for f in fs if f["check"] == "permission-overbroad"],
       "同一份声明不再同时被判「声明过宽」（自相矛盾消除）")
    # 反向：越界就是越界（归一化不许放水）
    outside = mkpack(td / "b", {
        "run.py": "from pathlib import Path\n"
                  "img = Path.home() / \"Documents\" / \"a.txt\"\n"
                  "data = img.read_text(encoding='utf-8')\n"})
    fs2, _ = PC.check(outside, man)
    ck(bool([f for f in fs2 if f["check"] == "permission-violation"]),
       "读 ~/Documents（声明外）仍判越界 —— 归一化没有放水")

    # ── ④ Spec P0-1：owner 缺失不再拿到独立终端计数 ─────────────────
    print("④ owner 缺失的反刷处置（Spec P0-1）")
    book = S.SignalBook(_TMPDATA / "sig4.json")
    sig = book.grade(pack_id="p", terminal_id="t1",
                     terminal_owner=None, pack_author="alice",
                     proof=proof_of({"a": "sha256:x"}), published_hashes={"a": "sha256:x"})
    ck(sig.get("owner_missing") is True, "owner 缺失 → 打 owner_missing 标记")
    ck(sig["distinct"] is False, "owner 缺失 → 不计独立终端（宁可少算不可虚高）")
    sig2 = book.grade(pack_id="p", terminal_id="t2",
                      terminal_owner="bob", pack_author="alice",
                      proof=proof_of({"a": "sha256:x"}), published_hashes={"a": "sha256:x"})
    ck(sig2.get("owner_missing") is None and sig2["distinct"] is True,
       "登记了 owner 的正常上报不受影响")

    # ── ⑤ Spec P1-3：扫描器缺席时闸门 fail-closed ──────────────────
    print("⑤ 闸门 fail-closed（Spec P1-3）")
    saved = SV.secscan
    try:
        SV.secscan = None
        why = SV.gate_check("huayu-eval")
        ck(isinstance(why, str) and why, f"扫描器缺席 → 拒绝（{why[:30]}…）")
    finally:
        SV.secscan = saved
    ck(SV.gate_check("no-such-pack-scan") is not None, "未过检的包仍被拒绝")

    # ── ⑥ Spec P1-2 / P2-1：why 能验算 + 缺省权重封顶 40% ───────────
    print("⑥ 排序可解释性（Spec P1-2 / P2-1）")
    import ranking as RK
    row = {"pack_id": "x", "verified": 10, "like": 1000, "save": 1,
           "comment": 0, "share": 0, "latest_ts": time.time()}
    ranked = RK.rank([row], RK.DEFAULT_WEIGHTS)[0]
    why = ranked["why"]
    # 验算：真装项 = 个数 × 权重；其余项（社交边际值 + 新鲜度）都带 "+" 前缀
    import re as _re
    m_v = _re.search(r"(\d+) 个真装 × ([\d.]+)", why)
    lhs = float(m_v.group(1)) * float(m_v.group(2)) if m_v else 0.0
    lhs += sum(float(m) for m in _re.findall(r"\+([\d.]+)", why))
    ck(abs(lhs - ranked["score"]) < 0.05,
       f"why 字面可验算（{lhs:.2f} ≈ {ranked['score']}）—— {why}")
    social = sum(RK.DEFAULT_WEIGHTS[k] for k in ("like", "save", "comment", "share"))
    ck(social <= RK.SOCIAL_SHARE_CAP * RK.DEFAULT_WEIGHTS["verified"] + 1e-9,
       f"缺省权重社交合计 {social:.2f} ≤ 40% × 真装（封顶不再被缺省集绕过）")

    # ── ⑦ Spec P2-3：两次都没跑通单列 STILL_FAILING ────────────────
    print("⑦ STILL_FAILING 状态（Spec P2-3）")
    import retest as RT
    bad = {"ok": False, "exit": 1, "output_fp": "sha256:aaa", "score": None}
    state, reason = RT.classify(bad, dict(bad))
    ck(state == "STILL_FAILING", f"两次都没跑通 → {state}（不再混进 UNCHANGED）")
    ck("STILL_FAILING" in RT.STATES and "STILL_FAILING" in RT.REPORT_ORDER,
       "状态表与报告排序都登记了 STILL_FAILING")
    head = RT.report([{"pack_id": "a", "state": "STILL_FAILING"}])["headline"]
    ck("一直没跑通" in head, f"headline 把坏件说清楚（{head}）")

    # ── ⑧ Std P1-1：有解析不出的读取时负面板不给全量保证 ───────────
    print("⑧ 负面板降级（Std P1-1）")
    import consent as CT
    man2 = {"name": "t", "pack_id": "t", "permissions": {
        "fs:read": ["$INSTALL_DIR/**"], "fs:write": [], "net:out": [],
        "exec": [], "env": [], "listen": []}}
    text = CT.describe(man2, violations=[], checked=True,
                       unresolved=[{"cap": "fs:read", "file": "run.py", "line": 3,
                                    "soft": False, "value": "(参数)"}])
    ck("无法排除" in text and "不会读你声明范围之外的任何文件" not in text,
       "有非 soft 解析不出 → 文件读取断言降级为「无法排除」")
    ck("不会读 SSH 密钥" not in text, "凭据断言同步降级（不再给假安心）")
    text2 = CT.describe(man2, violations=[], checked=True, unresolved=[])
    ck("不会读你声明范围之外的任何文件" in text2,
       "没有 unresolved → 负面板照常给保证（不误伤干净包）")

    # ── ⑨ Std P1-2：consents=None 默认拒绝 ──────────────────────────
    print("⑨ consents=None 默认拒绝（Std P1-2）")
    import agent as AG
    out = AG.install_job("http://127.0.0.1:1", td, {"pack_id": "p"}, {},
                         consents=None)
    ck(out.get("refused") == "no-consent" and out["verify_ok"] is False,
       "没给同意账本 → 拒绝安装（不再默认跳过防线③）")

    # ── ⑩ Spec P1-1：沙箱降级写进重测理由 ──────────────────────────
    print("⑩ 沙箱降级检测（Spec P1-1）")
    job = {"terminal_id": "tt", "pack_id": "pp", "job_id": "jj"}
    before_snap = {"ok": True, "output_fp": "sha256:x", "score": None,
                   "sandbox_level": "PROCESS_JAIL"}
    SV._snaps = lambda: {"tt": {"pp": before_snap}}        # 塞进上次快照
    saved_save = SV.save
    saved_load = SV.load
    try:
        SV.save = lambda name, obj: None
        SV.load = lambda name, default: ({"tt": {"pp": before_snap}}
                                         if name == "snaps" else default)
        res = SV.record_retest(job, {"verify_ok": True, "verify_output": "same",
                                     "verify_exit": 0,
                                     "sandbox_level": "ENV_ONLY"})
        _state, why = res or ("?", "")
        ck("降到" in why or "降" in why,
           f"沙箱 PROCESS_JAIL→ENV_ONLY 写进理由（{why[-40:]}）")
    finally:
        SV.save = saved_save
        SV.load = saved_load

    # ── ⑪ Std P1-4：账本损坏不再静默清空 ───────────────────────────
    print("⑪ 账本损坏告警（Std P1-4）")
    badfile = _TMPDATA / "sig11.json"
    badfile.write_text("{ 半截 JSON", encoding="utf-8")
    book2 = S.SignalBook(badfile)
    ck(book2.data["signals"] == [], "坏账本从空继续（服务起得来）")
    ck(list(_TMPDATA.glob("sig11.json.corrupt-*")),
       "坏文件改名留证（不是无声消失）")

    print("\n" + "═" * 70)
    print(f"结果：{len(PASS)} 通过 / {len(FAIL)} 失败")
    if FAIL:
        for f in FAIL:
            print(f"  ✗ {f}")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
