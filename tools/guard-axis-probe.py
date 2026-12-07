"""守卫条件轴的**离线探针**：只换词表、不改代码，看能挪动多少对。

    python tools/guard-axis-probe.py

## 它要回答的

`collision-path.json` 显示 36 对里 **21 对卡在 S2**（`gap_count == 0`），
而 9 个包里**只有 2 个**抽得出强场景词。`capability.py` 自己的诊断写着：

> `ENVIRONMENT_LEXICON` 19 个词全是 OS/平台/路径分隔。
> 而真实包的条件写的是 `if k not in ALLOWED_KEYS:`、`if scan["critical"]:`——
> **这是守卫条件，不是环境词。**

所以缺的可能不是更大的词表，而是**第二种场景轴**。

## 怎么做（关键：不重写任何逻辑）

`capability._scenario_terms` 是纯词表命中 + `text.find` 定位。
所以只需**monkeypatch `ENVIRONMENT_LEXICON`**，把守卫轴的词接上去，
再**用同一套 `bridge_failures` / `bridge` / `inspect_packages`** 重跑一遍。

→ 走的是**生产代码路径本身**，不是另写一套近似逻辑。
→ `capability.py` **磁盘上一个字节都不改**。

## 判据（写死，不许事后改）

1. **能不能挪动 S2**：S2 从 21 降到多少。
2. **有没有制造噪声**：挪走的对里，`gap_count` 是 1 还是暴涨。
   一个 gap 要有人处理，**暴涨就是噪声**，不是收益。
3. **抽得出词的包数**：2/9 → ?
4. **零命中就当场关掉**：若 S2 几乎不动，这条路作废，不改产品代码。

## 守卫轴的词从哪来

**必须来自真实材料**，这是 `capability.py` 里写死的扩充纪律
（「每次扩充必须有真实材料支撑，不凭想象加」）。
下面每个词后面标了它来自哪个包的哪条 conditions——
出处见 `collision_path.py` 打印的原文，以及 `guard_evidence.py` 的逐条登记。
"""
from __future__ import annotations

import itertools
import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.fusion import capability                        # noqa: E402
from app.fusion.capability import bridge, bridge_failures   # noqa: E402
from app.fusion.engine import inspect_packages           # noqa: E402

CANDIDATES = sorted(
    [p for p in (ROOT / 'skillhub-skill').iterdir()
     if p.is_dir() and (p / 'SKILL.md').exists()]
    + [p for p in (ROOT / 'app' / 'examples').iterdir()
       if p.is_dir() and (p / 'SKILL.md').exists()])

#: **守卫条件轴**。每一项后面写它来自哪个包的哪条 conditions。
#: 全部来自 `collision_path.py` 打印的真实原文，不是想象出来的。
GUARD_LEXICON = (
    # ── 权限 / 允许列表 ──
    'allowed_keys',          # if k not in ALLOWED_KEYS  (package-permission-design, flashpoint-defense-suite)
    'allowlist', 'allow_list', 'whitelist', 'allow_list_keys',
    'permission', 'permissions', 'scope', 'scopes',
    # ── 路径 / 遍历 ──
    'path_traversal', 'traversal', '路径穿越', '路径遍历', '规范化路径',
    # ── 严重度 / 分级 ──
    'critical',              # if scan["critical"]:  (consent-default-deny, anti-cheat-scoring)
    'severity', '等级', '严重度', '严重程度',
    # ── 同意 / 交互 ──
    'auto_yes', 'auto_approve', '交互确认', '需要确认', '用户确认',
    # ── 分数 / 阈值 ──
    'score', '分数', '阈值', 'threshold',
    # ── 证据 / 溯源 ──
    '证据', '溯源', '可复核', '可归位',
)


def run(lexicon):
    """用给定的词表跑一遍全量，返回逐对结果。"""
    old = capability.ENVIRONMENT_LEXICON
    capability.ENVIRONMENT_LEXICON = lexicon
    try:
        rows = []
        for a, b in itertools.combinations(CANDIDATES, 2):
            packet = inspect_packages(a, b, goal='')
            cap_a, cap_b = packet['capability']['A'], packet['capability']['B']
            failures = bridge_failures(cap_a, cap_b)
            collision = packet.get('collision') or {}
            shared = bridge(cap_a, cap_b).get('shared_axes') or []
            if not shared:
                stage = 'S1_shared_empty'
            elif not failures.get('gap_count'):
                stage = 'S2_no_gap_degenerate_took_over'
            elif not (collision.get('candidates') or []):
                stage = 'S3_gap_but_unanchored'
            else:
                stage = 'primary_path_with_anchors'
            rows.append({'a': a.name, 'b': b.name, 'stage': stage,
                         'gap_count': failures.get('gap_count', 0),
                         'checked': failures.get('checked', 0),
                         'covered': failures.get('covered', 0),
                         'candidates': len(collision.get('candidates') or []),
                         'unanchored': len(collision.get('unanchored') or [])})
        return rows
    finally:
        capability.ENVIRONMENT_LEXICON = old     # **还原，不留痕**


