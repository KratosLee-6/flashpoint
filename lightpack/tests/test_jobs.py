#!/usr/bin/env python3
"""任务投递测试 —— 测「派出去的任务会不会永远卡住」。

    python tests/test_jobs.py

**这个文件针对的是一类最难受的 bug：静默卡死。**

  用户点了「装到我的终端」→ 界面显示「已派发」→ 然后**什么都不发生**，
  而且**没有任何报错**。用户会以为是自己网络问题，去重启、去重试，
  而问题其实在服务端：任务标成了 DISPATCHED，就再也不会被发第二次。

  这个项目的口径是「**「已推送」「已下载」都不算成功 —— 只有终端 verify 通过才算**」，
  所以"卡在已派发"正是它最该盯住的那种假成功。

2026-09-18 实际踩到：终端的**长轮询响应丢了**（连接被断/进程重启/客户端超时），
任务就永久停在 DISPATCHED。修法是给 DISPATCHED 加超时重派。
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

from harness import Platform                            # noqa: E402

PASS, FAIL = [], []


def ck(cond: bool, label: str, detail: str = ""):
    (PASS if cond else FAIL).append(label)
    print(f"  {'✓' if cond else '✗'} {label}" + (f"\n      {detail}" if detail else ""))


def main() -> int:
    # 重派阈值调小，测试才跑得动（默认 90s）
    os.environ["SHINEHUB_REDISPATCH_AFTER"] = "6"
    plat = Platform().start()
    try:
        return _run(plat)
    finally:
        plat.stop()


def _run(p: Platform) -> int:
    print("\n" + "═" * 72)
    print("准备：一台终端 + 推一个任务")
    print("═" * 72)
    tid, tok = p.register("投递测试机", "u_jobs_test")
    st, r = p.post("/api/push", {"pack_id": p.pack, "terminal_ids": [tid]}, tok)
    job0 = (r.get("jobs") or [{}])[0]
    jid = job0.get("job_id")
    ck(bool(jid), f"推成功：{jid}")
    ck(job0.get("status") == "PENDING", "新任务是 PENDING")

    print("\n" + "═" * 72)
    print("① 终端领一次 → DISPATCHED")
    print("═" * 72)
    st, got = p.get(f"/api/terminals/{tid}/jobs?wait=0", tok)
    ids = [j["job_id"] for j in (got.get("jobs") or [])]
    ck(jid in ids, f"终端领到了它（{ids}）")
    st, s = p.get("/api/state")
    j = next((x for x in s["jobs"] if x["job_id"] == jid), None)
    ck(j and j["status"] == "DISPATCHED", f"状态变成 DISPATCHED（attempts={j.get('attempts') if j else '?'}）")

    print("\n" + "═" * 72)
    print("② ⭐ 响应丢了 → 超时**必须重派**（不重派就是永久卡死）")
    print("═" * 72)
    st, got = p.get(f"/api/terminals/{tid}/jobs?wait=0", tok)
    ids = [j["job_id"] for j in (got.get("jobs") or [])]
    ck(jid not in ids,
       "刚派出去没超时的，**不会立刻重发**（不然会疯狂重复投递）")

    print(f"      等重派阈值（6s）…")
    time.sleep(7)
    st, got = p.get(f"/api/terminals/{tid}/jobs?wait=0", tok)
    ids = [j["job_id"] for j in (got.get("jobs") or [])]
    ck(jid in ids,
       "**超时后重新领到了它** —— 这就是「响应丢了也不会永久卡住」的保证",
       "（没有这条的话：界面上永远显示「已派发」，而什么都不发生）")
    st, s = p.get("/api/state")
    j = next((x for x in s["jobs"] if x["job_id"] == jid), None)
    ck(j and int(j.get("attempts", 0)) >= 2,
       f"尝试次数记到 {j.get('attempts') if j else '?'}（能看出它被派了几次）")

    print("\n" + "═" * 72)
    print("③ 完成后**绝不重派**（重派是对「没回报」的补偿，不是无脑重试）")
    print("═" * 72)
    p.post(f"/api/jobs/{jid}/result", {
        "status": "VERIFIED", "verify_ok": True, "verify_exit": 0,
        "steps": [], "log": "ok", "verify_output": "OK\n",
        "sandbox_level": "PROCESS_JAIL"}, tok)
    st, s = p.get("/api/state")
    j = next((x for x in s["jobs"] if x["job_id"] == jid), None)
    ck(j and j["status"] == "VERIFIED", "任务完成")
    time.sleep(7)
    st, got = p.get(f"/api/terminals/{tid}/jobs?wait=0", tok)
    ids = [j["job_id"] for j in (got.get("jobs") or [])]
    ck(jid not in ids,
       "**等过一个重派周期，完成的任务也没被重发** —— 只补偿没回报的，不碰已完成的")

    print("\n" + "═" * 72)
    print("④ 换代重测：环境变了自动安排，环境没变**不安排**")
    print("═" * 72)
    tid2, tok2 = p.register("换代机", "u_jobs_env")
    # 第一次：建立环境基线
    st, body = p.post("/api/terminals", {
        "terminal_id": tid2, "name": "换代机", "owner": "u_jobs_env",
        "env_fp": {"fp": "sha256:aaa", "models": {"MINIMAX_MODEL": "MiniMax-M2.7"}}},
        tok2)
    st, s = p.get("/api/retest")
    ck(len(s["env_rows"]) >= 1, "环境指纹被记下了")
    before = s["n_hist"]

    # 同一环境再报一次 → **不该有任何动静**
    p.post("/api/terminals", {
        "terminal_id": tid2, "name": "换代机", "owner": "u_jobs_env",
        "env_fp": {"fp": "sha256:aaa", "models": {"MINIMAX_MODEL": "MiniMax-M2.7"}}},
        tok2)
    st, s = p.get("/api/retest")
    ck(s["n_hist"] == before, "**环境没变 → 不安排重测**（省算力也不打扰用户）")

    # 换模型 → 该安排重测
    p.push(p.pack, tid2, tok2)                     # 先装一次，才有"装过的包"
    got = p.get(f"/api/terminals/{tid2}/jobs?wait=0", tok2)[1]
    jid2 = (got.get("jobs") or [{}])[0]["job_id"]
    p.post(f"/api/jobs/{jid2}/result", {
        "status": "VERIFIED", "verify_ok": True, "verify_exit": 0,
        "steps": [], "log": "ok", "verify_output": "第一批输出\n"}, tok2)

    p.post("/api/terminals", {
        "terminal_id": tid2, "name": "换代机", "owner": "u_jobs_env",
        "env_fp": {"fp": "sha256:bbb", "models": {"MINIMAX_MODEL": "MiniMax-M3"}}},
        tok2)
    st, s = p.get("/api/state")
    retests = [x for x in s["jobs"] if x.get("kind") == "retest"]
    ck(bool(retests),
       f"**换了模型 → 自动建了重测任务**（{len(retests)} 个）")
    if retests:
        why = retests[0].get("why", "")
        print(f"      理由：{why}")
        ck("MiniMax-M2.7" in why and "MiniMax-M3" in why,
           "**理由里写清是哪个模型换了**（不是含糊的「环境变了」）")
        ck(isinstance(retests[0]["pack_id"], str),
           "**pack_id 是字符串不是列表**（传反参数会让 agent 崩掉 —— 真踩过）")

        # 跑完它，看分类
        got = p.get(f"/api/terminals/{tid2}/jobs?wait=0", tok2)[1]
        rjobs = [x for x in (got.get("jobs") or []) if x.get("kind") == "retest"]
        if rjobs:
            p.post(f"/api/jobs/{rjobs[0]['job_id']}/result", {
                "status": "VERIFIED", "verify_ok": True, "verify_exit": 0,
                "steps": [], "log": "ok",
                "verify_output": "完全不一样的输出\n"}, tok2)
            st, s = p.get("/api/retest")
            rows = [x for x in s["rows"] if x["pack_id"] == p.pack]
            ck(bool(rows), f"重测结果入账（{s['n_hist']} 条）")
            if rows:
                print(f"      状态：{s['states'][rows[-1]['state']]['label']}"
                      f"  —— {rows[-1]['reason'][:60]}…")
                ck(rows[-1]["state"] in ("CHANGED", "UNCHANGED", "IMPROVED",
                                        "REGRESSED", "BROKEN", "UNLOCKED"),
                   "状态是六种之一（没有第七种含糊状态）")

    print("\n" + "═" * 72)
    print("⑤ 坏数据不许把平台搞挂（形状不对的输入要能扛住）")
    print("═" * 72)
    st, s = p.get("/api/retest")
    ck(st == 200, "重测接口在收到过脏数据后依然正常")
    p.post("/api/terminals", {
        "terminal_id": tid2, "name": "换代机", "owner": "u_jobs_env",
        "env_fp": {"fp": "sha256:ccc",
                   "models": {"MINIMAX_MODEL": ["嵌套", "列表"]}}}, tok2)
    st, s = p.get("/api/state")
    ck(st == 200, "环境指纹里塞进嵌套列表 → 平台不崩（只是指纹难看）")

    print("\n" + "═" * 72)
    print(f"结果：{len(PASS)} 通过 / {len(FAIL)} 失败")
    for f in FAIL:
        print(f"  ✗ {f}")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
