"""Deterministic contracts for small Skill-composition slices.

This module does not call models or execute parent packages. It only freezes the
small amount of context that a slice generator and its grader are allowed to use.
"""
from __future__ import annotations

import ast
import hashlib
import json
from pathlib import Path
from typing import Any


SLICE_KINDS = {"adapter", "gate", "router"}
RELATIONS = {"direct", "adapter_required", "conflict", "missing_external_input"}


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _sha(value: Any) -> str:
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


def validate_slice_spec(spec: dict) -> dict:
    """Return a normalized copy or raise ValueError for an unsafe slice contract."""
    if not isinstance(spec, dict):
        raise ValueError("slice spec must be an object")
    required = ("id", "problem", "success_criterion")
    if any(not isinstance(spec.get(key), str) or not spec[key].strip() for key in required):
        raise ValueError("slice spec requires non-empty id/problem/success_criterion")
    kind = spec.get("kind", "gate")
    if kind not in SLICE_KINDS:
        raise ValueError("slice kind must be adapter, gate, or router")
    paths = spec.get("artifact_paths", ["slice.py"])
    if not isinstance(paths, list) or not paths or any(
        not isinstance(path, str) or not path.strip() or ".." in Path(path).parts
        or Path(path).is_absolute() for path in paths
    ):
        raise ValueError("artifact_paths must be relative non-empty paths")
    contract = spec.get("interface_contract", {})
    if not isinstance(contract, dict):
        raise ValueError("interface_contract must be an object")
    checks = spec.get("acceptance_checks")
    if checks is None:
        checks = [spec["success_criterion"]]
    if not isinstance(checks, list) or not checks or any(
        not isinstance(check, str) or not check.strip() for check in checks
    ):
        raise ValueError("acceptance_checks must contain named checks")
    normalized = dict(spec)
    normalized.update({
        "kind": kind,
        "artifact_paths": sorted(set(paths)),
        "interface_contract": contract,
        "acceptance_checks": checks,
    })
    return normalized


def parent_symbol_whitelist(*roots: str | Path) -> list[str]:
    """Extract top-level Python names without importing or executing a parent."""
    names: set[str] = set()
    for raw_root in roots:
        root = Path(raw_root)
        if not root.is_dir():
            continue
        for path in root.rglob("*.py"):
            try:
                tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
            except (OSError, SyntaxError):
                continue
            for node in tree.body:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    names.add(node.name)
                elif isinstance(node, (ast.Assign, ast.AnnAssign)):
                    targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                    for target in targets:
                        if isinstance(target, ast.Name):
                            names.add(target.id)
    return sorted(names)


def slice_manifest(spec: dict, *, selected_files: list[dict] | None = None,
                   parent_evidence: list[dict] | None = None,
                   symbols: list[str] | None = None,
                   fixture_names: list[str] | None = None,
                   packet_sha256: str | None = None,
                   candidate_orientation: str | None = None,
                   candidate_title: str | None = None) -> dict:
    """Freeze a slice's allowed context and return its stable manifest.

    The optional binding fields are required by the production materialize route;
    experiment-only manifests may omit them for backwards compatibility.
    """
    normalized = validate_slice_spec(spec)
    files = []
    for entry in selected_files or []:
        if not isinstance(entry, dict) or not isinstance(entry.get("path"), str):
            raise ValueError("selected_files entries require a path")
        files.append({
            "path": entry["path"],
            "sha256": entry.get("sha256"),
            "role": entry.get("role", "implementation"),
        })
    evidence = []
    for item in parent_evidence or []:
        if not isinstance(item, dict) or not item.get("parent") or not item.get("path"):
            raise ValueError("parent_evidence entries require parent/path")
        evidence.append({
            "parent": item["parent"],
            "path": item["path"],
            "start_line": item.get("start_line"),
            "end_line": item.get("end_line"),
            "sha256": item.get("sha256"),
            "quote": item.get("quote", ""),
        })
    manifest = {
        "schema": "skill-slice-manifest-v1",
        "slice": normalized,
        "selected_files": sorted(files, key=lambda item: item["path"]),
        "parent_evidence": evidence,
        "symbol_whitelist": sorted(set(symbols or [])),
        "fixture_names": sorted(set(fixture_names or [])),
    }
    if packet_sha256 is not None:
        if not isinstance(packet_sha256, str) or len(packet_sha256) != 64:
            raise ValueError("packet_sha256 must be a SHA-256 hex string")
        int(packet_sha256, 16)
        manifest["packet_sha256"] = packet_sha256
    if candidate_orientation is not None:
        if candidate_orientation not in {"A", "B", "C"}:
            raise ValueError("candidate_orientation must be A, B, or C")
        manifest["candidate_orientation"] = candidate_orientation
    if candidate_title is not None:
        if not isinstance(candidate_title, str) or not candidate_title.strip() or len(candidate_title) > 200:
            raise ValueError("candidate_title must be a non-empty bounded string")
        manifest["candidate_title"] = candidate_title
    manifest["manifest_sha256"] = _sha(manifest)
    return manifest


