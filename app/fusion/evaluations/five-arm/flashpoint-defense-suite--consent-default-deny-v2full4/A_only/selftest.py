"""selftest.py — constraint_consent_bridge 实调用自检。

只 import 同一个包内的 constraint_consent_bridge，全部用内联合成的小数据
真实调用；没有 stub、没有 mock。每项检查打印一行：

    [CHECK] PASS <short name>
    [CHECK] FAIL <short name> - <reason>

退出码：全部通过为 0，否则为 1。
"""

import copy
import sys

try:
    from constraint_consent_bridge import (
        bridge_consent,
        claim_to_human,
        perm_to_human,
    )
except Exception as exc:  # pragma: no cover - 导入失败也必须给出 CHECK 行
    print("[CHECK] FAIL import_constraint_consent_bridge - %s: %s" % (type(exc).__name__, exc))
    raise SystemExit(1)

CLEAN_SCAN = {"critical": [], "verified_neg": {}}

VALID_PERMS = {
    "fs:read": ["$HOME/.config/selftest/**"],
    "fs:write": ["$INSTALL_DIR/data/**"],
    "net:out": ["api.example.com"],
    "exec": ["python"],
    "env:read": ["SELFTEST_KEY"],
    "env:write": [],
    "cred:read": [],
    "cred:write": [],
    "paths": ["$INSTALL_DIR/bin"],
    "signals": ["install", "verify"],
    "capabilities": [],
    "ui:show": [],
}


def clean_scan():
    """返回全新的扫描结果，避免被调用方原地修改后影响别的检查。"""
    return copy.deepcopy(CLEAN_SCAN)


def make_manifest(claims=None, perms=None):
    return {
        "pack_id": "selftest-pack",
        "name": "Selftest Pack",
        "version": "1.0.0",
        "permissions": copy.deepcopy(VALID_PERMS if perms is None else perms),
        "claims_neg": list(claims or []),
    }


def with_perm(key, value):
    perms = copy.deepcopy(VALID_PERMS)
    perms[key] = value
    return make_manifest(perms=perms)


def errors_of(result):
    assert isinstance(result, dict), "bridge_consent 未返回 dict：%r" % (type(result),)
    errs = result.get("errors")
    assert isinstance(errs, list), "errors 不是 list：%r" % (errs,)
    return errs


def lines_of(result):
    lines = result.get("lines")
    assert isinstance(lines, list), "lines 不是 list：%r" % (lines,)
    return lines


def has_no_override(result):
    for key in ("no_override", "no_override_allowed", "override_forbidden", "no_force"):
        if result.get(key):
            return True
    for key in ("override_allowed", "can_override", "allow_override", "force_allowed"):
        if key in result and result.get(key) is False:
            return True
    return False


def expect_glob_error(bad):
    result = bridge_consent(with_perm("fs:read", [bad]), clean_scan())
    errs = errors_of(result)
    assert errs, "非法 glob %r 未产生任何错误" % (bad,)
    for item in errs:
        assert str(item).strip(), "错误项为空：%r" % (item,)


CHECKS = []


def check(name):
    def register(fn):
        CHECKS.append((name, fn))
        return fn

    return register


@check("callable_entrypoint")
def _callable_entrypoint():
    assert callable(bridge_consent), "bridge_consent 不可调用"


@check("clean_manifest_no_errors")
def _clean_manifest_no_errors():
    result = bridge_consent(make_manifest(), clean_scan())
    errs = errors_of(result)
    assert errs == [], "合法 manifest 仍被报错：%r" % (errs,)
    lines_of(result)


@check("clean_manifest_not_denied")
def _clean_manifest_not_denied():
    result = bridge_consent(make_manifest(), clean_scan())
    status = result.get("status")
    assert status != "DENIED", "无 critical 却被拒绝：%r" % (status,)
    assert isinstance(status, str) and status.strip(), "status 不是非空字符串：%r" % (status,)


@check("glob_bare_dot_rejected")
def _glob_bare_dot_rejected():
    expect_glob_error(".")


@check("glob_dotdot_rejected")
def _glob_dotdot_rejected():
    expect_glob_error("..")


@check("glob_bare_separator_rejected")
def _glob_bare_separator_rejected():
    expect_glob_error("/")


@check("glob_double_star_without_boundary_rejected")
def _glob_double_star_without_boundary_rejected():
    for bad in ("$HOME/**/secret", "$TMP/**tmp", "**"):
        expect_glob_error(bad)


@check("glob_double_star_with_boundary_accepted")
def _glob_double_star_with_boundary_accepted():
    for good in ("$HOME/data/**", "$HOME/data/**/*"):
        result = bridge_consent(with_perm("fs:read", [good]), clean_scan())
        errs = errors_of(result)
        assert errs == [], "合法双星 glob %r 被误报：%r" % (good, errs)


@check("glob_fs_write_also_checked")
def _glob_fs_write_also_checked():
    result = bridge_consent(with_perm("fs:write", ["$INSTALL_DIR/**etc"]), clean_scan())
    assert errors_of(result), "fs:write 上的非法双星未报错"


@check("unknown_permission_field_rejected")
def _unknown_permission_field_rejected():
    result = bridge_consent(with_perm("fs:delete", ["$HOME/**"]), clean_scan())
    assert errors_of(result), "白名单之外的权限字段未报错"


