"""模型为了回答「哪些字要自己写」而被要求做多少**纯复制**。

    python tools/copy-load.py

## 为什么量这个

2026-10-05 抓到四个失败样本，**机制完全一致**：字符串值写到一半被提前闭合，
而且都断在半个词上。r02 那个决定性——

    "sha256":"ecba4d3fb131f3eaf9a1c3d2ba<<<HERE>>>"contribution_b":…

sha256 被截到 **24/64 位**。

也就是说：**我们正在要求模型逐字回抄 64 位十六进制哈希。**
那是**复制**，不是推理——而复制 64 个 hex 恰好是模型最容易滑的地方。
滑了的表现就是「值写到一半、提前闭合」→ JSON 崩。

**而这个任务根本不该交给模型**：本地早就知道每个文件的哈希。

## 本脚本量三件事

1. 一次产出里有多少条 evidence
2. 这些 evidence 的 sha256 **占多少字符**、占全文多少比例
3. 去掉 sha256 之后，模型要写的字符减少多少

判据：如果 sha256 占全文 ≥5%，那它就是**可以整块拿掉的纯复制负担**。
"""
from __future__ import annotations

import glob
import io
import json
import re
import sys
from pathlib import Path

ROOT = Path(r'E:\工作\01_业务\【汐构科技】\客户跟进\AI闪光点')
EVAL = ROOT / 'app' / 'fusion' / 'evaluations'
#: 断点标记在捕获文件里；用它把原文还原出来
MARK = '<<<HERE>>>'
SHA = re.compile(r'"sha256"\s*:\s*"([0-9a-f]*)"')
EVIDENCE = re.compile(r'"evidence"\s*:')


def strip_mark(text: str) -> str:
    return text.replace(MARK, '')


def analyse(path: Path) -> dict | None:
    raw = path.read_text(encoding='utf-8')
    if MARK not in raw:
        return None
    text = strip_mark(raw)
    shas = SHA.findall(text)
    return {
        'file': path.name,
        'total_chars': len(text),
        'evidence_arrays': len(EVIDENCE.findall(text)),
        'sha_count': len(shas),
        'sha_chars': sum(len(s) + len('"sha256":"",') for s in shas),
        'sha_full_len': sorted({len(s) for s in shas}),
        'sha_truncated': sum(1 for s in shas if len(s) < 64),
    }


def main() -> int:
    rows = []
    for path in sorted(EVAL.glob('defect-captures-r*.txt')):
        rec = analyse(path)
        if rec:
            rows.append(rec)
    if not rows:
        print('没有带断点标记的捕获样本')
        return 1

    out = ['%-28s %8s %8s %9s %9s %7s %s'
           % ('样本', '总字符', 'evidence', 'sha 条数', 'sha 字符', '占比', 'sha 长度分布/截断数')]
    for r in rows:
        share = r['sha_chars'] / r['total_chars'] if r['total_chars'] else 0
        out.append('%-28s %8d %8d %9d %9d %6.1f%% %s / %d 条被截断'
                   % (r['file'][:28], r['total_chars'], r['evidence_arrays'],
                      r['sha_count'], r['sha_chars'], 100 * share,
                      r['sha_full_len'], r['sha_truncated']))
    tot = sum(r['total_chars'] for r in rows)
    sha = sum(r['sha_chars'] for r in rows)
    trunc = sum(r['sha_truncated'] for r in rows)
    out.append('')
    out.append('合计：全文 %d 字符，其中 sha256 段占 %d 字符 = **%.1f%%**' %
               (tot, sha, 100.0 * sha / tot if tot else 0))
    out.append('被截断（<64 位）的 sha256 共 **%d** 条' % trunc)
    out.append('')
    out.append('判据：占比 ≥5% 即「可整块拿掉的纯复制负担」。')
    (EVAL / 'copy-load.txt').write_text('\n'.join(out), encoding='utf-8')
    print('\n'.join(out))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