def symbols_from_texts(texts) -> list:
    """Static top-level symbols from in-memory file texts (AST only, never executes)."""
    import ast as _ast
    names = set()
    for text in texts or []:
        try:
            tree = _ast.parse(text)
        except (SyntaxError, TypeError, ValueError):
            continue
        for node in tree.body:
            if isinstance(node, (_ast.FunctionDef, _ast.AsyncFunctionDef, _ast.ClassDef)):
                names.add(node.name)
            elif isinstance(node, (_ast.Assign, _ast.AnnAssign)):
                targets = node.targets if isinstance(node, _ast.Assign) else [node.target]
                for target in targets:
                    if isinstance(target, _ast.Name):
                        names.add(target.id)
    return sorted(names)


def _validated_parent_evidence(entries, candidate) -> list:
    """Copy parent evidence from a contract-validated candidate's contributions.

    派生绑定的证据来源**只有一处**：候选 contribution 里经
    `contract.validate_result` 核验过的 evidence（path/sha256/行号/逐字引文都
    已对过 packet）。这里只做形状复核与数量封顶——不重新发明证据，也不接受
    调用方现场编造的新证据。
    """
    if not isinstance(entries, list) or not (1 <= len(entries) <= 8):
        raise ValueError('派生绑定需要 1-8 条父包证据（来自候选贡献的已核验 evidence）')
    used = set()
    evidence = []
    for item in entries:
        if not isinstance(item, dict) or not item.get('parent') or not item.get('path'):
            raise ValueError('父包证据需要 parent/path')
        parent = item['parent']
        if parent not in ('A', 'B') or parent in used:
            raise ValueError('父包证据的 parent 必须是 A/B 且不重复')
        used.add(parent)
        sha = item.get('sha256')
        if not isinstance(sha, str) or len(sha) != 64:
            raise ValueError('父包证据 sha256 必须是 64 位十六进制')
        int(sha, 16)
        quote = item.get('quote')
        if not isinstance(quote, str) or not quote.strip():
            raise ValueError('父包证据需要非空逐字引文')
        start, end = item.get('start_line'), item.get('end_line')
        if not isinstance(start, int) or not isinstance(end, int) or not (1 <= start <= end):
            raise ValueError('父包证据行号非法')
        evidence.append({'parent': parent, 'path': str(item['path']),
                         'start_line': start, 'end_line': end,
                         'sha256': sha, 'quote': quote})
    contributions = [candidate.get('contribution_a'), candidate.get('contribution_b')]
    borrowed = {'A' if isinstance(c, dict) and c.get('kind') != 'not_used' else None
                for c in contributions} - {None}
    relationship = candidate.get('relationship')
    if relationship == 'derived_from_parents' and used != {'A', 'B'}:
        raise ValueError('derived_from_parents 的证据必须覆盖 A/B 双侧')
    if relationship == 'novel_extension' and not used <= borrowed:
        raise ValueError('novel_extension 的证据侧必须与声明借用的贡献侧一致')
    return evidence


def bind_candidate_manifest(packet_sha256: str, result: dict, orientation: str,
                            spec: dict, fixture_names: list[str] | None = None,
                            parent_evidence: list[dict] | None = None,
                            symbols: list[str] | None = None) -> dict:
    """Bind a client-supplied slice spec to a packet + candidate (server/CLI shared).

    绑定字段（packet/候选朝向/标题）**只由服务端计算**——客户端提供 spec 与
    夹具名，不能自报绑定身份。独立 C：parent_evidence/symbols 必须为空；
    派生/延伸：parent_evidence 只能来自候选贡献里已核验的证据（服务端复制），
    symbols 由服务端对 packet 文本做静态 AST 提取——客户端两者都不能自带。
    """
    if not isinstance(result, dict) or not isinstance(result.get('result'), dict):
        raise ValueError('缺少可绑定的方案结果')
    if orientation not in {'A', 'B', 'C'}:
        raise ValueError('候选朝向必须是 A/B/C')
    candidate = next((c for c in result['result']['candidates']
                      if c.get('orientation') == orientation), None)
    if candidate is None:
        raise ValueError('该候选不在本次结果中')
    relationship = candidate.get('relationship')
    if relationship not in ('independent_new_skill', 'derived_from_parents', 'novel_extension'):
        raise ValueError('候选缺少合法的 relationship，拒绝绑定')
    names = list(fixture_names or [])
    if len(names) > 16 or any(not isinstance(n, str) or not n.strip() or len(n) > 200
                              for n in names):
        raise ValueError('fixture_names 必须是不超过 16 个、每个 ≤200 字符的名称')
    artifact_paths = set(validate_slice_spec(spec)['artifact_paths'])
    clash = sorted(artifact_paths & set(names))
    if clash:
        raise ValueError('夹具名不得与切片声明产物同名：%s——否则完整性闸会被架空' % '、'.join(clash))
    if relationship == 'independent_new_skill':
        if parent_evidence or symbols:
            raise ValueError('独立切片不得携带父包证据或符号白名单')
        evidence, sym = [], []
    else:
        evidence = _validated_parent_evidence(parent_evidence, candidate)
        if not symbols or any(not isinstance(s, str) or not s.strip() or len(s) > 120
                              for s in symbols) or len(symbols) > 120:
            raise ValueError('派生绑定需要服务端提取的符号白名单（1-120 项）')
        sym = list(symbols)
    return slice_manifest(spec, parent_evidence=evidence, symbols=sym,
                          fixture_names=names,
                          packet_sha256=packet_sha256,
                          candidate_orientation=orientation,
                          candidate_title=candidate['title'])


