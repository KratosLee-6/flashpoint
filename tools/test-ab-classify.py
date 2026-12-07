"""`ab-blocksplit.classify` 的强制测试。

    python tools/test-ab-classify.py

## 为什么要有

第一版的判据顺序是错的：

    json_syntax      ← 认 "…not one this product repairs…"
    …
    segment_rejected ← 认 "仍未通过本地确定性校验"

而分段失败的 `issues` 里**常常**含 `parse_lenient` 的那句话，
于是**段级失败被归成整份模式的 JSON 语法失败**——两种机制混为一谈，
A/B 的读数直接作废。

所以下面第一条测试专门钉住这个顺序：**带 JSON 文案的段级失败必须判
`segment_rejected`，绝不能判 `json_syntax`。**
"""
from __future__ import annotations

import importlib.util
import unittest
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')
ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    'absplit', ROOT / 'tools' / 'ab-blocksplit.py')
M = importlib.util.module_from_spec(spec)
spec.loader.exec_module(M)
classify = M.classify


def main() -> int:
    cases = [
        # (消息, 期望分类, 为什么要有这条)
        ('FusionError: 分段 profiles:A 经 2 次尝试仍未通过本地确定性校验：'
         'Invalid or ambiguous JSON, and the defect is not one this product repairs',
         'segment_rejected',
         '段级失败 + JSON 文案 —— **必须**判 segment_rejected，不能被 json_syntax 抢走'),

        ('FusionError: 分段 candidates:0 经 1 次尝试仍未通过本地确定性校验：'
         'profiles[profiles:A].capabilities[0].evidence[0]：quote 不是该行号区间内的逐字原文',
         'segment_rejected',
         '段级校验引文失败'),

        ('FusionError: 分段未通过本地确定性校验的块：profiles:A(2 次)、candidates:0(2 次)',
         'segment_rejected',
         '测量模式跑完全部块之后的汇总报错'),

        ('FusionError: Invalid or ambiguous JSON, and the defect is not one this '
         'product repairs（完整性：incomplete_mid_document；json 判定：…）',
         'json_syntax',
         '整份模式的 JSON 语法失败 —— 不含分段字样，不该被抢成 segment_rejected'),

        ('FusionError: JSON repaired but then rejected by the strict checks: '
         'Duplicate JSON key', 'json_strict', '整份模式的严格校验拒绝'),

        ('FusionError: 方案结构与约定不符（result）：缺少 无；多出 [\'x\']',
         'shape', '形状不符'),

        ('FusionError: Model connection/timeout/encoding failure; '
         'no automatic retry', 'timeout', '传输失败'),
    ]
    bad = 0
    for msg, want, why in cases:
        got = classify(msg)
        ok = got == want
        bad += 0 if ok else 1
        print('%-4s %-16s 期望=%-16s  %s'
              % ('OK' if ok else 'FAIL', got, want, why))
        if not ok:
            print('      消息: %s' % msg[:100])
    print('\n通过 %d / %d' % (len(cases) - bad, len(cases)))
    return 0 if bad == 0 else 1



class QuotaCategoryTests(unittest.TestCase):
    """供应商计费/限流必须单列 quota——2026-10-07 libai A/B 实测 7 轮 429 被记成 other。"""

    def test_quota_messages_are_classified_as_quota(self):
        for message in ('额度不足或被限流（服务商侧计费/配额问题）；服务商说明：余额不足或无可用资源包,请充值。（HTTP 429）',
                        '额度不足或被限流；服务商说明：该模型当前访问量过大，请您稍后再试（HTTP 429）'):
            self.assertEqual(M.classify(message), 'quota')

    def test_quota_checked_before_segment(self):
        self.assertEqual(M.classify('额度不足（HTTP 429）仍未通过本地确定性校验'), 'quota')


if __name__ == '__main__':
    raise SystemExit(main())