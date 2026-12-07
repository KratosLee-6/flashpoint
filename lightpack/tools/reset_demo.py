#!/usr/bin/env python3
"""清演示数据 —— 把测试留下的痕迹和真实数据分开。

    python tools/reset_demo.py --dry-run          # 先看它要删什么（默认就是 dry-run）
    python tools/reset_demo.py --apply            # 真删

**为什么需要这个**：开发和测试会在 `data/` 里堆出一大堆东西 ——
60+ 个测试终端、上百条任务、以及**被我测试机刷出来的"24 个真装"**。

最后那条最危险：它不是真实安装，是同一个人的一堆测试终端。
界面上写着"24 个真装"，**这就是在虚报数据** —— 而 KX 的铁律是
「数据一点错误不能犯」。所以测试痕迹必须能一键清掉，而且**默认不清**（先 dry-run）。

分级处理（不是一刀切）：

    --keep-terminals N   保留最近 N 个终端，其余删掉（默认 3）
    --keep-jobs N        保留最近 N 条任务（默认 5）
    --reset-signals      清空信号账本（**默认不做** —— 真做过实盘就别清）
    --reset-consents     清空同意记录（**默认不做**）

所有改动前先备份到 `data/_backup-<时间戳>/`。
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"


def load(name: str, default):
    p = DATA / name
    if p.is_file():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            pass
    return default


def save(name: str, obj) -> None:
    (DATA / name).write_text(json.dumps(obj, ensure_ascii=False, indent=2),
                             encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true",
                    help="真的写盘（不加这个只预览）")
    ap.add_argument("--keep-terminals", type=int, default=3)
    ap.add_argument("--keep-jobs", type=int, default=5)
    ap.add_argument("--reset-signals", action="store_true",
                    help="清空信号账本（测试刷出来的「真装」数都在这里）")
    ap.add_argument("--reset-consents", action="store_true")
    a = ap.parse_args()

    if not DATA.is_dir():
        print(f"✗ 找不到数据目录：{DATA}")
        return 1

    plan: list[tuple[str, str]] = []

    # ── 终端 ────────────────────────────────────────────────────────
    #
    # ⚠️ 坑：terminals.json 里**没有** `online` 字段 —— 它是服务端实时算的
    #     （`server.py` 里 `online = (now - last_seen) < ONLINE_WINDOW`）。
    #     一开始这里读 `t.get("online")` 去判断"别删活着的"，结果永远读到 None，
    #     等于**这个保护从来没生效过** —— 真有终端在线也会被删掉。
    #     所以这里必须自己按 last_seen 算，不能信文件里有没有那个字段。
    # 2026-09-24 审查修：与 server.py 同源 —— 读同一个环境变量、同一个默认值 45s
    #     （之前写死 30 且不读环境变量：平台显示在线的终端会被这里当离线删掉）。
    ONLINE_WINDOW = float(os.environ.get("SHINEHUB_ONLINE_WINDOW", "45"))
    now = time.time()
    terms = load("terminals.json", {})
    if isinstance(terms, dict):
        rows = sorted(terms.values(),
                      key=lambda t: t.get("registered_at", 0), reverse=True)
        live = [t for t in rows
                if (now - t.get("last_seen", 0)) < ONLINE_WINDOW
                and not t.get("retired_at")]
        keep_ids = {t["terminal_id"] for t in live}
        for t in rows:
            if len(keep_ids) >= max(a.keep_terminals, len(live)):
                break
            keep_ids.add(t["terminal_id"])
        drop = [t for t in rows if t["terminal_id"] not in keep_ids]
        for t in drop:
            tag = "已退役" if t.get("retired_at") else \
                  ("长期离线" if (now - t.get("last_seen", 0)) > 3600 else "较旧")
            plan.append(("终端", f"{t.get('name','?')} ({tag})"))
        if a.apply and drop:
            newt = {k: v for k, v in terms.items() if k in keep_ids}
            save("terminals.json", newt)
        n_live = len(live)
        n_term_dropped = len(drop)
        n_term_kept = len(keep_ids)
    else:
        n_live = n_term_dropped = n_term_kept = 0

    # ── 任务 ────────────────────────────────────────────────────────
    jobs = load("jobs.json", {})
    if isinstance(jobs, dict):
        rows = sorted(jobs.values(), key=lambda j: j.get("created_at", 0),
                      reverse=True)
        drop = rows[a.keep_jobs:]
        for j in drop:
            plan.append(("任务", f"{j.get('pack_id','?')} → {j.get('status','?')}"))
        if a.apply and drop:
            keep = {j["job_id"] for j in rows[:a.keep_jobs]}
            save("jobs.json", {k: v for k, v in jobs.items() if k in keep})
        n_job_dropped = len(drop)
        n_job_kept = len(rows) - n_job_dropped
    else:
        n_job_dropped = n_job_kept = 0

    # ── 信号 ────────────────────────────────────────────────────────
    sig = load("signals.json", {"signals": [], "social": []})
    n_sig = len(sig.get("signals", []))
    n_soc = len(sig.get("social", []))
    if a.reset_signals:
        plan.append(("信号", f"清空 {n_sig} 条安装信号 + {n_soc} 条社交信号"))
        if a.apply:
            save("signals.json", {"signals": [], "social": []})

    # ── 同意记录 ────────────────────────────────────────────────────
    cons = DATA / "consents.json"
    if a.reset_consents and cons.is_file():
        plan.append(("同意记录", "清空"))

    # ── 报告 ────────────────────────────────────────────────────────
    print("\n" + "═" * 68)
    print(f"数据目录：{DATA}")
    print("═" * 68)
    print(f"终端：保留 {n_term_kept} 个（其中正在线的 {n_live} 个一律保留），删除 {n_term_dropped} 个")
    print(f"任务：保留 {n_job_kept} 条，删除 {n_job_dropped} 条")
    print(f"在线判定窗口：{ONLINE_WINDOW:.0f} 秒（与 server.py 的 SHINEHUB_ONLINE_WINDOW 同源）")
    if a.reset_signals:
        print(f"信号：**清空** {n_sig} 条安装信号 + {n_soc} 条社交信号")
    else:
        print(f"信号：保留（{n_sig} 条安装信号 + {n_soc} 条社交信号）"
              f" —— 想清掉加 --reset-signals")
    print()

    if plan:
        print(f"将要删除（最多列 40 条，共 {len(plan)} 条）：")
        for kind, desc in plan[:40]:
            print(f"  · [{kind}] {desc}")
        if len(plan) > 40:
            print(f"  … 还有 {len(plan) - 40} 条")
    else:
        print("没有要删的东西。")

    print()
    if not a.apply:
        print("⚠️ 这是预览（dry-run），什么都没改。真要执行：")
        args = ["--apply"]
        if a.reset_signals:
            args.append("--reset-signals")
        if a.reset_consents:
            args.append("--reset-consents")
        print(f"   python tools/reset_demo.py {' '.join(args)}")
        return 0

    # 备份
    stamp = time.strftime("%Y%m%d-%H%M%S")
    bk = DATA / f"_backup-{stamp}"
    bk.mkdir(parents=True, exist_ok=True)
    for name in ("terminals.json", "jobs.json", "signals.json", "consents.json"):
        if (DATA / name).is_file():
            shutil.copy2(DATA / name, bk / name)
    if a.reset_consents and cons.is_file():
        cons.write_text('{"granted": {}}', encoding="utf-8")
    print(f"✅ 已执行。改动前的备份在：{bk}")
    print("   要回滚：把备份目录里的文件拷回 data/ 即可。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
