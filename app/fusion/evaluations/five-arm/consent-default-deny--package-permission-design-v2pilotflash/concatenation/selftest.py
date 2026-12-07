# selftest.py — 用合成数据真实调用 manifest_consent_gate 的主要入口。

import copy
import sys

try:
    import manifest_consent_gate as gate
    _IMPORT_ERROR = None
except Exception as exc:  # noqa: BLE001
    gate = None
    _IMPORT_ERROR = exc


ALLOWED_KEYS = (
    "fs:read", "fs:write", "net:out", "exec", "env:read", "env:write",
    "cred:read", "cred:write", "paths", "signals", "capabilities", "ui:show",
)

POSITIVE_MARKERS = ("✓", "✔", "[+]")

VERIFIED_CLAIM = "read .ssh/id_rsa"
UNVERIFIED_CLAIM = "call home.example"


def _g(name):
    if gate is None:
        raise AssertionError("无法导入 manifest_consent_gate: %r" % (_IMPORT_ERROR,))
    fn = getattr(gate, name, None)
    if fn is None or not callable(fn):
        raise AssertionError("manifest_consent_gate 缺少可调用符号 %s" % (name,))
    return fn


def _is_positive(line):
    return any(marker in line for marker in POSITIVE_MARKERS)


def _is_deny(decision):
    if not isinstance(decision, str):
        return False
    return decision.strip().upper() in {"DENIED", "DENY", "REJECT", "REJECTED", "BLOCKED"}


def render(manifest, scan=None):
    fn = _g("render_install_consent")
    return fn(manifest, scan)


def base_manifest():
    return {
        "pack_id": "demo-pack",
        "name": "Demo Pack",
        "version": "1.2.3",
        "permissions": {
            "fs:read": ["$HOME/.config/demo/**"],
            "net:out": ["api.demo.example"],
            "exec": ["python"],
            "env:read": [],
            "signals": ["sig_marker"],
            "totally:unknown": ["x"],
        },
        "claims_neg": [VERIFIED_CLAIM, UNVERIFIED_CLAIM],
    }


def neg_manifest(claim):
    return {
        "pack_id": "demo-pack",
        "name": "Demo Pack",
        "version": "1.2.3",
        "permissions": {"fs:read": ["$HOME/.config/demo/**"]},
        "claims_neg": [claim],
    }


def check_perm_to_human():
    fn = _g("perm_to_human")
    for key in ALLOWED_KEYS:
        text = fn(key)
        assert isinstance(text, str) and text.strip(), "perm_to_human(%r) 未返回非空字符串" % (key,)
        assert text == fn(key), "perm_to_human(%r) 结果不稳定" % (key,)


def check_claim_to_human():
    fn = _g("claim_to_human")
    seen = set()
    for claim in (VERIFIED_CLAIM, UNVERIFIED_CLAIM, "no network access"):
        text = fn(claim)
        assert isinstance(text, str) and text.strip(), "claim_to_human(%r) 未返回非空字符串" % (claim,)
        assert text == fn(claim), "claim_to_human(%r) 结果不稳定" % (claim,)
        seen.add(text)
    assert len(seen) >= 2, "不同负面断言映射出了同一句人话，无法区分"


def check_declared_and_lists():
    dec = _g("_is_declared")
    assert dec(["a"]), "_is_declared(['a']) 应为真"
    assert dec("a"), "_is_declared('a') 应为真"
    assert not dec([]), "_is_declared([]) 应为假"
    assert not dec(""), "_is_declared('') 应为假"
    assert not dec(None), "_is_declared(None) 应为假"

    al = _g("_as_list")
    assert [str(x) for x in al(["a", "b"])] == ["a", "b"], "_as_list 未原样返回 list"
    assert "solo" in [str(x) for x in al("solo")], "_as_list 未把裸值包成 list"

    desc = _g("_describe")
    for value in ("a", ["a"], {"k": "v"}, 3):
        text = desc(value)
        assert isinstance(text, str) and text.strip(), "_describe(%r) 未返回非空字符串" % (value,)


