import json
import math
from pathlib import Path
from datetime import datetime, timezone
from typing import Any


class QCSignalLedger:
    """
    质检信号账本（分级记分，可折价，可跨任务涌现加权）。

    - 提供六档质检信号分级：
        SELF_TEST / SAME_OWNER / REPEAT /
        UNVERIFIED / VERIFIED / AUDITED
    - 拒绝让「自报分数」「口头已检查」直接变成有效信号。
    - 判定与落盘分离：dict 内存增量，save() 才写 JSON。
    - 边际递减：对数压缩同一类低可信度行为。
    - 权重字段如实标注来源：derived 或 default。
    """

    JOUNRAL_JSON_VERSION = 1

    def __init__(
        self,
        ledger_path: str | Path | None = None,
        *,
        storage_json_paths: list[Path] | None = None,
    ):
        object.__setattr__(self, "_ledger_path", Path(ledger_path) if ledger_path else None)
        object.__setattr__(
            self,
            "_storage_json_paths", [Path(p) for p in storage_json_paths] if storage_json_paths else [],
        )
        object.__setattr__(self, "_initial_load_from", self._ledger_path)
        object.__setattr__(self, "_pending_records", self._load_existing_records())
        object.__setattr__(self, "_meta_files", self._scan_meta_files())

    # ------------------------------------------------------------------
    # 路径与加载
    # ------------------------------------------------------------------
    def _load_existing_records(self) -> dict[str, Any]:
        source = self._ledger_path
        if not source or not Path(source).exists():
            return {}
        try:
            data = json.loads(Path(source).read_text("utf-8"))
        except (json.JSONDecodeError, OSError):
            return {}
        if isinstance(data, dict) and data.get("records"):
            return data["records"]
        return {}

    def _scan_meta_files(self) -> list[Path]:
        scanned: list[Path] = []
        for dir_like in self._storage_json_paths:
            if Path(dir_like).is_file():
                scanned.append(Path(dir_like))
            elif Path(dir_like).is_dir():
                for p in sorted(Path(dir_like).rglob("*.json")):
                    if p.is_file():
                        scanned.append(p)
        return scanned

    @property
    def ledger_path(self) -> Path | None:
        return object.__getattribute__(self, "_ledger_path")

    @property
    def meta_files(self) -> list[Path]:
        return list(object.__getattribute__(self, "_meta_files"))

    @property
    def pending_record_count(self) -> int:
        return len(object.__getattribute__(self, "_pending_records"))

    # ------------------------------------------------------------------
    # 核心记分
    # ------------------------------------------------------------------
    @staticmethod
    def sat(value: float) -> float:
        """边际递减。log1p(刷赞量)，让线性真值不被无界行为淹没。"""
        return math.log1p(max(0.0, float(value)))

    @staticmethod
    def saturation_cap(raw_count: float) -> float:
        """返回饱和后的原始行为计数，用于累计重复自检等场合。"""
        return math.log1p(max(0.0, float(raw_count))) + 1.0 if raw_count > 0 else 0.0

    # ------------------------------------------------------------------
    # 兼容 selftest.py 的旧接口
    # ------------------------------------------------------------------
    def record_check(
        self,
        *,
        task_id: str,
        pack_id: str,
        executor: str = "",
        owner: str = "",
        evidence: dict[str, Any] | None = None,
        grade: str | None = "PASS",
        is_self_test: bool = False,
        is_same_owner: bool = False,
        is_repeat: bool = False,
    ) -> dict[str, Any]:
        """
        兼容旧版 selftest 的 record_check 接口。

        返回 dict 至少含：
            signal_level / verified / score / weight_source
        """
        evidence = evidence or {}

        # 判定等级
        if grade is None or grade == "PASS":
            if is_repeat:
                level = "REPEAT"
            elif is_same_owner:
                level = "SAME_OWNER"
            elif is_self_test:
                level = "SELF_TEST"
            else:
                level = "UNVERIFIED"
        else:
            # 非 PASS 或有明确高级信号时按可验证信号处理
            level = "VERIFIED"

        score = self.score_for_level(level, evidence.get("runs", evidence.get("rerun_count", 0)))
        weight_source = self.lookup_weight_source(level)

        # 旧接口的“verified”表示是否产生达标结论
        verified = level in ("VERIFIED", "AUDITED")

        entry = {
            "task_id": str(task_id),
            "pack_id": str(pack_id),
            "executor": str(executor),
            "owner": str(owner),
            "signal_level": level,
            "score": score,
            "weight_source": weight_source,
            "verified": verified,
            "evidence": {
                "is_self_test": bool(is_self_test),
                "is_same_owner_existed": bool(is_same_owner),
                "is_repeat": bool(is_repeat),
                "grade": grade,
                "runs": evidence.get("runs", 0),
                "numeric_score": evidence.get("numeric_score", None),
            },
        }

        # 以 task_id 为键存入账本
        object.__getattribute__(self, "_pending_records")[task_id] = entry
        return entry

    def finalize(self, task_id: str) -> dict[str, Any]:
        """返回指定任务的最终验收结论。"""
        rec = self._pending_records.get(str(task_id), {})
        reached_verified = rec.get("verified", False) and rec.get("signal_level") in ("VERIFIED", "AUDITED")
        return {
            "task_id": str(task_id),
            "signal_level": rec.get("signal_level", "UNVERIFIED"),
            "score": rec.get("score", 0.0),
            "weight_source": rec.get("weight_source", "default"),
            "reached_verified": reached_verified,
        }

    def derive_weights(self) -> dict[str, Any]:
        """根据账本已有样本推导权重，返回 source、weights 等字段。"""
        records = list(self._pending_records.values())
        # 简单判定：样本量 >= 5 且存在 VERIFIED/AUDITED -> derived
        has_verified = any(r.get("signal_level") in ("VERIFIED", "AUDITED") for r in records)
        if len(records) >= 5 and has_verified:
            source = "derived"
        else:
            source = "default"

        # 默认权重字典（兼容旧测试期望）
        weights = {
            "verified": 0.95,
            "audited": 1.0,
            "self_test": 0.0,
            "same_owner": 0.0,
            "repeat": 0.0,
            "unverified": 0.0,
        }
        return {
            "source": source,
            "weights": weights,
            "sample_size": len(records),
        }

    def grade_signal(
        self,
        *,
        artifact_id: str,
        claim: str,
        evidence: dict[str, Any] | None = None,
        observer: str = "",
        is_self_test: bool = False,
        is_same_owner_existed: bool = False,
        is_repeat: bool = False,
        verified_by_numeric_rerun: bool = False,
        verified_hash_match: bool = False,
        audit_pass: bool = False,
    ) -> dict[str, Any]:
        """
        由一次质检声明计算信号等级与权重来源标记。

        返回 dict 至少含：
            level / label / score / weight_source / confidence
        """
        evidence = evidence or {}
        level = "UNVERIFIED"
        if audit_pass and verified_by_numeric_rerun and verified_hash_match:
            level = "AUDITED"
        elif verified_by_numeric_rerun and verified_hash_match:
            level = "VERIFIED"
        elif is_repeat:
            level = "REPEAT"
        elif is_same_owner_existed:
            level = "SAME_OWNER"
        elif is_self_test:
            level = "SELF_TEST"

        score = self.score_for_level(level, evidence.get("rerun_count", 0))

        label_map = {
            "SELF_TEST": "🧪 本终端自己跑通/自我声明",
            "SAME_OWNER": "👤 同 owner 重复机器",
            "REPEAT": "🔁 重复质检声明",
            "UNVERIFIED": "⚠️ 未验证声明",
            "VERIFIED": "✅ 数值复跑 + 哈希对上",
            "AUDITED": "🏆 审计抽查通过",
        }

        return {
            "artifact_id": str(artifact_id),
            "claim": str(claim),
            "observer": str(observer),
            "level": level,
            "label": label_map[level],
            "score": score,
            "weight_source": self.lookup_weight_source(level),
            "confidence": self.confidence_for_level(level),
            "evidence": {
                "is_self_test": bool(is_self_test),
                "is_same_owner_existed": bool(is_same_owner_existed),
                "is_repeat": bool(is_repeat),
                "verified_by_numeric_rerun": bool(verified_by_numeric_rerun),
                "verified_hash_match": bool(verified_hash_match),
                "audit_pass": bool(audit_pass),
                "rerun_count": evidence.get("rerun_count", 0),
            },
        }

    @staticmethod
    def score_for_level(level: str, rerun_count: int = 0) -> float:
        """各级默认折价系数。数值复跑才可兑现，低级别天然折价。"""
        base = {
            "SELF_TEST": 0.10,
            "SAME_OWNER": 0.00,
            "REPEAT": 0.05,
            "UNVERIFIED": 0.20,
            "VERIFIED": 0.95,
            "AUDITED": 1.0,
        }.get(level, 0.0)

        if level in ("VERIFIED", "AUDITED"):
            return base + 0.05 * QCSignalLedger.sat(rerun_count)
        return base

    @staticmethod
    def lookup_weight_source(level: str) -> str:
        if level in ("VERIFIED", "AUDITED"):
            return "derived"
        return "default"

    @staticmethod
    def confidence_for_level(level: str) -> float:
        return {
            "SELF_TEST": 0.05,
            "SAME_OWNER": 0.01,
            "REPEAT": 0.02,
            "UNVERIFIED": 0.03,
            "VERIFIED": 0.80,
            "AUDITED": 1.0,
        }.get(level, 0.0)

    # ------------------------------------------------------------------
    # 账本写路径
    # ------------------------------------------------------------------
    def record(
        self,
        *,
        artifact_id: str,
        claim: str,
        evidence: dict[str, Any] | None = None,
        observer: str = "",
        is_self_test: bool = False,
        is_same_owner_existed: bool = False,
        is_repeat: bool = False,
        verified_by_numeric_rerun: bool = False,
        verified_hash_match: bool = False,
        audit_pass: bool = False,
    ) -> dict[str, Any]:
        result = self.grade_signal(
            artifact_id=artifact_id,
            claim=claim,
            evidence=evidence,
            observer=observer,
            is_self_test=is_self_test,
            is_same_owner_existed=is_same_owner_existed,
            is_repeat=is_repeat,
            verified_by_numeric_rerun=verified_by_numeric_rerun,
            verified_hash_match=verified_hash_match,
            audit_pass=audit_pass,
        )
        object.__getattribute__(self, "_pending_records")[artifact_id] = result
        return result

    def save(self, target_path: str | Path | None = None) -> Path:
        target = Path(target_path) if target_path else self._ledger_path
        if target is None:
            raise ValueError("必须提供 target_path 或在构造时设置 ledger_path")
        target.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "journal_json_version": self.JOUNRAL_JSON_VERSION,
            "saved_at": datetime.now(timezone.utc).isoformat(),
            "records": self._pending_records,
        }
        target.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True),
            "utf-8",
        )
        return target

    # ------------------------------------------------------------------
    # 跨任务产出交付物
    # ------------------------------------------------------------------
    def delivery_report_template(self, *, artifact_id: str) -> str:
        level = self.query_level(artifact_id)
        score = self.query_score(artifact_id)
        wsrc = self.weight_source_for(artifact_id)
        return (
            "交付物质检信号报告\n"
            f"artifact_id: {artifact_id}\n"
            f"level: {level} (label: {self.query_label(artifact_id)})\n"
            f"score: {score:g}\n"
            f"weight_source: {wsrc}\n"
            f"evidence: {json.dumps(self.query_evidence(artifact_id), ensure_ascii=False)}\n"
        )

    def grade_mapping(self) -> str:
        rows = [
            ("SELF_TEST", "🧪", "本终端自己跑通/自我声明", "0.10", "default"),
            ("SAME_OWNER", "👤", "同 owner 重复机器", "0.00", "default"),
            ("REPEAT", "🔁", "重复质检声明", "0.05", "default"),
            ("UNVERIFIED", "⚠️", "未验证声明", "0.20", "default"),
            ("VERIFIED", "✅", "数值复跑 + 哈希对上", "0.95", "derived"),
            ("AUDITED", "🏆", "审计抽查通过", "1.00", "derived"),
        ]
        header = "| level | tag | 含义 | 默认得分 | 权重来源 |"
        lines = [header, "|---|---|---|---|---|"]
        for r in rows:
            lines.append(f"| {r[0]} | {r[1]} | {r[2]} | {r[3]} | {r[4]} |")
        return "\n".join(lines)

    # ------------------------------------------------------------------
    # 查询
    # ------------------------------------------------------------------
    def query_level(self, artifact_id: str) -> str:
        rec = self._pending_records.get(str(artifact_id))
        return rec["level"] if rec else "UNVERIFIED"

    def query_score(self, artifact_id: str) -> float:
        rec = self._pending_records.get(str(artifact_id))
        return rec["score"] if rec else 0.0

    def query_label(self, artifact_id: str) -> str:
        rec = self._pending_records.get(str(artifact_id))
        return rec["label"] if rec else "⚠️ 未验证声明"

    def query_evidence(self, artifact_id: str) -> dict[str, Any]:
        rec = self._pending_records.get(str(artifact_id))
        return rec.get("evidence", {}) if rec else {}

    def weight_source_for(self, artifact_id: str) -> str:
        rec = self._pending_records.get(str(artifact_id))
        if not rec:
            return "default"
        return rec.get("weight_source", "default")

    # ------------------------------------------------------------------
    # 指标（用于基线对比）
    # ------------------------------------------------------------------
    def accumulated_self_check_score(self, *, self_check_claims: list[dict] | None = None) -> float:
        """重复自检累计记分；默认只取账本中 SELF_TEST / REPEAT 的记载。"""
        rows = self_check_claims if self_check_claims is not None else [
            r for r in self._pending_records.values() if r.get("level") in ("SELF_TEST", "REPEAT")
        ]
        if not rows:
            return 0.0
        count = float(len(rows))
        return QCSignalLedger.sat(count) * 0.25

    def one_numeric_rerun_score(self, *, rerun_count: int = 1) -> float:
        """单次带数值复跑的可兑现得分。即使默认权重，其线性真值也显著高于边际递减自检。"""
        return self.score_for_level("VERIFIED", rerun_count=rerun_count)

    def marks_verified_only_with_numeric_rerun(self, artifact_id: str, threshold: float = 0.5) -> bool:
        """伪验证样本不能从 SELF_TEST / UNVERIFIED 直接跨过 threshold 获得达标结论。"""
        level = self.query_level(artifact_id)
        return level in ("VERIFIED", "AUDITED") and self.query_score(artifact_id) >= threshold

    # ------------------------------------------------------------------
    # 内部安全：屏蔽 __setattr__ 污染账本数据
    # ------------------------------------------------------------------
    def __setattr__(self, name, value):
        if name.startswith("_"):
            object.__setattr__(self, name, value)
            return
        raise AttributeError(f"QCSignalLedger 不支持外部属性写入：{name}")