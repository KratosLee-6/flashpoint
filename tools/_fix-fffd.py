"""修掉两个文件里的 U+FFFD 替换字符。

    python tools/_fix-fffd.py

背景：写入中文密集文本时丢字符，U+FFFD 出现在 docstring 里。
**结构校验查不出来**——615 个测试全绿，因为坏的是一个注释。
是 `tools/check-source-encoding.py` 抓到的。
"""
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')
ROOT = Path(__file__).resolve().parents[1]

#: (文件, 坏串, 好串)
FIX = [
    ('app/fusion/completeness.py',
     '不看 `finish_reason`，只\ufffd\ufffd内容。',
     '不看 `finish_reason`，只看内容。'),
    ('tools/guard-axis-probe.py',
     '若 S2 几乎不动，这\ufffd\ufffd\ufffd路作废',
     '若 S2 几乎不动，这条路作废'),
]


def main() -> int:
    bad = 0
    for name, before, after in FIX:
        p = ROOT / name
        t = p.read_text(encoding='utf-8')
        if before not in t:
            print('  !! %s：没找到待修串，先看代码' % name)
            bad += 1
            continue
        n = t.count(before)
        p.write_text(t.replace(before, after), encoding='utf-8')
        print('  %-34s 修了 %d 处' % (name, n))
    left = 0
    for name, _b, _a in FIX:
        t = (ROOT / name).read_text(encoding='utf-8')
        left += t.count('\ufffd')
    print('这两个文件里剩余 U+FFFD：%d' % left)
    return 1 if bad or left else 0


if __name__ == '__main__':
    raise SystemExit(main())
