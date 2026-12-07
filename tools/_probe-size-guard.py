"""size-break-curve 的废档守卫自检。

    python tools/_probe-size-guard.py

「守卫写了但从没响过」等于没有守卫。这里直接拿真实的骨架数量喂给
守卫的那段判断，确认它会对**要求数为 0 的档**硬拒绝。

背景：第一版有 `reviews` 档，而本 packet 的 `rule_directions.suggestions`
是空的 → 要求数 0 → 模型正确回了 24 字符 `{}`。不查要求数的话，
「24 字符 + legal=True」看起来就像「压小输出就成功」——
**那正是本实验要防的陷阱。**
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.fusion.engine import inspect_packages, skeleton   # noqa: E402

# 与 size-break-curve.py 里的守卫判断**逐字一致**
def dead_arms(arms, need):
    return [name for name, (_w, _k, want) in arms.items()
            if want > 0 and need[_k] < want]


def main() -> int:
    def loc(n):
        for f in ('skillhub-skill', 'app/examples'):
            p = ROOT / f / n
            if (p / 'SKILL.md').exists():
                return p
        raise SystemExit(n)

    pre = skeleton(inspect_packages(loc('ast-static-scan-arch'),
                                    loc('device-key-attestation'),
                                    goal='把静态分析里的证据链方法用到设备密钥证明上'))
    need = {s: len(pre.get(s) or []) for s in ('profiles', 'candidates',
                                                'direction_reviews')}
    print('骨架要求数：%s' % need)

    # 本该废的：direction_reviews 要求数是 0，却要求写 1 条
    bad = {'reviews': ('x', 'direction_reviews', 1)}
    # 本该活的
    good = {'one_candidate': ('x', 'candidates', 1),
            'candidates': ('x', 'candidates', 3),
            'profiles': ('x', 'profiles', 2)}

    d1 = dead_arms(bad, need)
    d2 = dead_arms(good, need)
    print('废档判定：%s  （期望 [reviews]）' % d1)
    print('活档判定：%s  （期望 []）' % d2)
    ok = d1 == ['reviews'] and d2 == []
    print('守卫%s' % ('按预期生效' if ok else '**不符合预期**'))
    return 0 if ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
