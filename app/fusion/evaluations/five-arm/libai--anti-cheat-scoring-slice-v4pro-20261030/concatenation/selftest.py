#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
signal_audit.py 的自检脚本。

调用真实代码路径，使用合成数据验证事件路由门禁。
退出码：全部通过为 0，任一失败为 1。
"""

import copy
import hashlib
import sys
import signal_audit


def _make_event(pack_id="pack-A", terminal_id="term-1", owner="owner-1",
                claim="VERIFIED", evidence_source="terminal_verified",
                payload="hello", payload_hash=None):
    """构造一个事件字典，payload_hash 可选。"""
    event = {
        "pack_id": pack_id,
        "terminal_id": terminal_id,
        "owner": owner,
        "claim": claim,
        "evidence_source": evidence_source,
        "payload": payload,
    }
    if payload_hash is not None:
        event["payload_hash"] = payload_hash
    return event


def _get_supported_source():
    """尝试从 signal_audit 中读取公开的支持来源集合，否则回退到常见值。"""
    if hasattr(signal_audit, "SUPPORTED_EVIDENCE_SOURCES"):
        sources = signal_audit.SUPPORTED_EVIDENCE_SOURCES
        if isinstance(sources, (set, list, tuple)) and sources:
            return next(iter(sources))
    return "terminal_verified"


def check_hash_function():
    """验证 _compute_expected_hash 与 SHA-256 独立计算一致。"""
    event = _make_event(payload_hash=None)  # 不包含 hash
    expected = signal_audit._compute_expected_hash(event)
    raw = event["pack_id"] + '\x00' + event["terminal_id"] + '\x00' + event["owner"] + '\x00' + repr(event["payload"])
    independent = hashlib.sha256(raw.encode('utf-8')).hexdigest()
    if expected != independent:
        return False, "hash_function_matches_sha256", f"expected {independent}, got {expected}"
    return True, "hash_function_matches_sha256", None


def check_four_event_routing():
    """主成功准则：四事件路由结果 rankable=1, blocked=3。"""
    supported_source = _get_supported_source()

    # 正确哈希的 VERIFIED
    good_event = _make_event(evidence_source=supported_source, payload_hash=None)
    good_event["payload_hash"] = signal_audit._compute_expected_hash(good_event)

    # 缺失哈希的 VERIFIED
    missing_event = _make_event(evidence_source=supported_source, payload_hash=None)

    # 错误哈希的 VERIFIED
    bad_event = _make_event(evidence_source=supported_source, payload_hash="deadbeef")

    # 显式 UNVERIFIED（哈希正确也会阻断）
    unverified_event = _make_event(claim="UNVERIFIED", evidence_source=supported_source, payload_hash=None)
    unverified_event["payload_hash"] = signal_audit._compute_expected_hash(unverified_event)

    events = [good_event, missing_event, bad_event, unverified_event]
    result = signal_audit.evaluate_events(events)

    if not isinstance(result, dict):
        return False, "four_event_routing", "result is not a dict"
    required_keys = {"rankable_count", "blocked_count", "rankable_events", "audit_summary"}
    if not required_keys.issubset(result.keys()):
        return False, "four_event_routing", f"missing keys: {required_keys - set(result.keys())}"

    if result["rankable_count"] != 1:
        return False, "four_event_routing", f"rankable_count expected 1, got {result['rankable_count']}"
    if result["blocked_count"] != 3:
        return False, "four_event_routing", f"blocked_count expected 3, got {result['blocked_count']}"
    if len(result["rankable_events"]) != 1:
        return False, "four_event_routing", f"rankable_events length expected 1, got {len(result['rankable_events'])}"
    return True, "four_event_routing", None


def check_input_not_modified():
    """验证 evaluate_events 不修改输入列表。"""
    supported_source = _get_supported_source()
    good_event = _make_event(evidence_source=supported_source, payload_hash=None)
    good_event["payload_hash"] = signal_audit._compute_expected_hash(good_event)
    missing_event = _make_event(evidence_source=supported_source, payload_hash=None)
    bad_event = _make_event(evidence_source=supported_source, payload_hash="deadbeef")
    unverified_event = _make_event(claim="UNVERIFIED", evidence_source=supported_source, payload_hash=None)
    unverified_event["payload_hash"] = signal_audit._compute_expected_hash(unverified_event)
    events = [good_event, missing_event, bad_event, unverified_event]
    events_copy = copy.deepcopy(events)
    signal_audit.evaluate_events(events)
    if events != events_copy:
        return False, "input_not_modified", "input list was modified"
    return True, "input_not_modified", None


def check_unsupported_source_blocked():
    """验证证据来源不受支持时，即使哈希正确也阻断。"""
    # 使用明显不支持的来源
    event = _make_event(evidence_source="not-a-real-source", payload_hash=None)
    event["payload_hash"] = signal_audit._compute_expected_hash(event)
    result = signal_audit.evaluate_events([event])
    if result.get("rankable_count") != 0 or result.get("blocked_count") != 1:
        return False, "unsupported_source_blocked", f"rankable={result.get('rankable_count')}, blocked={result.get('blocked_count')}"
    return True, "unsupported_source_blocked", None


CHECKS = [
    check_hash_function,
    check_four_event_routing,
    check_input_not_modified,
    check_unsupported_source_blocked,
]


def main():
    all_passed = True
    for check_func in CHECKS:
        try:
            ok, name, reason = check_func()
        except Exception as exc:
            ok, name, reason = False, check_func.__name__, str(exc)
        if ok:
            print(f"[CHECK] PASS {name}")
        else:
            print(f"[CHECK] FAIL {name} - {reason}")
            all_passed = False
    sys.exit(0 if all_passed else 1)


if __name__ == "__main__":
    main()
