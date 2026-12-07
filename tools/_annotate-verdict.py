"""给留档里那句错的判读加更正戳——**保留原值**，不静默改写。

    python tools/_annotate-verdict.py

实测事故：tools/probe-toolcall.py 第一版把判读按 outcome=='called' 筛选，
而成功路径的 outcome 记的是 'ok'，于是 3/3 成功被判成
「三次都没有产出 tool_call——M3 上的 tools 通道也不用」，
**与同一份文件里的 records 直接矛盾**。

数据是好的（3/3 都拿到了 arguments 且全部合 schema），坏的是判读那一行。
所以：原值留着，旁边加更正。
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')
ROOT = Path(__file__).resolve().parents[1]
TOOLS = Path(__file__).resolve().parent
DEST = ROOT / 'app' / 'fusion' / 'evaluations' / 'toolcall-probe.json'

# 复用探针里的判读函数，保证「更正」用的是同一份逻辑
spec = importlib.util.spec_from_file_location('probe_toolcall',
                                              TOOLS / 'probe-toolcall.py')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


def main() -> int:
    if not DEST.is_file():
        print('找不到留档：%s' % DEST)
        return 1
    data = json.loads(DEST.read_text(encoding='utf-8'))
    if data.get('verdict_note'):
        print('已有更正戳，不重复写。')
        print('正确判读：%s' % data.get('verdict_corrected'))
        return 0

    correct = mod.verdict_for(data['records'])
    data['verdict_corrected'] = correct
    data['verdict_note'] = (
        '⚠️ 上面 verdict 字段是第一版的判读，**它是错的**：'
        '按 outcome==\'called\' 筛选，而成功路径的 outcome 记的是 \'ok\'，'
        '于是把 3/3 成功判成了「通道不可用」，与同一份文件的 records 矛盾。'
        'records（模型原始返回的判读结果）是好的，错的只是那一句总结。'
        '判读逻辑已改为按「有没有拿到 arguments」筛选，并加了'
        '「判读与数据不一致就硬失败」的自检。'
        '复算命令：python tools/probe-toolcall.py --replay '
        'app/fusion/evaluations/toolcall-probe.json')
    DEST.write_text(json.dumps(data, ensure_ascii=False, indent=2),
                    encoding='utf-8')
    print('已在留档加更正戳。')
    print('原判读（保留）：%s' % data['verdict'])
    print('正确判读：%s' % correct)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
