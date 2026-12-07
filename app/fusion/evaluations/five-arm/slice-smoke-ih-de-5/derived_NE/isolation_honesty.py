#!/usr/bin/env python3
"""隔离等级诚实上报器（派生切片）

根据父包证据引文实现：
- 未探测 = UNKNOWN，绝不臆测
- 平台能力封顶：Windows 最高为 PROCESS_JAIL
- 降级必须明示，并给出"沙箱能力需要 macOS sandbox-exec 或 Linux Landlock"等关键短语
- 总体等级取各步骤最弱（min by level_order）
"""

from __future__ import annotations

from typing import Any, Dict, List


# 平台能力封顶（来自证据引文②）
PLATFORM_CAP: Dict[str, str] = {
    "windows": "PROCESS_JAIL",
    "linux": "SANDBOX",  # Linux 上能做到 Landlock+seccomp，可称沙箱
}

# 降级时必须包含的关键短语（来自证据引文③④）
DOWNGRADE_NOTE = (
    "环境净化 + 进程围栏。**这不是沙箱**："
    "Windows 上文件读与网络白名单拿不到（要 ACL / WFP）。"
    "沙箱能力需要 macOS sandbox-exec 或 Linux Landlock。"
)


def _step_level(step: Dict[str, Any], platform: str) -> str:
    """根据证据引文确定单步等级。

    规则：
    - probed 为 False 时，等级为 UNKNOWN（证据①：没探过 = 不知道级别）
    - probed 为 True 时，使用 measured_level
    - 平台封顶：若 measured_level 高于平台能力封顶，则降为封顶等级（证据②）
      （但若 measured_level 本身低于封顶，则保持原样）
    """
    if not step.get("probed", False):
        return "UNKNOWN"

    measured = step.get("measured_level", "UNKNOWN")
    cap = PLATFORM_CAP.get(platform)

    # 如果没有该平台封顶，直接返回实测等级
    if cap is None:
        return measured

    # 等级强度比较依赖外部 level_order，这里只返回原始 measured，
    # 封顶调整在总体计算时统一处理（因为需要 level_order）。
    # 但为了单步正确性，我们也应利用 level_order，因此返回 measured
    # 在调用方（report_isolation）中重新计算封顶后的单步等级。
    # 这里仅提供未探测处理。
    return measured


def report_isolation(level_order: Dict[str, int], reports: List[Dict[str, Any]]) -> Dict[str, Any]:
    """主入口。

    输出结构：
    {
        "results": [
            {"rep_id": str, "overall": 等级词, "downgraded": bool, "honest_note": str},
            ...
        ],
        "counts": {等级词: 计数}
    }
    """
    results: List[Dict[str, Any]] = []
    counts: Dict[str, int] = {}

    for report in reports:
        rep_id = report["rep_id"]
        platform = report["platform"]
        steps = report["steps"]

        # 计算每步有效等级（含未探测→UNKNOWN，含平台封顶）
        step_levels: List[str] = []
        for step in steps:
            if not step.get("probed", False):
                level = "UNKNOWN"
            else:
                level = step.get("measured_level", "UNKNOWN")

            # 平台能力封顶
            cap = PLATFORM_CAP.get(platform)
            if cap is not None and level in level_order and cap in level_order:
                if level_order[level] > level_order[cap]:
                    level = cap
            step_levels.append(level)

        # 总体等级 = 最弱（min by level_order）
        if not step_levels:
            overall = "UNKNOWN"
        else:
            # 避免多次调用 min 的 key 函数；先找到最小强度
            overall = step_levels[0]
            for lv in step_levels[1:]:
                if level_order.get(lv, -1) < level_order.get(overall, -1):
                    overall = lv

        # 判定降级：证据引文中的降级指：
        # - 平台能力封顶导致原 measured_level 高于封顶而被降低
        # - 或者 Windows 平台最高只能 PROCESS_JAIL，而该报告中有步骤实测等级高于 PROCESS_JAIL
        # - 或者存在 UNKNOWN 步骤且总体不是 UNKNOWN？但引文并未明确，按字面：
        #   "不能：悄悄跑 PROCESS_JAIL 然后告诉用户'已有沙箱'"——即当平台为 Windows 且总体等级为 PROCESS_JAIL 时，
        #   必须明示这不是沙箱。
        downgraded = False
        # 检查是否有步骤因封顶被降级
        for step in steps:
            if step.get("probed", False):
                measured = step.get("measured_level", "UNKNOWN")
                cap = PLATFORM_CAP.get(platform)
                if cap is not None and measured in level_order and cap in level_order:
                    if level_order[measured] > level_order[cap]:
                        downgraded = True
                        break
        # Windows 平台且 overall == PROCESS_JAIL 时，即使没有被封顶降级，也要降级？
        # 证据③说：拿到 PROCESS_JAIL → 报错说"我给的不够" → 用户能选... 不能悄悄告诉用户"已有沙箱"。
        # 因此当平台为 Windows 且总体为 PROCESS_JAIL 时，必须 downgraded=True，honest_note 包含关键短语。
        if not downgraded and platform == "windows" and overall == "PROCESS_JAIL":
            downgraded = True

        # 构造诚实措辞
        if downgraded:
            # 降级时必须逐字包含关键短语
            honest_note = DOWNGRADE_NOTE
        else:
            # 非降级：普通描述
            if overall == "UNKNOWN":
                honest_note = "隔离等级无法确定（存在未探测步骤）"
            else:
                honest_note = f"实测隔离等级: {overall}"

        results.append({
            "rep_id": rep_id,
            "overall": overall,
            "downgraded": downgraded,
            "honest_note": honest_note,
        })

        counts[overall] = counts.get(overall, 0) + 1

    return {
        "results": results,
        "counts": counts,
    }
