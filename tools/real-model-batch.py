#!/usr/bin/env python3
"""真实模型的重复采样：判断某类失败是**新边界**还是**偶发噪声**。

2026-10-01 第 6 次真实调用撞到 `Unsafe package-relative path`，与前五次
「提示词缺边界」不同类。**一次样本分不清**是新的契约边界还是模型偶发写错路径。
正确做法是取分布，不是再猜一条。

    python tools/real-model-batch.py [次数]

key 走环境变量 FLASHPOINT_API_KEY，**不要当命令行参数传**。
每次尝试都会留档（成功与失败都留），并汇总成 JSON。
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
from collections import Counter
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))  # 同目录的 _key
from _key import load_key

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.fusion.engine import inspect_packages, synthesize  # noqa: E402
from app.fusion.packages import FusionError  # noqa: E402

ENDPOINT = 'https://open.bigmodel.cn/api/paas/v4/chat/completions'
MODEL = os.environ.get('FLASHPOINT_MODEL', 'glm-4.7')
THINKING = os.environ.get('FLASHPOINT_THINKING') or 'disabled'
ROOT = Path(__file__).resolve().parents[1]
# 换材料对是为了检验一件可疑的事：契约强制「恰好 A/B/C 三个候选」，
# 模型唯一的选择自由就是**哪个方向认领哪一类**。若换材料后分布仍一模一样，
# 说明 claimed_class 不携带信息——它是结构的产物，不是判断的产物。
PAIRS = {
    'default': ('ast-static-scan-arch', 'device-key-attestation',
                '把静态分析里的证据链方法用到设备密钥证明上'),
    'legal-x-writing': ('consent-default-deny', 'outline-writer',
                        '把默认拒绝的同意机制用到写作大纲的检查上'),
    'anti-cheat-x-permission': ('anti-cheat-scoring', 'package-permission-design',
                                '把反作弊的评分思路用到包权限设计上'),
}
_PAIR = PAIRS[os.environ.get('FLASHPOINT_PAIR', 'default')]


def _locate(name):
    """包散落在 skillhub-skill 与 app/examples 两处，按名字找，别写死目录。"""
    for folder in ('skillhub-skill', 'app/examples'):
        candidate = ROOT / folder / name
        if (candidate / 'SKILL.md').exists():
            return candidate
    raise SystemExit(f'找不到包 {name}')


A, B = _locate(_PAIR[0]), _locate(_PAIR[1])
GOAL = _PAIR[2]

# 把错误归类：同一类重复出现才说明是边界，只出现一次就是噪声。
CATEGORIES = [
    ('evidence_quote', r'Evidence line range or exact quotation'),
    ('unsafe_path', r'Unsafe package-relative path|package-relative'),
    # 2026-10-01 第七批：修复了 artifacts 误用 safe_path 之后，unsafe_path 消失，
    # 暴露出真正的模型侧问题——产出处文件名被写断。**必须单独归类**，
    # 否则它会落进 other，把信息掩盖掉（第七批 3 次全被归成 other）。
    ('artifact_name_truncated', r'Proposed artifact path ends with a dot'),
    ('artifact_unsafe', r'Proposed artifact path is not a plain relative|'
                       r'Proposed artifact path must stay inside|'
                       r'Proposed artifact path uses a reserved'),
    ('direction_reviews', r'Every supplied direction needs exactly one review'),
    ('direction_link', r'adopted/adapted direction of its orientation'),
    ('gap_lock', r'needs_ai_fill must list gaps_to_fill'),
    ('retention_len', r'Invalid array length at .*retention'),
    ('shape', r'Invalid (JSON type|choice|array length|object)|Missing|Unknown|expected|约定必填'),
    ('kind', r'way_of_working|contribution'),
    ('blocked', r'Blocked candidates must explain blockers'),
    ('coverage', r'must be partial|coverage'),
    ('workflow', r'workflow|no_workflow'),
    ('timeout', r'timeout|连接/超时'),
]


def categorise(message: str) -> str:
    for name, pattern in CATEGORIES:
        if re.search(pattern, message, re.IGNORECASE):
            return name
    return 'other'


def main() -> int:
    runs = int(sys.argv[1]) if len(sys.argv) > 1 else 5
    key = load_key()
    if not key:
        print('缺少 FLASHPOINT_API_KEY（不要作为命令行参数传入）')
        return 1

    print(f'模型 {MODEL} · 推理 {THINKING} · 采样 {runs} 次')
    print(f'材料 {A.name} × {B.name}（对组 {_PAIR[0]}）\n', flush=True)
    attempts = []
    for n in range(1, runs + 1):
        started = time.monotonic()
        try:
            packet = inspect_packages(A, B, goal=GOAL)
            out = synthesize(packet, endpoint=ENDPOINT, model=MODEL, api_key=key,
                             timeout=300, thinking=THINKING)
        except FusionError as exc:
            message = str(exc)
            entry = {
                'n': n, 'outcome': 'rejected', 'error': message,
                'category': categorise(message),
                'elapsed_seconds': round(time.monotonic() - started, 1),
            }
            tail = re.search(r'（引用重锚定：修正 (\d+) 处，未能重锚 (\d+) 处', message)
            if tail:
                entry['reanchor_fixed'] = int(tail.group(1))
                entry['reanchor_rejected'] = int(tail.group(2))
            # 修不动的条目及其相似度——这才是真正的卡点，必须逐次留档
            stuck = re.search(r'修不动的是：(.+?)(?:。相似度|$)', message, re.S)
            if stuck:
                entry['reanchor_stuck'] = [x.strip() for x in stuck.group(1).split('；')]
            # 产出处失败要连 purpose 一起带出来：补推断白名单必须按真实措辞补，
            # 不能凭「名字里像 schema」去猜。
            m = re.search(r"(?:Proposed artifact path[^:]*): '([^']*)'", message)
            if m:
                entry['rejected_path'] = m.group(1)
            print(f'  #{n} 拒绝 [{entry["category"]}] {entry["elapsed_seconds"]}s  {message[:90]}')
        except Exception as exc:  # 网络等非契约问题也要留档
            message = f'{type(exc).__name__}: {exc}'
            entry = {'n': n, 'outcome': 'error', 'error': message,
                     'category': 'transport', 'elapsed_seconds': round(time.monotonic() - started, 1)}
            print(f'  #{n} 传输错误 {entry["elapsed_seconds"]}s  {message[:90]}')
        else:
            spark = out.get('spark', {})
            classes = Counter(c['claimed_class'] for c in spark.get('candidates', []))
            # 把「认领依据」也留档：类别已被证明是结构决定的，
            # 那么依据是不是也模板化？这决定五类系统是否只是装饰。
            bases = {c['title']: c['claimed_basis'] for c in spark.get('candidates', [])}
            entry = {
                'n': n, 'outcome': 'accepted',
                'elapsed_seconds': round(time.monotonic() - started, 1),
                'status': out.get('status'),
                'reanchor': out.get('reanchor'),
                'claimed_classes': dict(classes),
                'claimed_bases': bases,
                'candidates_with_risks': spark.get('candidates_with_risks'),
                'value_verified': out.get('value_verified'),
                'verified': spark.get('verified'),
            }
            print(f'  #{n} **通过契约** {entry["elapsed_seconds"]}s  类别分布 {dict(classes)}', flush=True)
            for title, basis in bases.items():
                print(f'        依据 · {title[:26]}：{basis[:96]}', flush=True)
        attempts.append(entry)

    tally = Counter(a['category'] for a in attempts if a['outcome'] != 'accepted')
    accepted = sum(1 for a in attempts if a['outcome'] == 'accepted')
    print(f'\n=== {runs} 次采样结论 ===')
    print(f'  通过契约：{accepted}/{runs}')
    for name, count in tally.most_common():
        repeat = '  ← 重复出现，属真实边界' if count > 1 else '  ← 只出现一次，可能是噪声'
        print(f'  {name:20s} {count} 次{repeat}')

    out_path = Path(os.environ.get('FLASHPOINT_BATCH_OUT', '')) if os.environ.get('FLASHPOINT_BATCH_OUT') else None
    if out_path:
        out_path.write_text(json.dumps({'model': MODEL, 'thinking': THINKING, 'runs': runs,
                                        'pair': [A.name, B.name],
                                        'attempts': attempts}, ensure_ascii=False, indent=2),
                            encoding='utf-8')
        print(f'\n逐次留档已写入 {out_path}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
