"""离线回放：假设「模型漏抄 locally-computed 的 gap」是唯一阻塞项——验证它。

    python tools/replay-gap-hypothesis.py

## 假设

`validate_result` 要求 `profile.missing` **逐字包含** `effective_gaps[parent]`，
而后者是本地算出的英文句子：

    'Context coverage A: 0 omitted text files, 1 unparsed files, 0 excluded entries.'

同一个字符串**已经**由引擎放进 `result.coverage_gaps` 里报给用户了，
所以这条要求是**重复要求 + 转写要求**——测的是模型会不会抄，不是会不会判断。

## 本脚本做什么

对已存的失败样本**离线重放**产品链路，两种形态各跑一遍：
  A. 原样            —— 复现失败
  B. 本地把 gap 填进 profile.missing 后 —— 看还过不过

**不发任何模型请求**，纯本地。

## 判据

- 若 B 把「唯一失手的那一条」消掉且**不引出新的失败**，假设成立。
- 若 B 之后仍在同一处失败，假设不成立（那就是模型没写全别的），
  这一点比「假设成立」更有价值——**别在没验之前就改契约**。
"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.fusion.completeness import classify                # noqa: E402
from app.fusion.context import effective_gaps              # noqa: E402
from app.fusion.contract import validate_result             # noqa: E402
from app.fusion.engine import (inspect_packages, skeleton, _reanchor,   # noqa: E402
                               _text_files)
from app.fusion.json_repair import parse_lenient             # noqa: E402
from app.fusion.packages import FusionError                 # noqa: E402
from app.fusion.skeleton import assemble, fill_evidence_hashes   # noqa: E402

EVAL = ROOT / 'app' / 'fusion' / 'evaluations'
STEM = sys.argv[1] if len(sys.argv) > 1 else 'deep-cb'
PAIR = ('ast-static-scan-arch', 'device-key-attestation')
GOAL = '把静态分析里的证据链方法用到设备密钥证明上'


def run(text, packet, fill_gaps):
    parsed, _ = parse_lenient(text)
    a, _asm = assemble(skeleton(packet), parsed)
    _reanchor(a, packet)
    fill_evidence_hashes(a, _text_files(packet))
    if fill_gaps:
        gaps = effective_gaps(packet)
        for p in a['profiles']:
            miss = p.setdefault('missing', [])
            for g in gaps.get(p['parent'], []):
                if g not in miss:
                    miss.append(g)
            # 有 missing 就必须是 partial——这条是契约的下一层约束
            if miss and p.get('coverage') != 'partial':
                p['coverage'] = 'partial'
    validate_result(a, packet)
    return a


def main() -> int:
    packet = inspect_packages(ROOT / 'skillhub-skill' / PAIR[0],
                              ROOT / 'skillhub-skill' / PAIR[1], goal=GOAL)
    pre = skeleton(packet)
    files = sorted(EVAL.glob(STEM + '-r*.full.txt'))
    lines = ['=' * 88,
             '离线回放：「漏抄本地 gap」是不是唯一阻塞项',
             '样本：%s-r*.full.txt（%d 份）' % (STEM, len(files)),
             '=' * 88, '']
    n_a_ok = n_b_ok = tested = 0
    for p in files:
        text = p.read_text(encoding='utf-8')
        if classify(text, pre).verdict != 'complete':
            lines.append('%-28s 跳过：合同形状不全' % p.name[-28:])
            continue
        tested += 1
        rec = {'file': p.name}
        try:
            run(text, packet, fill_gaps=False)
            rec['a'] = '过'
            n_a_ok += 1
        except FusionError as exc:
            rec['a'] = str(exc)[:70]
        try:
            res = run(text, packet, fill_gaps=True)
            rec['b'] = '过'
            n_b_ok += 1
        except FusionError as exc:
            rec['b'] = str(exc)[:70]
        lines.append('%-28s' % p.name[-28:])
        lines.append('    原样      : %s' % rec['a'])
        lines.append('    本地补 gap: %s' % rec['b'])
        if rec['b'] == '过':
            lines.append('    → 候选 %d 条，coverage: %s'
                         % (len(res['candidates']),
                            [p2['coverage'] for p2 in res['profiles']]))
    lines += ['', '-' * 88,
              '进入回放的样本 %d 份' % tested,
              '原样通过 %d 份' % n_a_ok,
              '本地补 gap 后通过 %d 份' % n_b_ok, '']
    if n_b_ok > n_a_ok:
        lines += ['**假设成立**：本地补上 `effective_gaps` 之后，多出来的样本过了验收链。',
                  '而且这不是「放宽校验」——契约照旧要求这些 gap 必须在 `missing` 里，',
                  '只是**由本地提供**，与 `sha256` 那次同一形态：',
                  '值来自本地真实计算，模型不需要、也不该逐字转写它。']
    else:
        lines += ['**假设不成立**（或样本不足）。补上 gap 之后并没有多通过。',
                  '**不要据此改契约**——本文件的存在就是为了拦住这种改动。']

    out = '\n'.join(lines)
    dest = EVAL / (STEM + '-gap-hypothesis.txt')
    dest.write_text(out, encoding='utf-8')
    print(out)
    print('\n留档 → %s' % dest.name)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())