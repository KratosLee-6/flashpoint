"""
权限验证器 (Permission Verifier)

根据【物化模式】融合方案，将默认拒绝的授权纪律应用到 AI 编码助手的操作权限上。

核心原则（来自父方案B）：
    1. 默认拒绝 (Default Deny) - 无显式声明则拒绝
    2. 最小权限 (Least Privilege) - 仅授予必要权限
    3. 静态验证 (Static Verification) - 操作前声明与行为一致性检查
    4. 显式确认 (Explicit Confirmation) - 敏感操作需用户确认

工作流（融合父方案A的六步闭环）：
    1. 分析请求 -> 识别所需权限
    2. 声明对比 -> 检查代码行为是否超出声明
    3. 静态扫描 -> 验证权限边界
    4. 运行时确认 -> 敏感操作前提示
    5. 审计记录 -> 记录所有权限使用
    6. 自检复盘 -> SELF-AUDIT 验证合规性

本模块仅依赖标准库，可被同一包内其他模块使用。
"""

from __future__ import annotations

import ast
import fnmatch
import hashlib
import json
import os
import re
import time
from dataclasses import dataclass, field, asdict
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set, Tuple, Union


# =============================================================================
# 第一部分：权限模型定义
# =============================================================================

class PermissionAction(Enum):
    """权限动作类型。"""
    READ = "read"
    WRITE = "write"
    EXECUTE = "execute"
    DELETE = "delete"
    NETWORK = "network"
    SYSTEM = "system"  # 系统级操作（环境变量、注册表等）
    SUBPROCESS = "subprocess"  # 子进程调用
    FILE_MUTATE = "file_mutate"  # 文件变更
    PROTEIN_DIR = "protein_dir"  # 受保护目录（来自父方案A）


class PermissionDecision(Enum):
    """权限决策结果。"""
    ALLOW = "allow"
    DENY = "deny"
    CONFIRM = "confirm"  # 需要用户显式确认
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class Permission:
    """
    权限声明。不可变，所有权限都是显式授予的。
    格式: `<action>:<scope>`，例如：
        - "read:./src/*.py"
        - "write:./output/"
        - "execute:python"
        - "delete:./tmp/*"
        - "system:env:PYTHONPATH"  (需额外细化)
    """
    action: PermissionAction
    scope: str  # 路径模式、命令名、域名等
    resource: Optional[str] = None  # 具体资源（如环境变量名）
    description: str = ""

    def matches(self, requested_action: PermissionAction,
                requested_scope: str,
                requested_resource: Optional[str] = None) -> bool:
        """检查本权限是否覆盖所请求的权限。"""
        if self.action != requested_action:
            return False
        if self.resource is not None:
            if requested_resource is None or self.resource != requested_resource:
                return False
        return fnmatch.fnmatch(requested_scope, self.scope)


@dataclass
class PermissionRequest:
    """一次权限使用请求。"""
    action: PermissionAction
    scope: str
    resource: Optional[str] = None
    reason: str = ""  # 为何需要此权限
    sensitive: bool = False  # 是否敏感（需额外确认）
    requester: str = ""  # 请求者标识（模块/函数名）


@dataclass
class PermissionVerdict:
    """权限裁决结果。"""
    decision: PermissionDecision
    request: PermissionRequest
    matched_permission: Optional[Permission] = None
    reason: str = ""
    timestamp: float = field(default_factory=time.time)
    audit_id: str = ""

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["action"] = self.request.action.value
        d["scope"] = self.request.scope
        d["resource"] = self.request.resource
        d["decision"] = self.decision.value
        d.pop("request", None)
        return d


# =============================================================================
# 第二部分：权限清单与默认拒绝
# =============================================================================

# 受保护目录（来自父方案A的目录保护机制）
PROTECTED_DIRECTORIES = frozenset({
    "vendor/", "node_modules/", ".git/", "__pycache__/",
    ".venv/", "venv/", "env/", "site-packages/",
    ".idea/", ".vscode/", "dist/", "build/",
})


