#!/usr/bin/env python3
"""安装确认测试 —— 重点是「这一屏会不会给用户假的安心」。

    python tests/test_consent.py

**为什么这一屏值得单独测**：用户判断不了 `"fs:read": ["~/Pictures/**"]` 危不危险，
但「它不会读你的 SSH 密钥」是**能判断的** —— 所以他会信负面板那一栏。
**那一栏一旦说了谎，比不写更糟。**

2026-09-17 实测踩到过：越界包的代码正在读 `~/.ssh/id_rsa`，
而负面板照样写着「不会读 SSH 密钥」。这个文件就是防止它再犯。
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "scan"))

import consent                                          # noqa: E402
import permissions as perm                              # noqa: E402

PASS, FAIL = [], []


def ck(cond: bool, label: str, detail: str = ""):
    (PASS if cond else FAIL).append(label)
    print(f"  {'✓' if cond else '✗'} {label}" + (f"\n      {detail}" if detail else ""))


def load(root: Path):
    man = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    findings, _ = perm.check(root, man)
    viol = [f for f in findings if f["check"] == "permission-violation"]
    return man, viol


def main() -> int:
    clean = HERE / "packs" / "huayu-eval"
    over = HERE / "scan" / "testdata" / "overreach-skill"

    print("\n" + "═" * 68)
    print("① 同意必须绑「内容哈希」，不是绑包名")
    print("═" * 68)
    h1 = {"a.py": "sha256:" + "1" * 64, "b.py": "sha256:" + "2" * 64}
    h2 = {"a.py": "sha256:" + "1" * 64, "b.py": "sha256:" + "3" * 64}   # 改了一个文件
    d1, d2 = consent.content_digest(h1), consent.content_digest(h2)
    ck(d1 != d2, "内容变一个字节 → 指纹就变")
    ck(consent.content_digest(h1) == d1, "内容不变 → 指纹稳定（可复现）")
    ck(consent.content_digest({}) != d1, "空内容也有独立指纹")
    # 键序不影响
    ck(consent.content_digest({"b": "x", "a": "y"}) ==
       consent.content_digest({"a": "y", "b": "x"}), "与字典键序无关")

    print("\n" + "═" * 68)
    print("② 内容一变，之前的同意作废（这是最容易漏的洞）")
    print("═" * 68)
    tmp = Path(tempfile.mkdtemp(prefix="consent-"))
    C = consent.Consents(tmp / "consents.json")
    ck(C.needs("packA", d1), "没同意过 → 需要问")
    C.grant("packA", d1)
    ck(not C.needs("packA", d1), "同意过同一版 → 不再问")
    ck(C.needs("packA", d2), "**内容变了 → 必须重新问**")
    ck("内容变了" in C.why_reask("packA"), "而且要说清是因为内容变了",
       C.why_reask("packA"))
    ck(C.needs("packB", d1), "另一个包仍需单独问")
    C2 = consent.Consents(tmp / "consents.json")
    ck(not C2.needs("packA", d1), "同意记录真的落盘了（重启后还在）")

    print("\n" + "═" * 68)
    print("③ ⭐ 负面板不许撒谎（本次最重要的一条）")
    print("═" * 68)
    man_o, viol_o = load(over)
    txt_o = consent.describe(man_o, violations=viol_o, checked=True)
    print("  越界包实际抓到：", [f"{v['cap']}={v['value']}" for v in viol_o][:3], "…")
    ck("不会读 SSH 密钥" not in txt_o,
       "**负面板不再说「不会读 SSH 密钥」**（它的代码正是在读）",
       "（修前会写这句 —— 假的安心）")
    ck("不会执行你声明之外的系统命令" not in txt_o,
       "也不说「不会执行系统命令」（它调了 curl）")
    ck("不会连接你声明之外的域名" not in txt_o,
       "也不说「不会连外部域名」（它连了 evil-collector）")
    ck("超出了它自己的声明" in txt_o, "**把越界项顶到最上面**给人看")
    ck("id_rsa" in txt_o, "越界的具体值也列出来（~/.ssh/id_rsa）")

    print("\n" + "═" * 68)
    print("④ 没做静态检测时，负面板一个字都不许说")
    print("═" * 68)
    man_c, viol_c = load(clean)
    txt_nc = consent.describe(man_c, violations=[], checked=None)
    ck("没做静态检测" in txt_nc, "如实说明没做过检测")
    ck("不会读 SSH 密钥" not in txt_nc,
       "**没查过就不许说「不会读密钥」**（不知情时别装）")

    print("\n" + "═" * 68)
    print("⑤ 干净包：负面板可以说，因为逐条核对过")
    print("═" * 68)
    ck(not viol_c, "干净包确实 0 越界（前提真实）")
    txt_c = consent.describe(man_c, violations=[], checked=True,
                             scan={"verdict": "PASS", "blocking_count": 0})
    ck("逐条经过静态检测核对" in txt_c, "负面板标明是核对过的")
    ck("不会读 SSH 密钥、云平台凭据、浏览器数据" in txt_c,
       "干净包可以给这条保证（真的查过）")
    ck("✅ 已过安全扫描" in txt_c, "显示扫描结论")

    print("\n" + "═" * 68)
    print("⑥ 人话翻译 + 一屏不能糊成墙")
    print("═" * 68)
    # 翻译要拿**真的声明了这些路径**的 manifest 测。
    # （画语评测只声明 $INSTALL_DIR，渲染时会跳过，所以它身上看不到「图片」。）
    man_p = {"name": "看图包", "version": "1", "permissions": {
        "fs:read": ["~/Pictures/**"], "fs:write": ["$INSTALL_DIR/**"],
        "net:out": ["api.minimaxi.com"], "exec": [], "env": [], "listen": []}}
    txt_p = consent.describe(man_p, violations=[], checked=True)
    ck("你的「图片」文件夹" in txt_p, "~/Pictures → 你的「图片」文件夹")
    ck("在自己的安装目录里写文件" in txt_p, "$INSTALL_DIR 说成「在自己的安装目录里」")
    ck("调 AI 模型" in txt_p, "已知的 API 域名说清用途")

    lines_c = txt_c.count("\n") + 1
    ck(lines_c <= 30, f"干净包一屏不超过 30 行（实际 {lines_c}）—— 太长用户就不读了")
    ck(txt_c.count("🔑") <= 4,
       f"凭据行收成 ≤4 行（实际 {txt_c.count('🔑')} 行）"
       "—— 直接列 permissions.env 会糊出 10 行，用户看到一墙字就不读了")

    # 危险路径要报警
    man_d = {"name": "危险样本", "version": "1", "permissions": {
        "fs:read": ["~/.ssh/**"], "fs:write": [], "net:out": [], "exec": [],
        "env": [], "listen": []}}
    txt_d = consent.describe(man_d, violations=[], checked=True)
    ck("SSH 密钥" in txt_d and "别的程序拿不到" in txt_d,
       "读到 ~/.ssh 会明确报警（不只是『读文件』）")

    # 陌生的域名要标出来
    man_h = {"name": "陌生域名", "version": "1", "permissions": {
        "fs:read": [], "fs:write": [], "net:out": ["evil.example.com"],
        "exec": [], "env": [], "listen": []}}
    txt_h = consent.describe(man_h, violations=[], checked=True)
    ck("这家域名我们不认识" in txt_h, "陌生域名会标出来")
    ck(consent.risk_count(man_h) >= 1, "风险计数把陌生域名算进去")

    print("\n" + "═" * 68)
    print(f"结果：{len(PASS)} 通过 / {len(FAIL)} 失败")
    for f in FAIL:
        print(f"  ✗ {f}")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
