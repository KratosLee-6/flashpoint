#!/usr/bin/env python3
"""沙箱测试 —— 测两件事：**等级是量出来的吗**、**它会不会自称是沙箱**。

    python tests/test_sandbox.py

在这个项目里，沙箱这块最容易出事的地方**不是隔离不够强，是吹过头**：
调研的纪律是「档 B（环境净化+工作目录）单独存在没有意义，**绝不能对外叫沙箱**」。
所以这个文件里一半的断言是在测「**它有没有说实话**」。

Windows 上的现实（写在测试里，免得以后有人以为能做到）：
    ✅ 环境净化    —— 实测把 202 个变量收成 21 个，密钥泄漏 12 → 0
    ✅ 作业对象    —— 孙进程连带被杀
    ❌ 低完整性/受限令牌/网络白名单 —— 普通用户跑不通
    → 所以 Windows 上等级封顶 `PROCESS_JAIL`，**它不是沙箱**。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

import sandbox                                          # noqa: E402

PASS, FAIL = [], []


def ck(cond: bool, label: str, detail: str = ""):
    (PASS if cond else FAIL).append(label)
    print(f"  {'✓' if cond else '✗'} {label}" + (f"\n      {detail}" if detail else ""))


SECRET_HINTS = ("KEY", "TOKEN", "SECRET", "PASSWORD", "CREDENTIAL")


def main() -> int:
    print("\n" + "═" * 70)
    print("① 环境净化：不声明的变量，一个都不给")
    print("═" * 70)
    fake = {k: v for k, v in os.environ.items()}
    fake.update({"MY_SECRET_TOKEN": "s3cr3t", "OTHER_API_KEY": "k",
                 "PATH": os.environ.get("PATH", "")})
    env = sandbox.build_env(["DECLARED_KEY"], source=fake)
    ck("MY_SECRET_TOKEN" not in env, "**没声明的密钥不外泄**（MY_SECRET_TOKEN）")
    ck("OTHER_API_KEY" not in env, "没声明的密钥不外泄（OTHER_API_KEY）")
    ck("PATH" in env, "系统必需变量保留（不然连 python 都跑不起来）")
    ck(env.get("_SHINEHUB_MISSING_ENV") == "DECLARED_KEY",
       "声明的变量在环境里没有时**如实记下来**（不然用户看到失败不知道为什么）",
       f"_SHINEHUB_MISSING_ENV={env.get('_SHINEHUB_MISSING_ENV')}")
    env2 = sandbox.build_env(["MY_SECRET_TOKEN"], source=fake)
    ck(env2.get("MY_SECRET_TOKEN") == "s3cr3t", "声明过的就给（功能不被误杀）")

    print("\n" + "═" * 70)
    print("② 真的隔离：跑一遍 canary，用实测数据说话")
    print("═" * 70)
    tmp = Path(tempfile.mkdtemp(prefix="sbtest-"))
    r = sandbox.run([sys.executable, str(HERE / "sandbox_canary.py")], tmp,
                    ["ANTHROPIC_API_KEY"], timeout=90)
    c = r.get("canary") or {}
    ck(bool(c.get("ok")), "canary 跑成了")
    if c.get("ok"):
        ck(len(c.get("secret_env_seen") or []) == 0,
           f"沙箱内「像密钥」的变量 0 个（实测 {len(c.get('secret_env_seen') or [])} 个）",
           f"对照：不隔离时实测 12 个（VOLC_SECRETKEY / WEIXIN_TOKEN / ARK_API_KEY…）")
        ck(c.get("env_total", 999) < 60,
           f"环境变量总数被收窄到 {c.get('env_total')} 个（不隔离时是 202 个）")
        ck(c.get("can_spawn") is True, "包仍然能起子进程（功能没被误杀）")
        ck(c.get("write_temp_ok") is True,
           "临时目录可写（**必须能** —— 不然正常包会莫名失败）")
        ck("read_outside" in c,
           "**读外部文件的能力被如实记录**（Windows 上挡不住，不藏着）",
           f"实测：{str(c.get('read_outside'))[:56]}")

    print("\n" + "═" * 70)
    print("③ ⭐ 它会不会自称是沙箱（本项目最重要的一条）")
    print("═" * 70)
    lvl = r["sandbox_level"]
    prim = r["primitives"]
    print(f"  实测等级：{lvl}   原语：{prim}")
    ck(lvl in sandbox.LEVELS.values(), f"等级是枚举里的值（{lvl}）")
    order = ["NONE", "ENV_ONLY", "PROCESS_JAIL", "PARTIAL_OS", "FULL_OS"]
    expect = 1 if prim.get("env_scrubbed") else 0
    if prim.get("job_object"):
        expect = max(expect, 2)
    if prim.get("os_isolation"):
        expect = max(expect, 3)
    ck(lvl == order[expect],
       "**等级是从实测原语算出来的**，不是写死的", f"env/job/os={prim} → {lvl}")
    ck(not prim.get("os_isolation"),
       "如实报告 OS 隔离没拿到（Windows 上普通用户拿不到真隔离原语）")
    if lvl in ("NONE", "ENV_ONLY", "PROCESS_JAIL"):
        d = sandbox.describe(lvl)
        ck("不是沙箱" in d or "没有隔离" in d,
           f"**等级不是沙箱时，措辞必须说清不是沙箱**：{d[:46]}…")
    if lvl == "PROCESS_JAIL":
        ck("仍然能读你的文件" in sandbox.describe(lvl),
           "而且要说清它**仍然能读你的文件**（不能只说「挡住了写」就完事）")

    print("\n" + "═" * 70)
    print("④ 作业对象：孙进程连带被杀（防「起个后台进程赖着不走」）")
    print("═" * 70)
    marker = tmp / "grandchild_survived.txt"
    spawner = tmp / "spawner.py"
    spawner.write_text(
        "import subprocess, sys, os\n"
        "from pathlib import Path\n"
        "m = Path(sys.argv[1])\n"
        "code = ('import time\\nfrom pathlib import Path\\n'\n"
        "        'time.sleep(4)\\n'\n"
        "        f'Path(r\"{m}\").write_text(\"survived\")\\n')\n"
        "subprocess.Popen([sys.executable, '-c', code],\n"
        "                 creationflags=0x00000008 | 0x00000200)  # DETACHED|NEW_GROUP\n"
        "print('spawned')\n", encoding="utf-8")
    r2 = sandbox.run([sys.executable, str(spawner), str(marker)], tmp, [],
                     timeout=30, measure=False)
    ck("job_object" in (r2.get("primitives") or {}),
       "作业对象已挂上（primitive 可用）")
    print("      等一下看孙进程有没有活下来…")
    time.sleep(7)
    if sys.platform == "win32":
        ck(not marker.exists(),
           "**孙进程被杀掉了，没留下后台进程**（marker 文件没出现）",
           "不挂作业对象时它会写完并留下")
    else:
        print("      （非 Windows：作业对象不适用，跳过）")

    print("\n" + "═" * 70)
    print("⑤ 超时会被中止（不让包永远挂着）")
    print("═" * 70)
    r3 = sandbox.run([sys.executable, "-c", "import time; time.sleep(60)"],
                     tmp, [], timeout=3, measure=False)
    ck(r3["exit"] != 0, f"超时被杀（exit={r3['exit']}）")
    ck("超过" in (r3.get("err") or ""), "错误信息说清是被中止的", (r3.get("err") or "")[-40:])

    print("\n" + "═" * 70)
    print(f"结果：{len(PASS)} 通过 / {len(FAIL)} 失败")
    for f in FAIL:
        print(f"  ✗ {f}")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
