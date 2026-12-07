"""给 `synthesize` 串上 `segment_measure_all` 参数。

    python tools/_wire-measure-all.py

为什么写脚本不用 `python -c`：PowerShell 的 here-string 会把反引号转义吃掉
（本会话已经栽过好几次），凡是带换行符的替换一律走文件。
"""
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')
E = Path(r'E:\工作\01_业务\【汐构科技】\客户跟进\AI闪光点\app\fusion\engine.py')

NL = '\n'
REPS = [
    ("               split_segments=False, segment_retries=1):",
     "               split_segments=False, segment_retries=1,"
     + NL + "               segment_measure_all=False):"),

    ("                                     count_brief=count_brief, segment_retries=segment_retries)",
     "                                     count_brief=count_brief, segment_retries=segment_retries,"
     + NL + "                                     segment_measure_all=segment_measure_all)"),

    ("                          protocol=None, with_skeleton=True, count_brief=False,"
     + NL + "                          segment_retries=1):",
     "                          protocol=None, with_skeleton=True, count_brief=False,"
     + NL + "                          segment_retries=1, segment_measure_all=False):"),

    ("    diagnostics = {'mode': 'split_segments', 'segment_retries': segment_retries,"
     + NL + "                   'blocks': [], 'calls': 0, 'retries': 0}",
     "    diagnostics = {'mode': 'split_segments', 'segment_retries': segment_retries,"
     + NL + "                   'measure_all': bool(segment_measure_all),"
     + NL + "                   'blocks': [], 'calls': 0, 'retries': 0}"
     + NL + "    failed_blocks = []"),
]


def main() -> int:
    src = E.read_text(encoding='utf-8')
    for a, b in REPS:
        if b in src:
            print('  已接好（跳过重复）:', a.strip().splitlines()[0][:52])
            continue
        if a not in src:
            print('ANCHOR MISS:', a.strip().splitlines()[0][:60])
            return 1
        src = src.replace(a, b, 1)
        print('  已接上:', a.strip().splitlines()[0][:52])
    E.write_text(src, encoding='utf-8')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
