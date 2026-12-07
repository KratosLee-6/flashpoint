"""给每一份证据留档盖上「产出于哪一版代码」的戳。

    from _evidence_stamp import stamp
    payload = stamp({'rounds': 8, ...})

## 为什么必须有它

2026-10-04 一天之内算法改了六轮（frontmatter 剔除、词表白名单、退化路径回落判据、
骨架接线、JSON 容错、归位记账键摘除），而 `evaluations/` 里 57 份留档
**没有一份记录自己是哪一版产出的**（审计见 `EVIDENCE-AUDIT.txt`）。

后果很具体：下一个读留档的人（或 agent）会**把旧数字当新结论引用**——
而「引用历史记录而不当场实测」正是本项目反复吃亏的形态。

**所以新的留档一律自带出处。** 旧留档不删（删证据比留过期证据危险得多），
改由 `EVIDENCE-INDEX.md` 标取代关系。

## 戳里有什么

- `git_commit`：产出时的 HEAD（短 sha）
- `git_dirty`：工作区**当时**是否有未提交改动——
  脏工作区产出的数字，**严格说不可引用**，因为别人复现不出来
- `generated_at`：ISO 时间
- `algorithm_fingerprint`：算法层关键文件的内容哈希。
  **算法文件一改，指纹就变**，于是「这份数字量的是哪一版算法」永远查得到。
"""
from __future__ import annotations

import hashlib
import subprocess
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

#: 参与指纹的算法层文件——**改动它们就改变了算法行为**。
ALGORITHM_FILES = (
    'app/fusion/capability.py',
    'app/fusion/collide.py',
    'app/fusion/contract.py',
    'app/fusion/engine.py',
    'app/fusion/json_repair.py',
    'app/fusion/skeleton.py',
    'app/fusion/evidence_reanchor.py',
    'app/fusion/collide.py',
    'app/fusion/spark.py',
)


def _git(*args):
    try:
        return subprocess.run(['git', '-C', str(ROOT)] + list(args),
                              capture_output=True, text=True, timeout=30).stdout.strip()
    except Exception:
        return ''


def algorithm_fingerprint() -> str:
    """算法层关键文件内容的联合哈希。

    **算法一改，指纹就变**——这是判断「某份数字量的是哪一版算法」的可靠依据，
    比人记 commit 靠得住。
    """
    h = hashlib.sha256()
    for rel in sorted(set(ALGORITHM_FILES)):
        path = ROOT / rel
        h.update(rel.encode('utf-8'))
        h.update(path.read_bytes() if path.exists() else b'')
    return h.hexdigest()[:16]


def stamp(payload: dict) -> dict:
    """给留档字典加上 `provenance`。**不改动它原有的键。**"""
    payload = dict(payload)
    payload['provenance'] = {
        'generated_at': datetime.now(timezone.utc).isoformat(timespec='seconds'),
        'git_commit': _git('rev-parse', '--short', 'HEAD'),
        # ⚠️ **脏工作区产出的数字严格说不可引用**——别人复现不出来。
        # 记下来是为了让后来的人知道「这份数字当时带着未提交的改动」。
        'git_dirty': bool(_git('status', '--porcelain')),
        'algorithm_fingerprint': algorithm_fingerprint(),
    }
    return payload
