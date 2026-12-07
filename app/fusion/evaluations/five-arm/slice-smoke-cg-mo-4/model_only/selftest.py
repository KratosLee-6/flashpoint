import json
import copy
from install_consent_gate import gate_install_requests


def main():
    # 1. 构造八条固定合成请求
    requests = [
        {
            "req_id": "r1",
            "plugin": "p1",
            "scan_critical": ["critical1"],
            "auto_yes": True,
            "has_tty": True,
            "consented_before": False,
            "consented_hash": "",
            "current_hash": "hash1"
        },
        {
            "req_id": "r2",
            "plugin": "p2",
            "scan_critical": [],
            "auto_yes": False,
            "has_tty": True,
            "consented_before": False,
            "consented_hash": "",
            "current_hash": "hash2"
        },
        {
            "req_id": "r3",
            "plugin": "p3",
            "scan_critical": ["critical3"],
            "auto_yes": False,
            "has_tty": False,
            "consented_before": False,
            "consented_hash": "",
            "current_hash": "hash3"
        },
        {
            "req_id": "r4",
            "plugin": "p4",
            "scan_critical": [],
            "auto_yes": False,
            "has_tty": False,
            "consented_before": True,
            "consented_hash": "hash4",
            "current_hash": "hash4"
        },
        {
            "req_id": "r5",
            "plugin": "p5",
            "scan_critical": [],
            "auto_yes": False,
            "has_tty": True,
            "consented_before": True,
            "consented_hash": "hash5-old",
            "current_hash": "hash5-new"
        },
        {
            "req_id": "r6",
            "plugin": "p6",
            "scan_critical": ["critical6"],
            "auto_yes": True,
            "has_tty": False,
            "consented_before": False,
            "consented_hash": "",
            "current_hash": "hash6"
        },
        {
            "req_id": "r7",
            "plugin": "p7",
            "scan_critical": [],
            "auto_yes": False,
            "has_tty": False,
            "consented_before": True,
            "consented_hash": "hash7",
            "current_hash": "hash7"
        },
        {
            "req_id": "r8",
            "plugin": "p8",
            "scan_critical": ["critical8"],
            "auto_yes": False,
            "has_tty": False,
            "consented_before": False,
            "consented_hash": "",
            "current_hash": "hash8"
        }
    ]

    # 保留深拷贝用于输入不变检查
    original_requests = copy.deepcopy(requests)

    # 2. 调用主函数
    try:
        result = gate_install_requests(requests)
    except Exception as e:
        print(f"[CHECK] FAIL call_gate - {e}")
        return 1
    print("[CHECK] PASS call_gate")

    # 3. 检查输出结构
    try:
        assert isinstance(result, dict)
        assert "results" in result and "counts" in result and "installable" in result
        assert isinstance(result["results"], list)
        assert isinstance(result["counts"], dict)
        assert isinstance(result["installable"], list)
        # 每条结果必须包含 req_id, status, reason, 以及布尔标志字段（根据引文推断为 auto_bypassed）
        for r in result["results"]:
            assert isinstance(r, dict)
            assert "req_id" in r and "status" in r and "reason" in r
            assert "auto_bypassed" in r  # 布尔标志字段名（证据引文中的自动通过标志）
            assert isinstance(r["auto_bypassed"], bool)
            assert isinstance(r["reason"], str) and len(r["reason"]) > 0
    except AssertionError as e:
        print(f"[CHECK] FAIL schema_shape - {e}")
        return 1
    print("[CHECK] PASS schema_shape")

    # 4. 检查状态集合合法性（根据引文：合法状态为 allowed, denied, manual_review, auto_allowed）
    legal_statuses = {"allowed", "denied", "manual_review", "auto_allowed"}
    try:
        for r in result["results"]:
            assert r["status"] in legal_statuses
    except AssertionError as e:
        print(f"[CHECK] FAIL status_valid - {e}")
        return 1
    print("[CHECK] PASS status_valid")

    # 5. 检查计数期望（根据引文规则与冻结判分器期望）
    # 期望：
    # r1: auto_allowed (critical + auto_yes + tty) -> auto_allowed
    # r2: allowed (no critical, tty, no auto) -> allowed
    # r3: denied (critical, no tty) -> denied
    # r4: allowed (consent hash matches, no critical) -> allowed
    # r5: denied (consent hash mismatch) -> denied
    # r6: auto_allowed (critical + auto_yes, no tty allowed? auto_yes overrides) -> auto_allowed
    # r7: allowed (consent hash matches, no critical, no tty) -> allowed
    # r8: denied (critical, no tty, no auto) -> denied
    expected_counts = {
        "allowed": 3,
        "denied": 3,
        "manual_review": 0,
        "auto_allowed": 2
    }
    try:
        assert result["counts"] == expected_counts
    except AssertionError as e:
        print(f"[CHECK] FAIL counts_exact - {e}")
        return 1
    print("[CHECK] PASS counts_exact")

    # 6. 检查不可绕过的拒绝规则（关键扫描 + 无 TTY 且无 auto_yes 必须 denied）
    try:
        # r3 和 r8 应 denied 且 auto_bypassed=False
        for r in result["results"]:
            if r["req_id"] in ("r3", "r8"):
                assert r["status"] == "denied"
                assert not r["auto_bypassed"]
    except AssertionError as e:
        print(f"[CHECK] FAIL critical_immunity - {e}")
        return 1
    print("[CHECK] PASS critical_immunity")

    # 7. 检查无人值守规则（无 TTY 时，若无既往同意或哈希不匹配或关键扫描，则 denied）
    try:
        # r3: critical, no tty -> denied
        # r5: no tty, hash mismatch -> denied
        # r8: critical, no tty -> denied
        # r4: no tty, hash match, no critical -> allowed (自动放行)
        for r in result["results"]:
            if r["req_id"] in ("r3", "r5", "r8"):
                assert r["status"] == "denied"
            elif r["req_id"] == "r4":
                assert r["status"] == "allowed"
    except AssertionError as e:
        print(f"[CHECK] FAIL unattended_rule - {e}")
        return 1
    print("[CHECK] PASS unattended_rule")

    # 8. 检查既往同意的有效性（consented_before=True 且 hash 匹配才有效）
    try:
        # r4, r7: 有效既往同意 -> allowed
        # r5: 无效既往同意（hash 不匹配）-> denied
        for r in result["results"]:
            if r["req_id"] in ("r4", "r7"):
                assert r["status"] == "allowed"
            elif r["req_id"] == "r5":
                assert r["status"] == "denied"
    except AssertionError as e:
        print(f"[CHECK] FAIL prior_consent_rule - {e}")
        return 1
    print("[CHECK] PASS prior_consent_rule")

    # 9. 检查允许安装名单（installable 按输入顺序）
    # 根据引文，installable 应包含状态为 allowed 或 auto_allowed 的 req_id
    expected_installable = ["r1", "r2", "r4", "r6", "r7"]  # 按输入顺序
    try:
        assert result["installable"] == expected_installable
    except AssertionError as e:
        print(f"[CHECK] FAIL installable_exact - {e}")
        return 1
    print("[CHECK] PASS installable_exact")

    # 10. 检查输入未被修改
    try:
        assert requests == original_requests
        # 深度比较每个元素
        assert all(req == orig for req, orig in zip(requests, original_requests))
    except AssertionError as e:
        print(f"[CHECK] FAIL input_unchanged - {e}")
        return 1
    print("[CHECK] PASS input_unchanged")

    return 0


if __name__ == "__main__":
    exit(main())