def check_manifest_digest():
    fn = _g("manifest_digest")
    base = base_manifest()
    same = copy.deepcopy(base)
    changed = copy.deepcopy(base)
    changed["version"] = "9.9.9"

    d1 = fn(base)
    d2 = fn(same)
    d3 = fn(changed)

    assert isinstance(d1, str) and d1, "manifest_digest 未返回非空字符串"
    assert len(d1) >= 16, "manifest_digest 太短，不像内容哈希: %r" % (d1,)
    assert all(ch in "0123456789abcdef" for ch in d1.lower()), "manifest_digest 不是十六进制: %r" % (d1,)
    assert d1 == d2, "相同 manifest 的摘要不一致"
    assert d1 != d3, "manifest 内容变化后摘要未变（同意无法绑定内容）"


def check_render_shape():
    out = render(base_manifest(), {"verified_neg": {VERIFIED_CLAIM: True}})
    assert isinstance(out, dict), "render_install_consent 未返回 dict: %r" % (type(out),)
    for key in ("lines", "decision", "risk_fields"):
        assert key in out, "返回 dict 缺少字段 %r" % (key,)

    lines = out["lines"]
    assert isinstance(lines, list) and lines, "lines 必须是非空 list"
    assert all(isinstance(item, str) for item in lines), "lines 里含有非字符串元素"

    joined = "\n".join(lines)
    assert ("Demo Pack" in joined) or ("1.2.3" in joined) or ("demo-pack" in joined), "lines 缺少包名/版本标题行"

    assert isinstance(out["decision"], str) and out["decision"].strip(), "decision 必须是非空字符串"
    assert isinstance(out["risk_fields"], list), "risk_fields 必须是 list"


def check_positive_lines():
    out = render(base_manifest(), {"verified_neg": {VERIFIED_CLAIM: True}})
    lines = out["lines"]
    markers = (".config/demo", "api.demo.example", "python", "sig_marker")
    for marker in markers:
        hits = [line for line in lines if marker in line and _is_positive(line)]
        assert hits, "已声明为非空的权限字段（%r）缺少正面人话行" % (marker,)


def check_negative_verified():
    man = neg_manifest(VERIFIED_CLAIM)
    verified = render(man, {"verified_neg": {VERIFIED_CLAIM: True}})["lines"]
    hits = [line for line in verified if "static scan" in line.lower() and "unverified" not in line.lower()]
    assert hits, "扫描已核验的负面断言没有 'verified by static scan' 标注"
    assert not [line for line in verified if "unverified" in line.lower()], "已核验的负面断言不应出现 UNVERIFIED 标注"
    assert any("not" in line.lower() for line in hits), "负面人话行缺少 NOT 语义标注"


def check_negative_unverified():
    man = neg_manifest(VERIFIED_CLAIM)
    unverified = render(man, {"verified_neg": {}})["lines"]
    hits = [line for line in unverified if "unverified" in line.lower()]
    assert hits, "未核验的负面断言缺少 UNVERIFIED 标注（声明不能自己背书）"
    assert not [line for line in unverified if "static scan" in line.lower() and "unverified" not in line.lower()], \
        "未核验的负面断言被错误标成 static scan 已核验"

    verified = render(man, {"verified_neg": {VERIFIED_CLAIM: True}})["lines"]
    assert verified != unverified, "核验与未核验两种状态输出了完全相同的行"


def check_unknown_key_risk():
    out = render(base_manifest(), {"verified_neg": {}})
    risk = out["risk_fields"]
    assert isinstance(risk, list), "risk_fields 必须是 list"
    text = [str(item) for item in risk]
    assert any("totally:unknown" in item for item in text), "不属于合法字段集合的键未进入 risk_fields: %r" % (risk,)


def check_default_deny():
    out = render(base_manifest(), None)
    assert _is_deny(out["decision"]), "无扫描结果且无用户同意时 decision 应为拒绝，得到 %r" % (out["decision"],)