# 敏感动作集合 - 即便已声明，也需要用户确认
SENSITIVE_ACTIONS = frozenset({
    PermissionAction.DELETE,
    PermissionAction.SUBPROCESS,
    PermissionAction.SYSTEM,
    PermissionAction.NETWORK,
    PermissionAction.PROTEIN_DIR,
})


class PermissionManifest:
    """
    权限清单。默认拒绝（Default Deny）。

    使用示例：
        manifest = PermissionManifest()
        manifest.grant(Permission(PermissionAction.READ, "./src/*.py"))
        manifest.grant(Permission(PermissionAction.WRITE, "./output/"))
        verdict = manifest.check(request)
    """

    def __init__(self, name: str = "default") -> None:
        self.name = name
        self._grants: List[Permission] = []
        self._audit_log: List[PermissionVerdict] = []
        self._explicit_denies: Set[Tuple[PermissionAction, str, Optional[str]]] = set()
        self._require_confirmation: Set[Tuple[PermissionAction, str]] = set()

    # ---- 授权管理 ----

    def grant(self, permission: Permission) -> None:
        """授予权限。重复授予相同权限将被忽略。"""
        if permission in self._grants:
            return
        self._grants.append(permission)

    def revoke(self, action: PermissionAction, scope: str,
               resource: Optional[str] = None) -> None:
        """撤销权限并加入显式拒绝列表。"""
        self._grants = [
            p for p in self._grants
            if not (p.action == action and p.scope == scope and p.resource == resource)
        ]
        self._explicit_denies.add((action, scope, resource))

    def require_confirmation(self, action: PermissionAction, scope: str) -> None:
        """标记某类操作需要显式用户确认。"""
        self._require_confirmation.add((action, scope))

    def grants(self) -> List[Permission]:
        """返回当前所有授权（只读副本）。"""
        return list(self._grants)

    # ---- 权限检查（核心：默认拒绝） ----

    def check(self, request: PermissionRequest) -> PermissionVerdict:
        """
        检查权限请求。默认拒绝：无匹配授权则 DENY。
        敏感动作即便有授权也标记为 CONFIRM。
        """
        # 1. 检查显式拒绝
        key = (request.action, request.scope, request.resource)
        if key in self._explicit_denies:
            return self._verdict(
                PermissionDecision.DENY, request, None,
                "显式拒绝的权限"
            )

        # 2. 匹配授权
        for perm in self._grants:
            if perm.matches(request.action, request.scope, request.resource):
                # 3. 检查是否需要确认
                if (request.action in SENSITIVE_ACTIONS
                        or (request.action, request.scope) in self._require_confirmation
                        or request.sensitive):
                    return self._verdict(
                        PermissionDecision.CONFIRM, request, perm,
                        f"敏感动作：{request.action.value} 需要用户确认"
                    )
                return self._verdict(
                    PermissionDecision.ALLOW, request, perm,
                    f"已匹配授权：{perm.action.value}:{perm.scope}"
                )

        # 4. 默认拒绝
        return self._verdict(
            PermissionDecision.DENY, request, None,
            "默认拒绝：未找到匹配的授权（Default Deny）"
        )

    def _verdict(self, decision: PermissionDecision,
                 request: PermissionRequest,
                 matched: Optional[Permission],
                 reason: str) -> PermissionVerdict:
        audit_id = hashlib.sha256(
            f"{time.time()}-{request.action}-{request.scope}".encode()
        ).hexdigest()[:12]
        verdict = PermissionVerdict(
            decision=decision,
            request=request,
            matched_permission=matched,
            reason=reason,
            audit_id=audit_id,
        )
        self._audit_log.append(verdict)
        return verdict

    # ---- 审计 ----

    def audit_log(self) -> List[PermissionVerdict]:
        """返回完整审计日志副本。"""
        return list(self._audit_log)

    def export_audit(self) -> str:
        """导出审计日志为 JSON 字符串。"""
        return json.dumps(
            [v.to_dict() for v in self._audit_log],
            indent=2, ensure_ascii=False
        )


