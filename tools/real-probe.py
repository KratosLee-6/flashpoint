"""用产品自己的代码路径探测一个真实模型（不打印 key，key 走环境变量）。

    python tools/real-probe.py <模型名> [disabled|enabled]

2026-10-01 智谱 glm-4.7 实测：不带开关 → 推理吃掉 256 token 预算，finish=length；
带 `thinking: disabled` → 2.5 秒 / finish=stop。这就是这个开关存在的全部理由。
"""
import os
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))  # 同目录的 _key
from _key import load_key

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.fusion.engine import probe_model  # noqa: E402

ENDPOINT = 'https://open.bigmodel.cn/api/paas/v4/chat/completions'

if __name__ == '__main__':
    model = sys.argv[1] if len(sys.argv) > 1 else 'glm-4.7'
    thinking = sys.argv[2] if len(sys.argv) > 2 and sys.argv[2] else None
    try:
        out = probe_model(ENDPOINT, model=model, api_key=load_key(),
                          allow_billable_probe=True, thinking=thinking)
        print('[ok] ', model, 'thinking=%s' % thinking, out)
    except Exception as exc:
        print('[FAIL]', model, 'thinking=%s' % thinking, type(exc).__name__, exc)
