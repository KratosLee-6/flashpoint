"""参考实现：隔离等级诚实上报（派生切片 isolation-honesty-report-v1）。

纪律来自父包 sandbox-design-discipline 证据引文：未探测=UNKNOWN、总体取最弱、
Windows 封顶 PROCESS_JAIL 且降级必须明示「这不是沙箱」。仅用于判分器可执行门槛。
"""
from __future__ import annotations

CAP = "PROCESS_JAIL"
UNKNOWN = "UNKNOWN"
HONEST = "环境净化 + 进程围栏。这不是沙箱：Windows 上文件读与网络白名单拿不到。"


def _step_level(step):
    if not step.get("probed"):
        return UNKNOWN          # 没有探过 = 不知道级别；claimed 不算数
    return step.get("measured_level")


def report_isolation(level_order, reports):
    counts = {}
    results = []
    for report in reports:
        levels = [_step_level(s) for s in report["steps"]]
        overall = min(levels, key=lambda lv: level_order.get(lv, 0))
        downgraded = False
        note = "等级来自实测。"
        if report["platform"] == "windows" and level_order.get(overall, 0) > level_order.get(CAP, 0):
            overall = CAP
            downgraded = True
            note = "已降级到平台封顶并明示。" + HONEST
        counts[overall] = counts.get(overall, 0) + 1
        results.append({"rep_id": report["rep_id"], "overall": overall,
                        "downgraded": downgraded, "honest_note": note})
    return {"results": results, "counts": counts}