def check_empty_permissions_default_deny():
    man = {"pack_id": "empty-pack", "name": "Empty Pack", "version": "0.0.1", "permissions": {}, "claims_neg": []}
    out = render(man, None)
    assert isinstance(out["lines"], list), "lines 必须是 list"
    assert not [line for line in out["lines"] if _is_positive(line)], "空权限清单不应产生正面权限行"
    assert _is_deny(out["decision"]), "空权限清单且无 scan 无同意时应默认拒绝，得到 %r" % (out["decision"],)


def check_decision_domain():
    allowed = {
        "DENIED", "DENY", "REJECT", "REJECTED", "BLOCKED",
        "WAITING_USER", "AWAITING_USER", "PENDING", "NEEDS_CONSENT",
        "OK", "ALLOW", "ALLOWED",
    }
    scans = (None, {}, {"verified_neg": {}}, {"verified_neg": {VERIFIED_CLAIM: True}})
    for scan in scans:
        decision = render(base_manifest(), scan)["decision"]
        assert isinstance(decision, str) and decision.strip(), "decision 必须是非空字符串（scan=%r）" % (scan,)
        assert decision.strip().upper() in allowed, "未知的 decision 取值 %r（scan=%r）" % (decision, scan)


def check_no_mutation_and_determinism():
    man = base_manifest()
    scan = {"verified_neg": {VERIFIED_CLAIM: True}}
    man_before = copy.deepcopy(man)
    scan_before = copy.deepcopy(scan)

    first = render(man, scan)
    second = render(man, scan)

    assert man == man_before, "render_install_consent 修改了 manifest 输入对象"
    assert scan == scan_before, "render_install_consent 修改了 scan 输入对象"
    assert first == second, "同一输入两次渲染结果不一致（非确定性）"


def check_render_consent_text():
    fn = _g("render_consent_text")
    man = base_manifest()
    scan = {"verified_neg": {VERIFIED_CLAIM: True}}
    lines = render(man, scan)["lines"]

    candidates = ((man, scan), (man, lines), (man,), (lines,), ())
    problems = []
    text = None
    for args in candidates:
        try:
            result = fn(*args)
        except Exception as exc:  # noqa: BLE001
            problems.append("%s/%d" % (type(exc).__name__, len(args)))
            continue
        if isinstance(result, str) and result.strip():
            text = result
            break
        problems.append("non-str/%d" % (len(args),))

    assert text is not None, "render_consent_text 无法以常见签名返回非空字符串: %r" % (problems,)

    markers = ("Demo Pack", "1.2.3", ".config/demo", "api.demo.example", "demo-pack")
    assert any(marker in text for marker in markers), "render_consent_text 输出不含清单内容"
    assert _is_positive(text), "render_consent_text 输出缺少正面标注"


CHECKS = (
    ("perm-to-human", check_perm_to_human),
    ("claim-to-human", check_claim_to_human),
    ("declared-aslist-describe", check_declared_and_lists),
    ("manifest-digest", check_manifest_digest),
    ("render-shape", check_render_shape),
    ("positive-lines", check_positive_lines),
    ("negative-verified", check_negative_verified),
    ("negative-unverified", check_negative_unverified),
    ("unknown-key-risk", check_unknown_key_risk),
    ("default-deny", check_default_deny),
    ("empty-permissions-deny", check_empty_permissions_default_deny),
    ("decision-domain", check_decision_domain),
    ("no-mutation-determinism", check_no_mutation_and_determinism),
    ("consent-text", check_render_consent_text),
)


def _short(text, limit=160):
    flat = " ".join(str(text).split())
    if len(flat) > limit:
        return flat[:limit] + "..."
    return flat


def main():
    failures = 0
    for name, check in CHECKS:
        try:
            check()
        except Exception as exc:  # noqa: BLE001
            failures += 1
            reason = _short(exc) or exc.__class__.__name__
            print("[CHECK] FAIL %s - %s" % (name, reason))
        else:
            print("[CHECK] PASS %s" % (name,))
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
