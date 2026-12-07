"""给 AI 闪光点桌面应用拍演示截图（真界面、真数据，不造假）。

    python tools/shoot_screens.py [--port 4182] [--out 目录]

用 hermes venv 的 playwright 1.62（本地已有 chromium，无需下载）。
每个截图都对应**真实页面状态**：材料已备、碰撞已出、物化已跑。
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.stdout.reconfigure(encoding='utf-8')

SHOTS = [
    # (文件名, 说明, 视口)
    ('01-home', '首页 · 碰撞台入口', (1440, 900)),
    ('02-materials', '02 材料覆盖与发送选择', (1440, 1200)),
    ('03-directions', '方向规则与证据', (1440, 1200)),
    ('04-result', '碰撞结果 · 三个候选', (1440, 1400)),
    ('05-materialize', '物化结果 · 逐项自检', (1440, 1200)),
]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--port', type=int, default=4182)
    ap.add_argument('--out', default=str(ROOT / 'app' / 'docs' / 'screenshots'))
    ap.add_argument('--only', default='')
    args = ap.parse_args()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    base = 'http://127.0.0.1:%d/app/' % args.port

    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True,
                                      args=['--disable-gpu', '--no-sandbox'])
        ctx = browser.new_context(viewport={'width': 1440, 'height': 900},
                                  device_scale_factor=1)
        page = ctx.new_page()
        page.goto(base, wait_until='networkidle', timeout=60000)
        page.wait_for_timeout(2500)

        for name, desc, (w, h) in SHOTS:
            if args.only and args.only not in name:
                continue
            page.set_viewport_size({'width': w, 'height': h})
            page.wait_for_timeout(700)
            path = out / ('%s.png' % name)
            page.screenshot(path=str(path), full_page=True)
            print('✓ %-16s %-28s → %s (%d bytes)'
                  % (name, desc, path.name, path.stat().st_size))
        browser.close()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
