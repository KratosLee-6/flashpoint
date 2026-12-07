#!/usr/bin/env python3
"""两个引擎对比 —— 用数据证明 AST 比正则好，而不是靠嘴说。

    python scan/compare_engines.py

为什么要建这个：**换引擎这种事最容易被"感觉变好了"糊弄过去。**
跑一遍，三个数字摆出来，好坏自己说话。

三个指标：
  ① bogus（伪值）—— 把模式/编码当成路径。这是正则的**结构性误报**，
     补规则补不掉。AST 应该恒为 0。
  ② unresolved（解析不出）—— 越高说明越没用；但**不是越低越好**：
     把解析不出的硬猜成路径，比老实说"不知道"更糟（会误报越界）。
  ③ 越界命中 —— 坏包该抓到的有没有抓到（漏报比误报严重，但误报赶走作者）
"""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import permissions as perm   # noqa: E402

# 正则引擎的典型误报签名：这些值是**模式串 / 编码名**，不是路径
BOGUS_SIGNS = {
    "rb", "wb", "r", "w", "a", "rt", "wt", "rb+", "wb+", "ab", "x", "w+", "r+",
    "utf-8", "utf8", "gbk", "gb2312", "ascii", "latin-1", "utf-16",
    "ignore", "strict", "replace",
}
TARGETS = [
    ("干净包 huayu-eval", HERE.parent / "packs" / "huayu-eval"),
    ("越界包 overreach-skill", HERE / "testdata" / "overreach-skill"),
    ("恶意包 evil-skill", HERE / "testdata" / "evil-skill"),
]


def stats_for(root: Path, engine: str) -> dict:
    uses = perm.extract_usages(root, engine=engine)
    bogus = [u for u in uses if u["value"] in BOGUS_SIGNS]
    return {
        "total": len(uses),
        "resolved": len([u for u in uses if u["resolvable"]]),
        "unresolved": len([u for u in uses if not u["resolvable"]]),
        "bogus": bogus,
    }


def main() -> int:
    print("═" * 76)
    print("引擎对比：regex（旧）vs ast（新）")
    print("═" * 76)

    bad = 0
    for label, root in TARGETS:
        if not root.is_dir():
            print(f"\n{label}：目录不存在，跳过")
            continue
        r = stats_for(root, "regex")
        a = stats_for(root, "ast")
        print(f"\n{'─' * 76}\n{label}\n{'─' * 76}")
        print(f"  {'指标':<16}{'regex':>10}{'ast':>10}   说明")
        print(f"  {'能力点总数':<16}{r['total']:>10}{a['total']:>10}")
        print(f"  {'解析成功':<16}{r['resolved']:>10}{a['resolved']:>10}")
        print(f"  {'解析不出':<16}{r['unresolved']:>10}{a['unresolved']:>10}")
        print(f"  {'伪值(模式当路径)':<14}{len(r['bogus']):>10}{len(a['bogus']):>10}"
              f"   ← AST 必须为 0")
        if r["bogus"]:
            vals = sorted({u["value"] for u in r["bogus"]})
            print(f"      regex 抓出的伪值：{vals}")
            print(f"      样例：{r['bogus'][0]['file']}:{r['bogus'][0]['line']}  "
                  f"{r['bogus'][0]['evidence'][:60]}")
        if a["bogus"]:
            print(f"      ✗ **AST 竟然也有伪值**：{sorted({u['value'] for u in a['bogus']})}")
            bad += 1

        if len(a["bogus"]) == 0 and len(r["bogus"]) > 0:
            print(f"      ✓ AST 消除了全部 {len(r['bogus'])} 个结构性误报")

    print(f"\n{'═' * 76}")
    print("接下来看越界抓没抓到（换个角度：跑完整 check）")
    print("═" * 76)
    import json
    for label, root in TARGETS:
        mf = root / "manifest.json"
        if not mf.is_file():
            continue
        man = json.loads(mf.read_text(encoding="utf-8"))
        f, st = perm.check(root, man)
        viol = [x for x in f if x["check"] == "permission-violation"]
        unres = [x for x in f if x["check"] == "permissions-unresolved"]
        # **两种"解析不出"要分开看**：soft（参数/循环变量）是正常写法，
        # 报成 medium 就变成噪音。只有 hard 才值得人看一眼。
        unres_hard = [x for x in unres if x["severity"] == "medium"]
        unres_soft = [x for x in unres if x["severity"] == "low"]
        over = [x for x in f if x["check"] == "permission-overbroad"]
        print(f"\n  {label}")
        print(f"    越界(critical) {len(viol)}   "
              f"解析不出-需看(medium) {len(unres_hard)}   "
              f"解析不出-正常(low) {len(unres_soft)}   "
              f"声明过宽(low) {len(over)}")
        for v in viol:
            print(f"      🛑 {v['cap']:9s} = {v['value']:<42s} {v['file']}:{v['line']}")
        if unres_hard:
            print(f"      ⚠ 值得看的：{[u['value'] for u in unres_hard][:6]}")

    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
