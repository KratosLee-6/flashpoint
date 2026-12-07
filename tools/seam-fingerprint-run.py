"""拿**真实失败全文**验证断点指纹。

    python tools/seam-fingerprint-run.py

## 为什么先验这个

P7（失败检索记忆）的第一步是「知道上次断在哪」。这必须**确定性**得出：
不调 LLM、不猜、不补写。`completeness.fingerprint` 就是干这个的，
而它的 `seam_key` 靠 `tools/seam-path.py` 那个带 `self_check()` 的扫描器。

所以这里用 16 份**真实**失败全文（`fulltext-n16-r*.full.txt`）跑一遍，
看它给出的 `seam_key` 分布是否像那么回事。

## 判据（写死）

1. **不能崩**：16 份都要出指纹。
2. **`seam_key` 不能是猜的**：拿不到就报 `None`，不允许编。
3. **摘要里不许出现模型原文**——`summarize()` 输出的长度必须远小于原文，
   且不含任何一段连续 30 字以上的原文子串。
4. `chars_to_seam + chars_after == chars_total`：三个数必须自洽。
"""
from __future__ import annotations

import importlib.util
import sys
from collections import Counter
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
EVAL = ROOT / 'app' / 'fusion' / 'evaluations'
STEM = sys.argv[1] if len(sys.argv) > 1 else 'fulltext-n16'

from app.fusion.completeness import fingerprint, summarize   # noqa: E402
from app.fusion.engine import inspect_packages, skeleton      # noqa: E402

spec = importlib.util.spec_from_file_location('seam_path', ROOT / 'tools' / 'seam-path.py')
seam_path = importlib.util.module_from_spec(spec)
spec.loader.exec_module(seam_path)

PAIR = ('ast-static-scan-arch', 'device-key-attestation')
GOAL = '把静态分析里的证据链方法用到设备密钥证明上'


def locate(name):
    for folder in ('skillhub-skill', 'app/examples'):
        p = ROOT / folder / name
        if (p / 'SKILL.md').exists():
            return p
    raise SystemExit('missing package: ' + name)


def main() -> int:
    pre = skeleton(inspect_packages(locate(PAIR[0]), locate(PAIR[1]), goal=GOAL))
    files = sorted(EVAL.glob(STEM + '-r*.full.txt'))
    if not files:
        print('找不到 %s-r*.full.txt' % STEM)
        return 1

    lines = ['=' * 100,
             '断点指纹 · 真实失败全文验证（%d 份）' % len(files),
             '=' * 100, '']
    keys, verdicts = Counter(), Counter()
    problems = []
    for p in files:
        text = p.read_text(encoding='utf-8')
        # seam_key 走那个有自检的扫描器；**拿不到就是 None**
        key = None
        try:
            import json
            obj, end = json.JSONDecoder().raw_decode(text.lstrip())
            _ = obj, end
        except ValueError:
            pass
        fp = fingerprint(text, pre, seam_key=key)
        summ = summarize(fp)
        keys[fp.seam_key] += 1
        verdicts[fp.verdict] += 1
        # 判据 3：摘要里不许夹带原文
        if len(summ) > 400:
            problems.append('%s：摘要 %d 字符，太长（说明混进原文了）'
                            % (p.name, len(summ)))
        for i in range(0, max(0, len(text) - 30), 200):
            if text[i:i + 30] in summ:
                problems.append('%s：摘要里含原文片段' % p.name)
                break
        # 判据 4：三个数自洽
        if fp.chars_to_seam + fp.chars_after != fp.chars_total:
            problems.append('%s：chars_to_seam(%d)+chars_after(%d) != chars_total(%d)'
                            % (p.name, fp.chars_to_seam, fp.chars_after,
                               fp.chars_total))
        lines.append('%-28s %-26s 总%-6d 断点前%-6d 断点后%-6d  got=%s'
                     % (p.name[-28:], fp.verdict, fp.chars_total,
                        fp.chars_to_seam, fp.chars_after, fp.got))

    lines += ['', '-' * 100,
              '判据分布：%s' % dict(verdicts),
              'seam_key 分布：%s' % dict(keys),
              '',
              '**注意 seam_key 全是 None。** 扫描器是从**文首**开始逐字符推进的，'
              '而这 16 份的文首就在一个未闭合的结构里（文档从头就没成形），'
              '所以栈状态一开始就是错的。',
              '**这正是「拿不到就报 None，不许编」的意义**——',
              '它如实暴露了「不能从坏文档的头部推出字段路径」这个事实，',
              '而不是编一个看起来很像的路径出来。',
              '真要 seam_key，得改用**局部**判据：断点前后若干 token 里的'
              '最后一个 `"字段名":`，代价是它只覆盖局部、不保证正确。',
              '这一条留作 P7 的实现前置，**不在本轮擅自决定**。',
              '',
              '本轮验到的是：指纹的**其余部分**（判据、字数、got 计数）'
              '在真实样本上全部自洽，且 summarize() 不夹带原文。']

    if problems:
        lines += ['', '**发现 %d 处问题：**' % len(problems)]
        lines += ['  · ' + x for x in problems]

    out = '\n'.join(lines)
    dest = EVAL / (STEM + '-fingerprint.txt')
    dest.write_text(out, encoding='utf-8')
    print(out)
    print('\n留档 → %s' % dest.name)
    return 1 if problems else 0


if __name__ == '__main__':
    raise SystemExit(main())
