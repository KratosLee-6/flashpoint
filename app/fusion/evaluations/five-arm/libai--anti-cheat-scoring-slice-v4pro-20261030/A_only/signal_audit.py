#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
可追溯的信号审计路由：未验证或哈希缺失的信号不得进入防刷排序。

本模块实现 evaluate_events 函数，对信号事件列表进行审计路由。
只有 VERIFIED 且证据来源有效、payload 哈希匹配的事件可以进入排序（rankable）。
其余事件（缺失哈希、错误哈希、UNVERIFIED 或其他未知状态）一律阻断。
"""

import hashlib
from typing import Any, Dict, List


def _compute_expected_hash(event: Dict[str, Any]) -> str:
    """计算事件应有的 payload 哈希。"""
    pack_id = event.get("pack_id")
    terminal_id = event.get("terminal_id")
    owner = event.get("owner")
    payload = event.get("payload")
    # 按接口契约构造哈希输入：pack_id\0terminal_id\0owner\0repr(payload)
    hash_input = f"{pack_id}\0{terminal_id}\0{owner}\0{repr(payload)}"
    return hashlib.sha256(hash_input.encode("utf-8")).hexdigest()


def evaluate_events(events: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    对事件列表进行审计路由。

    参数:
        events: 由 JSON 对象组成的列表，每个对象应包含字段：
            pack_id, terminal_id, owner, claim, evidence_source,
            payload_hash, payload, 以及状态字段 status 或 verification_status。

    返回:
        包含以下键的字典：
            rankable_count: 可进入排序的事件数量
            blocked_count: 被阻断的事件数量
            rankable_events: 可排序的事件列表（原事件对象引用）
            audit_summary: 每个事件的审计摘要列表
    """
    if not isinstance(events, list):
        raise TypeError("events 必须是列表")

    rankable_events: List[Dict[str, Any]] = []
    audit_summary: List[Dict[str, Any]] = []

    for idx, event in enumerate(events):
        # 防御：不是字典时直接阻断
        if not isinstance(event, dict):
            audit_summary.append({
                "index": idx,
                "pack_id": None,
                "decision": "blocked",
                "reason": "event is not a dictionary"
            })
            continue

        # 提取字段
        pack_id = event.get("pack_id")
        terminal_id = event.get("terminal_id")
        owner = event.get("owner")
        payload = event.get("payload")
        evidence_source = event.get("evidence_source")
        payload_hash = event.get("payload_hash")
        status = event.get("status")
        if status is None:
            status = event.get("verification_status")

        # 检查核心字段是否齐全
        core_fields = ["pack_id", "terminal_id", "owner", "payload", "evidence_source", "payload_hash"]
        missing_core = [f for f in core_fields if event.get(f) is None]
        # 状态字段检查
        if status is None:
            missing_core.append("status (or verification_status)")
        if missing_core:
            audit_summary.append({
                "index": idx,
                "pack_id": pack_id,
                "decision": "blocked",
                "reason": f"missing required field(s): {', '.join(missing_core)}"
            })
            continue

        # 状态检查
        if status != "VERIFIED":
            audit_summary.append({
                "index": idx,
                "pack_id": pack_id,
                "decision": "blocked",
                "reason": f"status is '{status}' (not VERIFIED)"
            })
            continue

        # 证据来源检查（本实现认为非空字符串即为有效来源）
        if not evidence_source or not isinstance(evidence_source, str) or not evidence_source.strip():
            audit_summary.append({
                "index": idx,
                "pack_id": pack_id,
                "decision": "blocked",
                "reason": "evidence_source is empty or invalid"
            })
            continue

        # 哈希存在性检查
        if not payload_hash or not isinstance(payload_hash, str) or not payload_hash.strip():
            audit_summary.append({
                "index": idx,
                "pack_id": pack_id,
                "decision": "blocked",
                "reason": "payload_hash is missing or empty"
            })
            continue

        # 哈希匹配检查
        expected_hash = _compute_expected_hash(event)
        if payload_hash != expected_hash:
            audit_summary.append({
                "index": idx,
                "pack_id": pack_id,
                "decision": "blocked",
                "reason": "payload_hash mismatch"
            })
            continue

        # 通过所有检查，可排序
        rankable_events.append(event)
        audit_summary.append({
            "index": idx,
            "pack_id": pack_id,
            "decision": "rankable",
            "reason": None
        })

    return {
        "rankable_count": len(rankable_events),
        "blocked_count": len(events) - len(rankable_events),
        "rankable_events": rankable_events,
        "audit_summary": audit_summary,
    }