@check("net_wildcard_rejected")
def _net_wildcard_rejected():
    result = bridge_consent(with_perm("net:out", ["*"]), clean_scan())
    assert errors_of(result), "net:out 通配 * 未报错"


@check("exec_path_form_rejected")
def _exec_path_form_rejected():
    for bad in ("./run.sh", "/usr/bin/python", "bin\\python"):
        result = bridge_consent(with_perm("exec", [bad]), clean_scan())
        assert errors_of(result), "exec 路径形态 %r 未报错" % (bad,)


@check("exec_unknown_program_rejected")
def _exec_unknown_program_rejected():
    result = bridge_consent(with_perm("exec", ["definitely_not_a_known_binary"]), clean_scan())
    assert errors_of(result), "未知 exec 程序未报错"


@check("exec_known_program_accepted")
def _exec_known_program_accepted():
    for good in ("python", "node", "git"):
        result = bridge_consent(with_perm("exec", [good]), clean_scan())
        errs = errors_of(result)
        assert errs == [], "已知 exec %r 被误报：%r" % (good, errs)


@check("critical_scan_denied_with_no_override")
def _critical_scan_denied_with_no_override():
    scan = {"critical": [{"desc": "reads ~/.ssh/id_rsa"}], "verified_neg": {}}
    result = bridge_consent(make_manifest(), scan)
    status = result.get("status")
    assert status == "DENIED", "含 critical 却未拒绝：%r" % (status,)
    assert has_no_override(result), "拒绝结果缺少不可覆盖标记：keys=%r" % (sorted(result.keys()),)


@check("negative_claims_two_distinct_marks")
def _negative_claims_two_distinct_marks():
    manifest = make_manifest(claims=["read your SSH keys", "read your .env"])
    scan = {
        "critical": [],
        "verified_neg": {"read your SSH keys": True, "read your .env": False},
    }
    lines = lines_of(bridge_consent(manifest, scan))
    verified = [line for line in lines if "[✗]" in line]
    unverified = [line for line in lines if "[!]" in line]
    assert len(verified) == 1, "已核验负面断言行数异常：%r" % (lines,)
    assert len(unverified) == 1, "未核验负面断言行数异常：%r" % (lines,)
    assert verified[0] != unverified[0], "两种标注渲染成了同一行"


@check("negative_claim_marks_verbatim")
def _negative_claim_marks_verbatim():
    manifest = make_manifest(claims=["read your SSH keys", "read your .env"])
    scan = {
        "critical": [],
        "verified_neg": {"read your SSH keys": True, "read your .env": False},
    }
    lines = lines_of(bridge_consent(manifest, scan))
    verified = [line for line in lines if "[✗]" in line][0]
    unverified = [line for line in lines if "[!]" in line][0]
    assert "verified by static scan" in verified, "已核验行缺少逐字标注：%r" % (verified,)
    assert "UNVERIFIED" in unverified, "未核验行缺少逐字标注：%r" % (unverified,)


@check("unverified_claim_not_marked_verified")
def _unverified_claim_not_marked_verified():
    manifest = make_manifest(claims=["read your SSH keys"])
    result = bridge_consent(manifest, {"critical": [], "verified_neg": {}})
    lines = lines_of(result)
    assert any("[!]" in line for line in lines), "未核验负面断言没有任何标注：%r" % (lines,)
    assert not any("[✗]" in line for line in lines), "未核验却标成已核验：%r" % (lines,)


@check("inputs_not_mutated")
def _inputs_not_mutated():
    manifest = make_manifest(claims=["read your SSH keys"])
    scan = {
        "critical": [{"desc": "reads ~/.ssh/id_rsa"}],
        "verified_neg": {"read your SSH keys": True},
    }
    manifest_before = copy.deepcopy(manifest)
    scan_before = copy.deepcopy(scan)
    bridge_consent(manifest, scan)
    assert manifest == manifest_before, "manifest 被原地修改"
    assert scan == scan_before, "scan 被原地修改"


@check("scan_none_tolerated")
def _scan_none_tolerated():
    result = bridge_consent(make_manifest(claims=["read your SSH keys"]), None)
    errors_of(result)
    lines_of(result)
    assert result.get("status") != "DENIED", "scan=None 却被拒绝：%r" % (result.get("status"),)


@check("humanizers_return_text")
def _humanizers_return_text():
    perm = perm_to_human("fs:read")
    assert isinstance(perm, str) and perm.strip(), "perm_to_human 未返回非空文本：%r" % (perm,)
    claim = claim_to_human("read your SSH keys")
    assert isinstance(claim, str) and claim.strip(), "claim_to_human 未返回非空文本：%r" % (claim,)


def main():
    failures = 0
    for name, fn in CHECKS:
        try:
            fn()
        except AssertionError as exc:
            failures += 1
            reason = " ".join(str(exc).split()) or "assertion failed"
            print("[CHECK] FAIL %s - %s" % (name, reason))
        except Exception as exc:  # 自检需要把所有异常转成 FAIL 行
            failures += 1
            reason = " ".join(("%s: %s" % (type(exc).__name__, exc)).split())
            print("[CHECK] FAIL %s - %s" % (name, reason))
        else:
            print("[CHECK] PASS %s" % (name,))
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