def run_slice_grader(package_dir: str | Path, grader_src: str, manifest: dict) -> dict:
    """Run a frozen grader against a manifest-selected package without model calls.

    2026-11-01：判分器脚本写在**临时执行目录**，不再写进被测包——
    交付包里不该出现 `.slice_grader.py` 这种实验残渣（Phase 2 交付清洁度）。
    """
    verify_manifest(manifest)
    package = Path(package_dir).resolve()
    if not package.is_dir():
        return {'status': 'generated_missing', 'score': 0.0, 'checks': [],
                'detail': 'package directory missing'}
    import tempfile
    with tempfile.TemporaryDirectory(prefix='slice-grader-') as tmp:
        grader = Path(tmp) / 'grader.py'
        grader.write_text(grader_src, encoding='utf-8')
        import subprocess
        import sys
        try:
            proc = subprocess.run([sys.executable, str(grader), str(package)],
                                  cwd=package, capture_output=True, text=True,
                                  timeout=120, encoding='utf-8', errors='replace')
        except subprocess.TimeoutExpired:
            return {'status': 'grader_timeout', 'score': 0.0, 'checks': [],
                    'detail': 'grader timeout'}
    checks = []
    for line in (proc.stdout or '').splitlines():
        if not line.startswith('[CHECK] '):
            continue
        rest = line[8:]
        if rest.startswith('PASS '):
            checks.append({'name': rest[5:160], 'passed': True})
        elif rest.startswith('FAIL '):
            checks.append({'name': rest[5:160], 'passed': False})
    total = len(checks)
    score = (sum(item['passed'] for item in checks) / total) if total else 0.0
    return {
        'status': 'behavior_passed' if proc.returncode == 0 and total else 'behavior_failed',
        'score': round(score, 4), 'checks': checks,
        'exit_code': proc.returncode,
        'detail': (proc.stderr or '')[-400:],
    }


def verify_manifest(manifest: dict, *, packet_sha256: str | None = None,
                    candidate_orientation: str | None = None,
                    candidate_title: str | None = None,
                    require_binding: bool = False) -> dict:
    """Verify a manifest and, optionally, its production identity binding."""
    if not isinstance(manifest, dict) or manifest.get("schema") != "skill-slice-manifest-v1":
        raise ValueError("unsupported slice manifest")
    recorded = manifest.get("manifest_sha256")
    body = {key: value for key, value in manifest.items() if key != "manifest_sha256"}
    if not isinstance(recorded, str) or _sha(body) != recorded:
        raise ValueError("slice manifest hash mismatch")
    validate_slice_spec(manifest.get("slice", {}))
    if require_binding and not all(key in manifest for key in
                                  ("packet_sha256", "candidate_orientation", "candidate_title")):
        raise ValueError("production slice manifest is not bound to a candidate")
    if packet_sha256 is not None and manifest.get("packet_sha256") != packet_sha256:
        raise ValueError("slice manifest packet binding mismatch")
    if candidate_orientation is not None and manifest.get("candidate_orientation") != candidate_orientation:
        raise ValueError("slice manifest candidate binding mismatch")
    if candidate_title is not None and manifest.get("candidate_title") != candidate_title:
        raise ValueError("slice manifest title binding mismatch")
    return manifest


def build_composition_graph(a_profile: dict, b_profile: dict) -> dict:
    """Build candidate edges from structure evidence, never claim semantic compatibility."""
    a_axes = set((a_profile.get("profile") or {}).get("has") or [])
    b_axes = set((b_profile.get("profile") or {}).get("has") or [])
    shared = sorted(a_axes & b_axes)
    edges = []
    if len(shared) >= 2:
        edges.append({
            "edge_id": _sha({"a": a_profile.get("source_sha256"),
                              "b": b_profile.get("source_sha256"), "axes": shared})[:16],
            "relation": "adapter_required",
            "status": "candidate",
            "shared_axes": shared,
            "a_source_sha256": a_profile.get("source_sha256"),
            "b_source_sha256": b_profile.get("source_sha256"),
            "semantic_verified": False,
        })
    return {
        "schema": "skill-composition-graph-v1",
        "a_source_sha256": a_profile.get("source_sha256"),
        "b_source_sha256": b_profile.get("source_sha256"),
        "shared_axes": shared,
        "edges": edges,
        "semantic_verified": False,
    }
