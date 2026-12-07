# -*- coding: utf-8 -*-
"""38-B3 实机走通宿主：产品 server（真 Workspace）+ ui-dist 同源页面。

    FLASHPOINT_APP_ASSETS=packages/shell/ui-dist \
    python tools/b3-accept-host.py

与 tests/fusion/host.py 同模式，但零合成夹具——真实包路径由验收脚本经 UI
填入，密钥由「数据与偏好 → 调用模型」录入（B3 验收对象本身）。
"""
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import os
os.environ.setdefault('FLASHPOINT_APP_ASSETS', str(ROOT / 'packages' / 'shell' / 'ui-dist'))
from app.fusion.server import make_server, Workspace

with make_server(4399, Workspace()) as host:
    print('B3 accept host ready on 4399 (assets=%s)' % os.environ['FLASHPOINT_APP_ASSETS'], flush=True)
    host.serve_forever()
