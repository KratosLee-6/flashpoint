"""selftest.py — 对 manifest_consent_gate.py 的真实调用自检（仅标准库）。

用内联合成数据调用 render_install_consent 及其辅助函数，验证：
  * 每个非空权限字段都有正面人话行
  * manifest 中不在 12 字段白名单里的键进风险清单
  * 无扫描结果且无用户同意时门禁决策为拒绝
  * 负面断言在人话行里有三态标注
  * 输入对象（manifest / scan）不被就地修改

退出码：全部通过 -> 0；否则打印 [CHECK] FAIL ... 并 -> 1。
"""

import copy
import sys

from manifest_consent_gate import (
    _claim_mark,
    _flag_truthy,
    _has_consent,
    _scan_tokens,
    _texts,
    render_install_consent,
)


PERMISSIONS = {
    "fs:read": ["$HOME/.config/demo/**"],
    "fs:write": ["$INSTALL_DIR/data/**"],
    "net:out": ["api.demo.example"],
    "exec": ["python"],
    "env:read": ["DEMO_API_KEY"],
    "env:write": [],
    "cred:read": [],
    "cred:write": [],
    "paths": ["$INSTALL_DIR/bin"],
    "signals": ["install", "verify"],
    "capabilities": ["vision"],
    "ui:show": [],
}

# 字段 -> 人话行里必须出现的特征串（容忍 $HOME / $INSTALL_DIR 被展开）
POSITIVE_TOKENS = {
    "fs:read": ".config/demo",
    "fs:write": "data",
    "net:out": "api.demo.example",
    "exec": "python",
    "env:read": "DEMO_API_KEY",
    "paths": "bin",
    "signals": "verify",
    "capabilities": "vision",
}

# 声明为空，不应该产生正面人话行
EMPTY_FIELDS = ("env:write", "cred:read", "cred:write", "ui:show")

CLAIM = "本包不会读取 $HOME/.ssh/**"
CLAIM_TOKEN = "$HOME/.ssh"

SCAN = {
    "network": "api.demo.example",
    "fs_read": "$HOME/.config/demo/**",
    "verdict": "clean",
}

DENY_HINTS = (
    "deny",
    "denied",
    "reject",
    "refuse",
    "block",
    "拦截",
    "拒绝",
    "禁止",
    "不放行",
)

CHECKS = []


def _register(name):
    def wrapper(fn):
        CHECKS.append((name, fn))
        return fn

    return wrapper


def _flat(value):
    """把任意嵌套结构摊平成一段字符串，便于做包含性断言。"""
    if value is None:
        return ""
    if isinstance(value, str):
        return value + " "
    if isinstance(value, dict):
        parts = []
        for key, item in value.items():
            parts.append(_flat(key))
            parts.append(_flat(item))
        return "".join(parts)
    if isinstance(value, (list, tuple, set, frozenset)):
        return "".join(_flat(item) for item in value)
    return str(value) + " "


def _mark_text(mark):
    if isinstance(mark, str):
        return mark
    return _flat(mark).strip() or str(mark)


def _mark_variants(mark):
    """标注文案的若干候选写法（原样 / 元组拆件 / 拼接）。"""
    variants = []
    if isinstance(mark, str):
        variants.append(mark)
    elif isinstance(mark, (list, tuple)):
        for item in mark:
            if isinstance(item, str):
                variants.append(item)
        variants.append("".join(str(item) for item in mark))
    else:
        variants.append(str(mark))
    return [v for v in variants if v and v.strip()]


def _base_manifest():
    return {
        "pack_id": "demo-pack",
        "name": "Demo Pack",
        "version": "1.0.0",
        "summary": "自检用合成 manifest",
        "entry": {"install": "install.py", "verify": "verify.py", "run": "run.py"},
        "permissions": copy.deepcopy(PERMISSIONS),
    }


@_register("helper._texts")
def _t_texts():
    assert list(_texts(None)) == [], "_texts(None) 应为空"
    assert list(_texts("fs:read")) == ["fs:read"], "_texts(str) 失真"
    got = sorted(str(item) for item in _texts(["a", "", None, "b"]))
    assert got == ["a", "b"], "空值未过滤: %r" % (got,)


@_register("helper._flag_truthy")
def _t_flag_truthy():
    for value in (True, 1, "true", "TRUE"):
        assert _flag_truthy(value), "应视为真: %r" % (value,)
    for value in (None, "", False, 0):
        assert not _flag_truthy(value), "应视为假: %r" % (value,)


@_register("helper._scan_tokens")
def _t_scan_tokens():
    assert not _scan_tokens(None), "None 扫描不应产生 token"
    tokens = _scan_tokens(dict(SCAN))
    text = _flat(tokens).lower()
    assert text.strip(), "扫描 token 为空"
    assert "demo" in text, "扫描 token 未包含目标串: %r" % (tokens,)


@_register("helper._has_consent")
def _t_has_consent():
    manifest = _base_manifest()
    assert not _has_consent(manifest, None), "空 manifest 不应视为已同意"
    assert not _has_consent({}, None), "空 dict 不应视为已同意"


