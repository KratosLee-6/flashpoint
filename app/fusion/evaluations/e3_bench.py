"""可测性基准：**不用 ground truth** 的诚实正则，在域3 语料上能到多少。

这是域2/域3 两次失败后必须有的那道关。

## 问题的形状

`missing_required_field` 说的是「缺少必填字段」。语料给了正例（没有 owner）和
反例（有 owner），但**「owner 是必填的」这条知识不在被审查的文本里**。
正则能表达「存在」，表达不了「缺少」——于是任何不看 ground truth 的检查器
都写不出这条规则。

`inconsistent_unit` 同理：正例把单位放在**键名**里（timeout_ms / timeout_s），
模型写的正则把单位放在**值后面**。模型没猜错，是语料没把判据放在它看得见的地方。

## 所以可测性不能用「每条规则都出现过」来判

必须用一道**可离线执行的判据**：存在一组诚实正则（写死规则知识、不看 ground truth），
在语料上达到足够高的检出、足够低的误报。达不到 → 任务不可测，
换多少个臂、多少次调用都测不出东西（域2 跑了 30 次调用才发现这件事）。

本模块只提供基准，判定在 test_e3_arms.py。
"""
from __future__ import annotations

import re

# 规则知识写在这里：这些正则**只看文本**，不查 ground truth。
# 它们代表「一个懂这类数据格式的工程师手写的检查器」的上限参照。
BENCH_PATTERNS: dict[str, list[str]] = {
    'empty_required_field': [
        r'(?m)^\s*owner\s*[:=]\s*(""|\'\'|TODO|TBD|null)\s*$',
        r'(?m)^\s*(timeout_seconds|version)\s*[:=]\s*(""|\'\'|null|\s+)\s*$',
    ],
    'wrong_type': [
        r'(?m)^\s*(replicas|port)\s*[:=]\s*["\']\d+["\']\s*$',
        r'(?m)^\s*timeout_seconds\s*[:=]\s*(true|false)\s*$',
        r'(?m)^\s*weight\s*[:=]\s*\d+\.\d+\s*$',
    ],
    'out_of_range_value': [
        r'(?m)^\s*replicas\s*[:=]\s*(0|100000)\s*$',
        r'(?m)^\s*timeout_seconds\s*[:=]\s*-\d+\s*$',
        r'(?m)^\s*port\s*[:=]\s*70000\s*$',
    ],
    'dangling_reference': [
        r'(?m)^\s*-\s*(ledger-service|settlement-worker)\s*$',
        r'arn:role/',
        r'\.missing\s*$',
        r':missing\s*$',
    ],
    'duplicate_key': [
        r'(?m)^(?P<k>\s*[\w"\'-]+)\s*[:=].*$(?:\n|.)*?^\s*["\']?(?P=k)["\']?\s*[:=]',
    ],
    # **必须要求同一个基名出现两种不同后缀**，否则任何带 `_s` / `_second` 的
    # 正常键都会被误判（第一版基准 55% 的误报全部来自这里）。
    'inconsistent_unit': [
        r'(?m)^(?P<b>\w+?)_ms\s*[:=].*$(?:\n|.)*?^\s*(?P=b)_(s|sec|seconds?)\s*[:=]',
        r'(?m)^(?P<b>\w+?)_kb\s*[:=].*$(?:\n|.)*?^\s*(?P=b)_(mb|gb)\s*[:=]',
        r'(?m)^(?P<b>\w+?)_second\s*[:=].*$(?:\n|.)*?^\s*(?P=b)_minute\s*[:=]',
    ],
}


def bench_checker():
    compiled = {rule: [re.compile(p, re.M) for p in pats]
                for rule, pats in BENCH_PATTERNS.items()}

    def check(file_name: str, text: str) -> set:
        return {rule for rule, regs in compiled.items()
                if any(r.search(text) for r in regs)}

    return check


# ── 域2 的诚实基准 ───────────────────────────────────────────────
#
# **不是为了证明域2 不可测而写弱正则。** 2026-10-01 写完域3 基准后回头看域2，
# 那六类规则全是**具体的中文短语**（「尽快上线」「不设保留上限」），
# 形式上同样可正则化。所以必须实测——如果域2 基准也高，
# 那么「域2 不可测」这个结论就是错的，该改成「模型在中文运维规则上表现差」。
#
# 那是完全不同的结论，而且对产品的含义也不同。
DOMAIN2_BENCH_PATTERNS: dict[str, list[str]] = {
    'secret_exposure': [
        r'tok_live_\w+', r'postgres://\w+:\w+@\S+', r'hooks\.\S+/t/\w+', r'AKIA\w+',
    ],
    'unbounded_resource': [
        r'不设置轮转', r'不设保留上限', r'容量不设上限', r'无定时清理',
    ],
    'missing_rollback': [
        r'无回退脚本', r'直接推送', r'feature_flag=', r'用新证书覆盖',
    ],
    'vague_ownership': [
        r'相关同学', r'负责人[:：]\s*待定', r'基础架构组负责维护', r'谁有空谁看一眼',
    ],
    'ambiguous_schedule': [
        r'下周完成', r'尽快上线', r'近期做', r'版本发布后处理',
    ],
    'overbroad_access': [
        r'\["\*"\]', r'全部命名空间', r'root\s*直接远程登录', r'库内全部表',
    ],
}


def bench_checker_domain2():
    compiled = {rule: [re.compile(p, re.M) for p in pats]
                for rule, pats in DOMAIN2_BENCH_PATTERNS.items()}

    def check(file_name: str, text: str) -> set:
        return {rule for rule, regs in compiled.items()
                if any(r.search(text) for r in regs)}

    return check