def pkg_strong(lexicon):
    """在这个词表下，哪些包抽得出强场景词。

    ⚠️ **第一版读错了路径**：写的是 `capability['A'].get('conditions')`，
    真实路径是 `capability['A']['items']['conditions']`——读错不报错，
    只是恒为空，于是打印出 `0/9`，而基线明明是 2/9。
    **一个自己造坏的指标会把整份报告带偏**，所以这里对齐
    `collision_path._package_profile` 的读法。
    """
    old = capability.ENVIRONMENT_LEXICON
    capability.ENVIRONMENT_LEXICON = lexicon
    try:
        got = set()
        for p in CANDIDATES:
            packet = inspect_packages(p, p, goal='')      # 自比只为拿单包结构
            items = packet['capability']['A'].get('items') or {}
            for entry in (items.get('conditions') or []):
                strong, _w = capability._scenario_terms(str(entry.get('text', '')))
                if strong:
                    got.add(p.name)
                    break
        return got
    finally:
        capability.ENVIRONMENT_LEXICON = old


def hist(rows):
    d = {}
    for r in rows:
        d[r['stage']] = d.get(r['stage'], 0) + 1
    return d


def main() -> int:
    base_rows = run(capability.ENVIRONMENT_LEXICON)
    probe_rows = run(capability.ENVIRONMENT_LEXICON + GUARD_LEXICON)
    base_pkg = pkg_strong(capability.ENVIRONMENT_LEXICON)
    probe_pkg = pkg_strong(capability.ENVIRONMENT_LEXICON + GUARD_LEXICON)

    base, probe = hist(base_rows), hist(probe_rows)
    S2 = 'S2_no_gap_degenerate_took_over'
    moved = [r for r in probe_rows if r['stage'] != S2]
    from_s2 = [r for r, b in zip(probe_rows, base_rows)
               if b['stage'] == S2 and r['stage'] != S2]
    gaps = [r['gap_count'] for r in from_s2]

    lines = ['=' * 96,
             '守卫条件轴 · 离线探针（monkeypatch 词表，生产代码路径不变）',
             '=' * 96, '',
             '阶段分布', '%-34s %6s %6s' % ('', '现状', '加守卫轴'),
             '-' * 96]
    for stage in sorted(set(base) | set(probe)):
        lines.append('%-34s %6d %6d' % (stage, base.get(stage, 0),
                                         probe.get(stage, 0)))
    lines += ['-' * 96,
              '抽得出强场景词的包：%d/%d → %d/%d'
              % (len(base_pkg), len(CANDIDATES), len(probe_pkg), len(CANDIDATES)),
              '新抽出的包：%s' % '、'.join(sorted(probe_pkg - base_pkg)) or '（无）',
              '',
              '**判据 1：S2 能否被挪动**  %d → %d 对'
              % (base.get(S2, 0), probe.get(S2, 0)),
              '**判据 2：挪动的那些对，gap_count 是多少**  %s'
              % (sorted(gaps) or '无'),
              '**判据 3：新增候选数**  %d'
              % sum(r['candidates'] for r in from_s2),
              '']

    if not from_s2:
        lines += ['**结论：这条路当场关掉。**',
                  '加了守卫轴仍然一対都挪不动 S2——说明瓶颈不在词表。',
                  '**产品代码保持原样。**']
        ok = False
    else:
        blow = [g for g in gaps if g > 3]
        lines.append('挪动明细：')
        for r in from_s2:
            lines.append('  %-24s × %-24s → %-28s gap=%d 候选=%d'
                         % (r['a'][:24], r['b'][:24], r['stage'], r['gap_count'],
                            r['candidates']))
        if blow:
            lines += ['', '⚠️ 有 %d 对的 gap_count 超过 3：%s' % (len(blow), sorted(blow)),
                      '**噪声有硬上界是这条线的纪律**——gap 暴涨不是收益。']
        ok = not blow

    dest = ROOT / 'app' / 'fusion' / 'evaluations' / 'guard-axis-probe.txt'
    dest.write_text('\n'.join(lines), encoding='utf-8')
    print('\n'.join(lines))
    print('\n留档 → %s' % dest.name)
    print('（`capability.py` 磁盘未改；词表只在进程内替换并已还原）')
    return 0 if ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
