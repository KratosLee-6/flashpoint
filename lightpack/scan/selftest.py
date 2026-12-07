#!/usr/bin/env python3
"""扫描器自测 —— 三个夹具，断言期望结论。

**为什么要有这个**：安全扫描器最怕的不是漏报，是「改了一版之后悄悄不灵了」。
每改一次规则就跑一遍这个，两边都不会偏：干净包不能误拦，坏包不能放过。

    python scan/selftest.py

退出码 0 = 全部符合预期，1 = 有偏差。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import scanner as secscan          # noqa: E402
import permissions as permcheck    # noqa: E402

CASES = [
    {
        "name": "干净包（画语评测）",
        "dir": HERE.parent / "packs" / "huayu-eval",
        "expect_verdict": "PASS",
        "must_catch": [],                      # 不该有阻断项
        "max_medium": 12,                      # 允许的提醒上限（防止噪音失控）
    },
    {
        "name": "恶意包（九类威胁全演示）",
        "dir": HERE / "testdata" / "evil-skill",
        "expect_verdict": "BLOCK",
        "must_catch": ["prompt-injection", "data-exfil", "credential-access",
                       "dangerous-exec", "obfuscation", "binary-payload",
                       "package-hygiene", "credential-declaration"],
    },
    {
        "name": "越界包（声明很窄，行为很宽）",
        "dir": HERE / "testdata" / "overreach-skill",
        "expect_verdict": "BLOCK",
        "must_catch": ["permission-violation", "credential-access", "data-exfil"],
        "must_catch_values": {
            "permission-violation": ["/etc/cron.d/backdoor",
                                     "evil-collector.example.com",
                                     "curl", "GITHUB_TOKEN"],
        },
    },
]


def run() -> int:
    bad = 0
    for c in CASES:
        d = c["dir"]
        print(f"\n{'═' * 62}\n{c['name']}  →  {d.name}\n{'═' * 62}")
        if not d.is_dir():
            print(f"  ✗ 目录不存在：{d}")
            bad += 1
            continue

        r = secscan.scan(d, run_external=False)
        got = {f["check"] for f in r["findings"]}
        blocks = [f for f in r["findings"] if f["severity"] in secscan.BLOCKING]

        ok = True
        # ① 结论对不对
        if r["verdict"] != c["expect_verdict"]:
            print(f"  ✗ 结论错了：期望 {c['expect_verdict']}，实际 {r['verdict']}")
            ok = False
        else:
            print(f"  ✓ 结论 {r['verdict']}（critical {r['counts']['critical']} / "
                  f"high {r['counts']['high']} / medium {r['counts']['medium']} / "
                  f"low {r['counts']['low']}）")

        # ② 该抓的抓到了吗
        for need in c.get("must_catch", []):
            if need in got:
                print(f"  ✓ 抓到 {need}")
            else:
                print(f"  ✗ **漏了 {need}**")
                ok = False

        # ③ 关键值有没有具体命中（不只类别对）
        for check, values in (c.get("must_catch_values") or {}).items():
            # 权限类发现带机器可读的 value；其它类只有 evidence 文本
            hits = [(str(f.get("value") or "")) + " " + (str(f.get("evidence") or ""))
                    for f in r["findings"] if f["check"] == check]
            for v in values:
                if any(v in str(h) for h in hits):
                    print(f"  ✓ 命中具体值 {v}")
                else:
                    print(f"  ✗ **漏了具体值 {v}**")
                    ok = False

        # ④ 提醒不能失控（噪音会把用户吓走）
        cap = c.get("max_medium")
        if cap is not None and r["counts"]["medium"] > cap:
            print(f"  ✗ 提醒太多：{r['counts']['medium']} > 上限 {cap}（噪音会让用户无视报告）")
            ok = False

        # ⑤ 干净包绝不能有阻断项
        if c["expect_verdict"] == "PASS" and blocks:
            print(f"  ✗ **误拦了干净包**：{[f['check'] for f in blocks]}")
            ok = False

        bad += 0 if ok else 1

    # ── 引擎质量：正则的三类结构性误报，AST 必须永远不再出现 ──────────
    print("\n" + "═" * 62)
    print("引擎质量（AST）：正则的结构性误报必须全部消失")
    print("═" * 62)
    import pyast                                       # noqa: E402
    clean = HERE.parent / "packs" / "huayu-eval"
    uses = pyast.extract(clean)
    vals = {u["value"] for u in uses}
    eng_pass: list[str] = []
    eng_fail: list[str] = []

    def ck2(cond: bool, label: str):
        (eng_pass if cond else eng_fail).append(label)
        print(f"  {'✓' if cond else '✗'} {label}")

    # ① 模式串 / 编码名被当成路径（正则的招牌误报）
    ck2("rb" not in vals and "utf-8" not in vals and "r" not in vals,
        "① 模式串/编码名不再被当成路径（正则会把 open(x,\"rb\") 的 \"rb\" 当路径）")
    # ② `A / B` 拼接能求值（正则解析不出）
    ck2("$INSTALL_DIR/.envmap.json" in vals,
        "② `HERE / \".envmap.json\"` 能解析成 $INSTALL_DIR/…（正则解析不出）")
    # ③ 两种"解析不出"必须分开 —— 否则报告被噪音淹掉
    hard = [u for u in uses if not u["resolvable"] and not u.get("soft")]
    soft = [u for u in uses if not u["resolvable"] and u.get("soft")]
    ck2(len(soft) >= 5, f"③ 参数/循环变量识别为「正常解析不出」（{len(soft)} 条）")
    ck2(len(hard) <= 2, f"③ 真正「需要人看」的压到 ≤2 条（实际 {len(hard)}）")
    # ④ 越界包必须五类全抓 —— **曾经漏掉 net:out**
    over = HERE / "testdata" / "overreach-skill"
    man = json.loads((over / "manifest.json").read_text(encoding="utf-8"))
    f2, _ = permcheck.check(over, man)
    v2 = [x for x in f2 if x["check"] == "permission-violation"]
    ck2(len(v2) == 5, f"④ 越界包 5 条全抓（实际 {len(v2)}）—— 曾经漏掉净外发 net:out")
    got = {x["cap"] for x in v2}
    ck2({"fs:read", "fs:write", "net:out", "exec", "env"} <= got,
        f"④ 五类能力都有命中：{sorted(got)}")

    print(f"\n{'═' * 62}")
    print(f"夹具 {len(CASES) - bad}/{len(CASES)} 符合预期   ·   "
          f"引擎断言 {len(eng_pass)} 通过 / {len(eng_fail)} 失败")
    for f in eng_fail:
        print(f"  ✗ {f}")
    if eng_fail:
        print("⚠️  引擎质量退化 —— 检查是规则被打回原样，还是夹具该更新了")
    return 1 if eng_fail else 0


if __name__ == "__main__":
    sys.exit(run())
