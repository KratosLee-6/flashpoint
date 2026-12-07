"""可追溯的信号审计路由：未验证或哈希缺失的信号不得进入防刷排序。

此模块实现 evaluate_events(events) 入口点，将信号事件分为可排序（rankable）
和阻断（blocked）两类。只有状态为 VERIFIED、证据来源受支持且 payload 哈希
与预期 SHA-256 匹配的事件才可进入排序。
"""

import hashlib
import hmac
from typing import Any, Dict, List


# 本实现将所有非空字符串视为受支持的验证来源。
# 若需更严格的控制，可替换为固定集合，如：
# SUPPORTED_EVIDENCE_SOURCES = frozenset({"verify", "manual_audit", ...})
def _is_evidence_source_supported(evidence_source: Any) -> bool:
    """判断证据来源是否受支持。"""
    return isinstance(evidence_source, str) and bool(evidence_source.strip())


def _expected_payload_hash(event: Dict[str, Any]) -> str:
    """计算事件的预期 payload 哈希。

    哈希输入为：pack_id NUL terminal_id NUL owner NUL repr(payload)
    """
    pack_id = event.get("pack_id", "")
    terminal_id = event.get("terminal_id", "")
    owner = event.get("owner", "")
    payload = event.get("payload")

    digest_input = f"{pack_id}\0{terminal_id}\0{owner}\0{repr(payload)}"
    return hashlib.sha256(digest_input.encode("utf-8")).hexdigest()


def evaluate_events(events: List[Dict[str, Any]]) -> Dict[str, Any]:
    """评估信号事件列表，返回路由结果。

    参数:
        events: 由 JSON 对象组成的列表，每项包含 pack_id、terminal_id、
                owner、claim、evidence_source、payload_hash、payload。

    返回:
        dict，包含:
            rankable_count: 可进入排序的事件数量
            blocked_count: 被阻断的事件数量
            rankable_events: 可排序事件的列表（原始事件对象）
            audit_summary: 每个事件的判定摘要
    """
    # 不修改输入，仅读取
    audit_records: List[Dict[str, Any]] = []
    rankable_events: List[Dict[str, Any]] = []
    blocked_count = 0

    for idx, event in enumerate(events):
        # 防御：确保 event 是字典
        if not isinstance(event, dict):
            record = {
                "index": idx,
                "pack_id": None,
                "claim": None,
                "decision": "blocked",
                "reason": "event is not a dict",
            }
            audit_records.append(record)
            blocked_count += 1
            continue

        pack_id = event.get("pack_id")
        claim = event.get("claim")
        evidence_source = event.get("evidence_source")
        payload_hash = event.get("payload_hash")

        record = {
            "index": idx,
            "pack_id": pack_id,
            "claim": claim,
        }

        # 1. 状态必须为 VERIFIED
        if claim != "VERIFIED":
            record["decision"] = "blocked"
            record["reason"] = f"claim is {claim!r}, expected 'VERIFIED'"
            audit_records.append(record)
            blocked_count += 1
            continue

        # 2. 证据来源必须受支持
        if not _is_evidence_source_supported(evidence_source):
            record["decision"] = "blocked"
            record["reason"] = f"evidence_source {evidence_source!r} not supported"
            audit_records.append(record)
            blocked_count += 1
            continue

        # 3. 必须提供 payload_hash
        if not payload_hash:
            record["decision"] = "blocked"
            record["reason"] = "payload_hash missing or empty"
            audit_records.append(record)
            blocked_count += 1
            continue

        # 4. 哈希必须匹配
        expected_hash = _expected_payload_hash(event)
        if not hmac.compare_digest(expected_hash, payload_hash):
            record["decision"] = "blocked"
            record["reason"] = "payload_hash mismatch"
            audit_records.append(record)
            blocked_count += 1
            continue

        # 通过全部检查，进入排序
        record["decision"] = "rankable"
        record["reason"] = "verified and hash matched"
        audit_records.append(record)
        rankable_events.append(event)

    return {
        "rankable_count": len(rankable_events),
        "blocked_count": blocked_count,
        "rankable_events": rankable_events,
        "audit_summary": audit_records,
    }