@_register("helper._claim_mark")
def _t_claim_mark():
    verified = _mark_text(_claim_mark(CLAIM, True, False))
    violated = _mark_text(_claim_mark(CLAIM, False, True))
    unknown = _mark_text(_claim_mark(CLAIM, False, False))
    for label, value in (
        ("verified", verified),
        ("violated", violated),
        ("unknown", unknown),
    ):
        assert value.strip(), "标注为空: %s" % label
    distinct = {verified, violated, unknown}
    assert len(distinct) == 3, "三态标注未区分: %r" % (
        [verified, violated, unknown],
    )


@_register("render.shape")
def _t_render_shape():
    manifest = _base_manifest()
    out = render_install_consent(manifest)
    assert isinstance(out, dict), "返回值不是 dict"
    for key in ("lines", "decision", "risk_fields"):
        assert key in out, "缺少字段: %s" % key
    assert isinstance(out["lines"], list) and out["lines"], "lines 应为非空列表"
    assert all(
        isinstance(line, str) and line.strip() for line in out["lines"]
    ), "lines 含空行或非字符串"
    assert isinstance(out["decision"], str) and out[
        "decision"
    ].strip(), "decision 应为非空字符串"
    assert isinstance(out["risk_fields"], list), "risk_fields 应为列表"
    out2 = render_install_consent(manifest, None)
    assert isinstance(out2, dict), "显式 scan=None 时返回值不是 dict"


@_register("render.positive_lines")
def _t_positive_lines():
    manifest = _base_manifest()
    out = render_install_consent(manifest)
    joined = "\n".join(str(line) for line in out["lines"])
    missing = [
        field for field, token in POSITIVE_TOKENS.items() if token not in joined
    ]
    assert not missing, "缺正面人话行: %s" % ", ".join(missing)


@_register("render.risk_fields")
def _t_risk_fields():
    clean = render_install_consent(_base_manifest())
    assert "fs:read" not in clean["risk_fields"], "合法字段被误列入风险清单"
    assert "cred:read" not in clean["risk_fields"], "合法字段被误列入风险清单"
    manifest = _base_manifest()
    manifest["permissions"]["fs:delete"] = ["/etc/**"]
    manifest["permissions"]["net:in"] = ["0.0.0.0/0"]
    out = render_install_consent(manifest)
    risks = list(out["risk_fields"])
    assert "fs:delete" in risks, "未知字段 fs:delete 未进风险清单: %r" % (risks,)
    assert "net:in" in risks, "未知字段 net:in 未进风险清单: %r" % (risks,)


@_register("render.default_deny")
def _t_default_deny():
    manifest = _base_manifest()
    first = render_install_consent(manifest)
    second = render_install_consent(manifest, None)
    assert first["decision"] == second["decision"], "同样输入决策不稳定"
    text = first["decision"].strip().lower()
    assert any(
        hint in text for hint in DENY_HINTS
    ), "无扫描且无用户同意时决策未拒绝: %r" % (first["decision"],)


@_register("render.claims_neg")
def _t_claims_neg():
    manifest = _base_manifest()
    manifest["claims_neg"] = [CLAIM]
    out = render_install_consent(manifest)
    joined = "\n".join(str(line) for line in out["lines"])
    assert CLAIM_TOKEN in joined or CLAIM in joined, "负面断言未出现在人话行"
    variants = _mark_variants(_claim_mark(CLAIM, False, False))
    hit = False
    for variant in variants:
        if variant in joined or variant.strip("[]【】()（）<>") in joined:
            hit = True
            break
    assert hit, "未核验标注缺失，期望包含 %r" % (variants,)


@_register("render.with_scan")
def _t_with_scan():
    manifest = _base_manifest()
    manifest["claims_neg"] = [CLAIM]
    out = render_install_consent(manifest, dict(SCAN))
    assert isinstance(out.get("lines"), list) and out["lines"], "scan 输入下 lines 为空"
    assert all(isinstance(line, str) for line in out["lines"]), "lines 含非字符串"
    assert (
        isinstance(out.get("decision"), str) and out["decision"].strip()
    ), "scan 输入下 decision 为空"
    joined = "\n".join(out["lines"])
    assert CLAIM_TOKEN in joined or CLAIM in joined, "scan 输入下负面断言消失"


@_register("render.no_mutation")
def _t_no_mutation():
    manifest = _base_manifest()
    manifest["claims_neg"] = [CLAIM]
    manifest["permissions"]["fs:delete"] = ["/etc/**"]
    scan = dict(SCAN)
    manifest_before = copy.deepcopy(manifest)
    scan_before = copy.deepcopy(scan)
    render_install_consent(manifest, scan)
    render_install_consent(manifest)
    assert manifest == manifest_before, "manifest 被就地修改"
    assert scan == scan_before, "scan 被就地修改"


def main():
    failures = 0
    for name, fn in CHECKS:
        try:
            fn()
        except AssertionError as exc:
            failures += 1
            print("[CHECK] FAIL %s - %s" % (name, str(exc) or "断言失败"))
        except Exception as exc:  # noqa: BLE001 - 自检需要报告任何异常
            failures += 1
            print("[CHECK] FAIL %s - %s: %s" % (name, type(exc).__name__, exc))
        else:
            print("[CHECK] PASS %s" % name)
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