# =============================================================================
# 第三部分：静态扫描器（来自父方案B：静态验证负面断言）
# =============================================================================

class StaticCodeScanner:
    """
    静态扫描代码以发现潜在越界操作。

    父方案B的核心：通过对声明的"负面断言"进行静态扫描，
    确保代码行为不会超出声明范围。

    扫描策略：
        1. AST 遍历 - 识别危险调用（os.remove, subprocess.run, ...）
        2. 文件操作扫描 - open(), Path.write_text, os.unlink, ...
        3. 网络操作扫描 - urllib, requests, socket, ...
        4. 系统调用扫描 - os.system, eval, __import__, ...
        5. 路径保护 - 检测是否访问 vendor/、node_modules/ 等
    """

    # 危险函数映射：函数名 -> (动作, 是否敏感)
    DANGEROUS_CALLS: Dict[str, Tuple[PermissionAction, bool]] = {
        # 文件删除
        "os.remove": (PermissionAction.DELETE, True),
        "os.unlink": (PermissionAction.DELETE, True),
        "os.rmdir": (PermissionAction.DELETE, True),
        "shutil.rmtree": (PermissionAction.DELETE, True),
        "pathlib.Path.unlink": (PermissionAction.DELETE, True),
        # 文件写入
        "open": (PermissionAction.WRITE, False),  # 需分析 mode
        "pathlib.Path.write_text": (PermissionAction.WRITE, False),
        "pathlib.Path.write_bytes": (PermissionAction.WRITE, False),
        "os.rename": (PermissionAction.WRITE, False),
        "shutil.move": (PermissionAction.WRITE, False),
        # 子进程
        "os.system": (PermissionAction.SUBPROCESS, True),
        "os.popen": (PermissionAction.SUBPROCESS, True),
        "subprocess.run": (PermissionAction.SUBPROCESS, True),
        "subprocess.call": (PermissionAction.SUBPROCESS, True),
        "subprocess.Popen": (PermissionAction.SUBPROCESS, True),
        # 系统
        "os.environ": (PermissionAction.SYSTEM, True),
        "os.putenv": (PermissionAction.SYSTEM, True),
        "os.setuid": (PermissionAction.SYSTEM, True),
        # 网络
        "urllib.request.urlopen": (PermissionAction.NETWORK, True),
        "socket.socket": (PermissionAction.NETWORK, True),
        "http.client.HTTPConnection": (PermissionAction.NETWORK, True),
        # 危险执行
        "eval": (PermissionAction.EXECUTE, True),
        "exec": (PermissionAction.EXECUTE, True),
        "__import__": (PermissionAction.EXECUTE, True),
        "compile": (PermissionAction.EXECUTE, False),
    }

    def __init__(self, manifest: PermissionManifest) -> None:
        self.manifest = manifest

    def scan_source(self, source: str, filename: str = "<unknown>") -> List[PermissionVerdict]:
        """
        扫描源码，返回发现的越界操作裁决列表。
        每条裁决要么 ALLOW（已授权）要么 DENY/CONFIRM（未授权或敏感）。
        """
        try:
            tree = ast.parse(source, filename=filename)
        except SyntaxError as e:
            return [PermissionVerdict(
                decision=PermissionDecision.DENY,
                request=PermissionRequest(
                    action=PermissionAction.EXECUTE,
                    scope=filename,
                    reason=f"语法错误：{e}"
                ),
                reason=f"无法解析源码：{e}",
            )]

        verdicts: List[PermissionVerdict] = []
        for node in ast.walk(tree):
            verdict = self._scan_node(node, filename, source)
            if verdict is not None:
                verdicts.append(verdict)
        return verdicts

    def _scan_node(self, node: ast.AST, filename: str,
                   source: str) -> Optional[PermissionVerdict]:
        """扫描单个 AST 节点。"""
        # 检测函数调用
        if isinstance(node, ast.Call):
            return self._scan_call(node, filename, source)

        # 检测属性赋值（os.environ[...] = ...）
        if isinstance(node, ast.Assign):
            return self._scan_assignment(node, filename, source)

        # 检测导入
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            return self._scan_import(node, filename)

        return None

    def _resolve_call_name(self, call: ast.Call) -> Optional[str]:
        """解析调用名为字符串，例如 os.system、urllib.request.urlopen。"""
        func = call.func
        parts: List[str] = []
        while isinstance(func, ast.Attribute):
            parts.append(func.attr)
            func = func.value
        if isinstance(func, ast.Name):
            parts.append(func.id)
            return ".".join(reversed(parts))
        return None

    def _scan_call(self, call: ast.Call, filename: str,
                   source: str) -> Optional[PermissionVerdict]:
        """扫描函数调用节点。"""
        call_name = self._resolve_call_name(call)
        if call_name is None:
            return None

        # 1. 检测危险调用
        if call_name in self.DANGEROUS_CALLS:
            action, sensitive = self.DANGEROUS_CALLS[call_name]
            # 提取第一个字符串参数作为 scope
            scope = self._extract_first_str_arg(call) or filename
            request = PermissionRequest(
                action=action,
                scope=scope,
                reason=f"静态扫描：{call_name}() at line {call.lineno}",
                sensitive=sensitive,
                requester=f"{filename}:{call.lineno}",
            )
            return self.manifest.check(request)

        # 2. 检测文件路径中的受保护目录
        if call_name == "open":
            scope = self._extract_first_str_arg(call) or ""
            return self._check_protected_path(scope, filename, call.lineno, "open()")

        # 3. 检测 Path() 构造
        if call_name == "pathlib.Path":
            scope = self._extract_first_str_arg(call) or ""
            return self._check_protected_path(scope, filename, call.lineno, "Path()")

        return None

    def _scan_assignment(self, assign: ast.AST, filename: str,
                         source: str) -> Optional[PermissionVerdict]:
        """扫描赋值节点（检测 os.environ 写入）。"""
        for target in assign.targets if isinstance(assign, ast.Assign) else []:
            if isinstance(target, ast.Subscript):
                if isinstance(target.value, ast.Attribute):
                    if (isinstance(target.value.value, ast.Name)
                            and target.value.value.id == "os"
                            and target.value.attr == "environ"):
                        return self.manifest.check(PermissionRequest(
                            action=PermissionAction.SYSTEM,
                            scope="env",
                            reason=f"静态扫描：os.environ 写入 at line {assign.lineno}",
                            sensitive=True,
                            requester=f"{filename}:{assign.lineno}",
                        ))
        return None

    def _scan_import(self, node: Union[ast.Import, ast.ImportFrom],
                     filename: str) -> Optional[PermissionVerdict]:
        """扫描危险模块导入。"""
        dangerous_modules = {
            "subprocess", "ctypes", "ctypes.util",
        }
        modules: List[str] = []
        if isinstance(node, ast.Import):
            for alias in node.names:
                modules.append(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                modules.append(node.module.split(".")[0])

        for mod in modules:
            if mod in dangerous_modules:
                return self.manifest.check(PermissionRequest(
                    action=PermissionAction.SUBPROCESS if mod == "subprocess"
                    else PermissionAction.SYSTEM,
                    scope=mod,
                    reason=f"静态扫描：import {mod} at line {node.lineno}",
                    sensitive=True,
                    requester=f"{filename}:{node.lineno}",
                ))
        return None

    def _extract_first_str_arg(self, call: ast.Call) -> Optional[str]:
        """提取调用节点的第一个字符串字面量参数。"""
        if not call.args:
            return None
        first = call.args[0]
        if isinstance(first, ast.Constant) and isinstance(first.value, str):
            return first.value
        return None

    def _check_protected_path(self, path: str, filename: str,
                              lineno: int, via: str) -> Optional[PermissionVerdict]:
        """检查路径是否指向受保护目录。"""
        if not path:
            return None
        normalized = path.replace("\\", "/")
        for protected in PROTECTED_DIRECTORIES:
            if protected in normalized or normalized.startswith(protected):
                return self.manifest.check(PermissionRequest(
                    action=PermissionAction.PROTEIN_DIR,
                    scope=path,
                    reason=f"静态扫描：{via} 访问受保护目录 {protected} at line {lineno}",
                    sensitive=True,
                    requester=f"{filename}:{lineno}",
                ))
        return None


# =============================================================================
# 第四部分：门卫 (Permission Gate) - 装饰器与上下文管理器
# =============================================================================

class PermissionGate:
    """
    权限门卫。融合父方案A的六步闭环与父方案B的默认拒绝。

    职责：
        1. 拦截所有敏感操作
        2. 执行静态扫描 + 运行时检查
        3. 记录审计日志
        4. 提供装饰器和上下文管理器接口
    """

    def __init__(self, manifest: PermissionManifest,
                 scanner: Optional[StaticCodeScanner] = None,
                 auto_confirm: bool = False) -> None:
        """
        Args:
            manifest: 权限清单
            scanner: 静态扫描器（默认自动创建）
            auto_confirm: 是否自动确认敏感操作（仅用于测试/受信任场景）
        """
        self.manifest = manifest
        self.scanner = scanner or StaticCodeScanner(manifest)
        self.auto_confirm = auto_confirm
        self._violations: List[PermissionVerdict] = []

    # ---- 装饰器接口 ----

    def require(self, action: PermissionAction, scope: str,
                resource: Optional[str] = None,
                sensitive: bool = False) -> Callable:
        """
        装饰器：要求函数执行特定权限。

        用法：
            @gate.require(PermissionAction.WRITE, "./output/")
            def write_output(path, data):
                Path(path).write_text(data)
        """
        def decorator(func: Callable) -> Callable:
            def wrapper(*args, **kwargs):
                request = PermissionRequest(
                    action=action,
                    scope=scope,
                    resource=resource,
                    reason=f"函数 {func.__name__} 请求权限",
                    sensitive=sensitive,
                    requester=func.__name__,
                )
                verdict = self.manifest.check(request)
                self._record(verdict)
                if verdict.decision == PermissionDecision.DENY:
                    raise PermissionDeniedError(
                        f"权限不足：{func.__name__} 需要 {action.value}:{scope}，"
                        f"原因：{verdict.reason}"
                    )
                if verdict.decision == PermissionDecision.CONFIRM and not self.auto_confirm:
                    raise PermissionConfirmRequiredError(
                        f"需要用户确认：{func.__name__} -> {action.value}:{scope}"
                    )
                return func(*args, **kwargs)
            wrapper.__name__ = func.__name__
            wrapper.__wrapped__ = func
            return wrapper
        return decorator

    # ---- 上下文管理器接口 ----

    def __call__(self, request: PermissionRequest) -> "PermissionContext":
        """作为上下文管理器使用。"""
        return PermissionContext(self, request)

    def check_request(self, request: PermissionRequest) -> PermissionVerdict:
        """检查单个请求并记录。"""
        verdict = self.manifest.check(request)
        self._record(verdict)
        return verdict

    def _record(self, verdict: PermissionVerdict) -> None:
        """记录裁决，并在违规时累计。"""
        if verdict.decision in (PermissionDecision.DENY, PermissionDecision.CONFIRM):
            self._violations.append(verdict)

    # ---- 静态扫描集成 ----

    def scan_file(self, path: Union[str, Path]) -> List[PermissionVerdict]:
        """扫描文件并对每个发现执行权限检查。"""
        path = Path(path)
        try:
            source = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as e:
            return [PermissionVerdict(
                decision=PermissionDecision.DENY,
                request=PermissionRequest(
                    action=PermissionAction.READ,
                    scope=str(path),
                    reason=f"无法读取文件：{e}"
                ),
                reason=str(e),
            )]

        verdicts = self.scanner.scan_source(source, str(path))
        for v in verdicts:
            self._record(v)
        return verdicts

    def scan_string(self, source: str, label: str = "<string>") -> List[PermissionVerdict]:
        """扫描代码字符串并对每个发现执行权限检查。"""
        verdicts = self.scanner.scan_source(source, label)
        for v in verdicts:
            self._record(v)
        return verdicts

    # ---- 审计与报告 ----

    def violations(self) -> List[PermissionVerdict]:
        """返回所有违规裁决（DENY/CONFIRM）。"""
        return list(self._violations)

    def violation_count(self) -> int:
        """返回违规总数。"""
        return len(self._violations)

    def has_violations(self) -> bool:
        """是否存在违规。"""
        return bool(self._violations)

    def clear_violations(self) -> None:
        """清空违规记录。"""
        self._violations.clear()

    def export_report(self) -> str:
        """导出完整审计报告（JSON）。"""
        return json.dumps({
            "manifest": self.manifest.name,
            "grants": [
                {"action": p.action.value, "scope": p.scope,
                 "resource": p.resource, "description": p.description}
                for p in self.manifest.grants()
            ],
            "violations": [v.to_dict() for v in self._violations],
            "audit_log": [v.to_dict() for v in self.manifest.audit_log()],
        }, indent=2, ensure_ascii=False)

    # ---- SELF-AUDIT（来自父方案A的第六步）----

    def self_audit(self) -> Dict[str, Any]:
        """
        SELF-AUDIT：权限合规性自检。

        检查项：
            1. 是否存在未授权的 DENY 裁决
            2. 是否存在未确认的 CONFIRM 裁决
            3. 审计日志是否完整
            4. 授权清单是否遵循最小权限原则（粗略检查：授权数量）
        """
        audit_log = self.manifest.audit_log()
        denies = [v for v in audit_log if v.decision == PermissionDecision.DENY]
        confirms = [v for v in audit_log if v.decision == PermissionDecision.CONFIRM]
        allows = [v for v in audit_log if v.decision == PermissionDecision.ALLOW]

        issues: List[str] = []

        # 1. 未确认的 CONFIRM 视为待处理
        unresolved_confirms = [
            v for v in confirms
            if v.decision == PermissionDecision.CONFIRM
        ]
        if unresolved_confirms:
            issues.append(
                f"存在 {len(unresolved_confirms)} 个未确认的敏感操作"
            )

        # 2. 拒绝率异常高可能意味着授权不足
        if audit_log:
            deny_rate = len(denies) / len(audit_log)
            if deny_rate > 0.5:
                issues.append(
                    f"拒绝率过高 ({deny_rate:.1%})，可能授权清单不足"
                )

        # 3. 授权过多违反最小权限
        grant_count = len(self.manifest.grants())
        if grant_count > 50:
            issues.append(
                f"授权数量过多 ({grant_count})，可能违反最小权限原则"
            )

        return {
            "manifest_name": self.manifest.name,
            "total_checks": len(audit_log),
            "allowed": len(allows),
            "denied": len(denies),
            "pending_confirm": len(confirms),
            "grant_count": grant_count,
            "issues": issues,
            "compliant": len(issues) == 0,
        }


@dataclass
class PermissionContext:
    """权限请求的上下文管理器。"""
    gate: PermissionGate
    request: PermissionRequest
    _verdict: Optional[PermissionVerdict] = None

    def __enter__(self) -> PermissionVerdict:
        self._verdict = self.gate.check_request(self.request)
        if self._verdict.decision == PermissionDecision.DENY:
            raise PermissionDeniedError(
                f"上下文权限拒绝：{self.request.action.value}:{self.request.scope} - "
                f"{self._verdict.reason}"
            )
        if (self._verdict.decision == PermissionDecision.CONFIRM
                and not self.gate.auto_confirm):
            raise PermissionConfirmRequiredError(
                f"上下文权限需确认：{self.request.action.value}:{self.request.scope}"
            )
        return self._verdict

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        pass


# =============================================================================
# 第五部分：异常类型
# =============================================================================

class PermissionError_(Exception):
    """权限相关异常基类。"""
    pass


class PermissionDeniedError(PermissionError_):
    """权限被拒绝。"""
    pass


class PermissionConfirmRequiredError(PermissionError_):
    """需要用户显式确认。"""
    pass


# =============================================================================
# 第六部分：解析器与 Schema（来自父方案B：人话权限清单）
# =============================================================================

class PermissionSchemaParser:
    """
    解析人话权限清单（来自父方案B的安装确认UX设计）。

    支持的清单格式示例：
        我需要：
            - 读取 ./src/ 下的 Python 文件
            - 写入 ./output/ 目录
            - 执行 python 命令
            - 访问网络 api.example.com
        我不需要：
            - 删除任何文件
            - 修改系统环境变量
    """

    # 中文关键词到权限动作的映射
    KEYWORDS: Dict[str, Tuple[PermissionAction, bool]] = {
        "读取": (PermissionAction.READ, False),
        "读": (PermissionAction.READ, False),
        "打开": (PermissionAction.READ, False),
        "写入": (PermissionAction.WRITE, False),
        "写": (PermissionAction.WRITE, False),
        "保存": (PermissionAction.WRITE, False),
        "创建": (PermissionAction.WRITE, False),
        "删除": (PermissionAction.DELETE, True),
        "移除": (PermissionAction.DELETE, True),
        "执行": (PermissionAction.EXECUTE, False),
        "运行": (PermissionAction.EXECUTE, False),
        "调用": (PermissionAction.EXECUTE, False),
        "访问网络": (PermissionAction.NETWORK, True),
        "联网": (PermissionAction.NETWORK, True),
        "请求网络": (PermissionAction.NETWORK, True),
        "修改系统": (PermissionAction.SYSTEM, True),
        "系统调用": (PermissionAction.SYSTEM, True),
        "子进程": (PermissionAction.SUBPROCESS, True),
        "运行命令": (PermissionAction.SUBPROCESS, True),
    }

    SCOPE_PATTERNS: List[Tuple[str, re.Pattern]] = [
        ("path_glob", re.compile(r"[\./][\w\-_/\.*]+")),
        ("command", re.compile(r"`([^`]+)`|命令\s+([\w\-_]+)")),
        ("url", re.compile(r"https?://[\w\-\.]+")),
    ]

    @classmethod
    def parse(cls, text: str) -> PermissionManifest:
        """
        从人话清单文本解析出 PermissionManifest。
        未提及的动作默认拒绝（Default Deny）。
        """
        manifest = PermissionManifest(name="parsed")
        lines = text.splitlines()
        mode = "need"  # 当前解析模式

        for raw_line in lines:
            line = raw_line.strip()
            if not line:
                continue
            if "不需要" in line or "禁止" in line or "拒绝" in line:
                mode = "deny"
                continue
            if "需要" in line or "允许" in line or "将" in line:
                mode = "need"
                continue
            if not line.startswith(("-", "•", "*", "·")) and mode == "need":
                continue

            # 提取权限
            for keyword, (action, sensitive) in cls.KEYWORDS.items():
                if keyword in line:
                    scope = cls._extract_scope(line) or "*"
                    perm = Permission(
                        action=action,
                        scope=scope,
                        description=line.lstrip("-•*· ").strip(),
                    )
                    if mode == "need":
                        manifest.grant(perm)
                        if sensitive:
                            manifest.require_confirmation(action, scope)
                    break  # 每行只取首个匹配关键词
        return manifest

    @classmethod
    def _extract_scope(cls, line: str) -> Optional[str]:
        """从一行文本中提取作用域（路径、命令、URL）。"""
        for _, pattern in cls.SCOPE_PATTERNS:
            match = pattern.search(line)
            if match:
                if match.lastindex:
                    return match.group(match.lastindex) or match.group(1)
                return match.group(0)
        return None


# =============================================================================
# 第七部分：便捷门面 (Façade)
# =============================================================================

def create_default_manifest() -> PermissionManifest:
    """
    创建一个最小默认权限清单。

    默认授权：
        - 读取当前工作目录下的 Python 源文件
        - 写入 ./output/ 目录（不存在则创建）
        - 执行 Python 子进程
    """
    manifest = PermissionManifest(name="default")
    manifest.grant(Permission(
        action=PermissionAction.READ,
        scope="./*.py",
        description="读取当前目录下的 Python 源文件",
    ))
    manifest.grant(Permission(
        action=PermissionAction.WRITE,
        scope="./output/",
        description="写入 ./output/ 目录",
    ))
    manifest.grant(Permission(
        action=PermissionAction.EXECUTE,
        scope="python",
        description="执行 Python 解释器",
    ))
    return manifest


def create_gate(manifest: Optional[PermissionManifest] = None,
                auto_confirm: bool = False) -> PermissionGate:
    """
    创建权限门卫的便捷工厂。
    不传 manifest 则使用默认最小权限清单。
    """
    if manifest is None:
        manifest = create_default_manifest()
    return PermissionGate(manifest=manifest, auto_confirm=auto_confirm)


# =============================================================================
# 第八部分：演示与自验证
# =============================================================================

def _demo() -> None:
    """演示权限验证流程。"""
    print("=" * 70)
    print("权限验证器演示 (Permission Verifier Demo)")
    print("=" * 70)

    # 1. 创建默认清单
    manifest = create_default_manifest()
    gate = create_gate(manifest)

    # 2. 测试合法操作
    print("\n[测试 1] 合法读取 ./src/main.py")
    v = gate.check_request(PermissionRequest(
        action=PermissionAction.READ,
        scope="./src/main.py",
        reason="读取主程序文件",
    ))
    print(f"  决策: {v.decision.value} | {v.reason}")

    # 3. 测试越界读取
    print("\n[测试 2] 越界读取 /etc/passwd")
    v = gate.check_request(PermissionRequest(
        action=PermissionAction.READ,
        scope="/etc/passwd",
        reason="尝试读取系统文件",
    ))
    print(f"  决策: {v.decision.value} | {v.reason}")

    # 4. 测试敏感操作（无显式授权）
    print("\n[测试 3] 尝试删除文件")
    v = gate.check_request(PermissionRequest(
        action=PermissionAction.DELETE,
        scope="./tmp/old.txt",
        reason="清理临时文件",
    ))
    print(f"  决策: {v.decision.value} | {v.reason}")

    # 5. 静态扫描
    print("\n[测试 4] 静态扫描危险源码")
    src = '''
import os
import subprocess

def dangerous_code():
    os.remove("./.env")
    result = subprocess.run(["rm", "-rf", "/tmp/test"], capture_output=True)
    os.environ["PATH"] = "/malicious/bin"
    data = eval(input("> "))
'''
    verdicts = gate.scan_string(src, "evil.py")
    for v in verdicts:
        print(f"  {v.decision.value}: {v.request.reason}")

    # 6. SELF-AUDIT
    print("\n[测试 5] SELF-AUDIT")
    audit = gate.self_audit()
    print(f"  合规: {audit['compliant']}")
    print(f"  授权数: {audit['grant_count']}")
    print(f"  检查总数: {audit['total_checks']}")
    print(f"  允许: {audit['allowed']} | 拒绝: {audit['denied']} | 待确认: {audit['pending_confirm']}")
    if audit['issues']:
        print(f"  问题: {audit['issues']}")

    # 7. 人话清单解析
    print("\n[测试 6] 人话清单解析")
    natural_text = """
    我需要：
        - 读取 ./src/ 下的所有 Python 文件
        - 写入 ./output/ 目录
        - 执行 python 命令
        - 访问网络 https://api.example.com
    我不需要：
        - 删除任何文件
        - 修改系统环境变量
    """
    parsed = PermissionSchemaParser.parse(natural_text)
    print(f"  解析后授权数: {len(parsed.grants())}")
    for g in parsed.grants():
        print(f"    - {g.action.value}: {g.scope}")

    print("\n" + "=" * 70)
    print("演示完成")
    print("=" * 70)


if __name__ == "__main__":
    _demo()