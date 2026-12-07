"""给 e2e-sample 接 --count-brief 开关，并让它进入 config_guard 的比对项。

    python tools/_wire-count-brief.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')
F = Path(r'E:\工作\01_业务\【汐构科技】\客户跟进\AI闪光点\tools\e2e-sample.py')

STEPS = [
    # ① 采样函数透传
    ("def one(packet, key: str, n: int, carrier: str = 'json') -> dict:",
     "def one(packet, key: str, n: int, carrier: str = 'json',\n"
     "         count_brief: bool = False) -> dict:"),
    ("                         thinking=THINKING or None, carrier=carrier)",
     "                         thinking=THINKING or None, carrier=carrier,\n"
     "                         count_brief=count_brief)"),
    # ② 命令行开关
    ("    ap.add_argument('--force', action='store_true',",
     "    ap.add_argument('--count-brief', choices=('on', 'off'), default='off',\n"
     "                    help='把契约的数量边界用人话再讲一遍（P1 窄化版，'\n"
     "                         '从 schema 自动生成，默认关闭）')\n"
     "    ap.add_argument('--force', action='store_true',"),
    # ③ 全局标记 + 赋值
    ("carrier_flag = 'json'", "carrier_flag = 'json'\n"
     "count_brief_flag = 'off'"),
    ("    global DEST, skeleton_flag, carrier_flag",
     "    global DEST, skeleton_flag, carrier_flag, count_brief_flag"),
    ("    carrier_flag = args.carrier",
     "    carrier_flag = args.carrier\n"
     "    count_brief_flag = args.count_brief"),
    # ④ 调用点
    ("        rec = one(packet, key, n, args.carrier)",
     "        rec = one(packet, key, n, args.carrier,\n"
     "                   args.count_brief == 'on')"),
    # ⑤ config_guard 比对
    ("    if old.get('carrier') != carrier_flag:\n"
     "        diffs.append('carrier %s → %s' % (old.get('carrier'), carrier_flag))",
     "    if old.get('carrier') != carrier_flag:\n"
     "        diffs.append('carrier %s → %s' % (old.get('carrier'), carrier_flag))\n"
     "    if str(old.get('count_brief', 'off')) != count_brief_flag:\n"
     "        diffs.append('count_brief %s → %s'\n"
     "                     % (old.get('count_brief', 'off'), count_brief_flag))"),
    # ⑥ 留档里记上臂
    ("         'with_skeleton': args.with_skeleton,",
     "         'with_skeleton': args.with_skeleton,\n"
     "         'count_brief': args.count_brief,"),
]


def main() -> int:
    src = F.read_text(encoding='utf-8')
    missed = []
    for before, after in STEPS:
        if after in src:
            continue                     # 已经接过了
        if before not in src:
            missed.append(before.splitlines()[0][:70])
            continue
        src = src.replace(before, after, 1)
    if missed:
        print('以下锚点没找到（脚本可能被改过，先看代码）：')
        for m in missed:
            print('  ·', m)
        return 1
    F.write_text(src, encoding='utf-8')
    print('已接好 %d 处' % len(STEPS))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
