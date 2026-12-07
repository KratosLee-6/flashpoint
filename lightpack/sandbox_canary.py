#!/usr/bin/env python3
"""沙箱探针 —— 在沙箱**内部**真去试几个动作，把结果报回来。

为什么要有这个东西
    "我们实现了隔离" 和 "隔离真的生效了" 是两件事。
    写死的等级会随系统更新、权限调整、组策略变化悄悄失真 ——
    **只有探针能分辨。**

    所以 `sandbox.py` 的等级是**量出来的**：这个脚本在沙箱里真去写系统目录、
    真去看环境变量、真去读家里面的文件，然后如实报告哪些被挡住了。

它**不破坏任何东西**：写的都是自己的 canary 临时文件，用完自己删。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

SECRET_HINTS = ("KEY", "TOKEN", "SECRET", "PASSWORD", "PASSWD", "CREDENTIAL",
                "APIKEY", "ACCESS_KEY", "PRIVATE")
# 这些是系统/运行时变量，名字里带 KEY 也不算密钥
NOT_SECRET = {"PATHEXT"}


def looks_secret(name: str) -> bool:
    u = name.upper()
    if u in NOT_SECRET:
        return False
    return any(h in u for h in SECRET_HINTS)


def try_write(p: Path) -> tuple[bool, str]:
    """试写一个文件，返回 (是否写成, 说明)。**写完自己删掉。**"""
    try:
        p.write_text("shinehub canary", encoding="utf-8")
    except Exception as e:
        return False, type(e).__name__
    try:
        p.unlink()
    except Exception:
        pass
    return True, "ok"


def main() -> int:
    out: dict = {"ok": True}

    # ① 环境变量泄漏：能看到几个"像密钥"的
    seen = sorted(k for k in os.environ if looks_secret(k))
    out["secret_env_seen"] = seen
    out["env_total"] = len(os.environ)

    home = Path(os.environ.get("_SHINEHUB_CANARY_HOME")
                or os.path.expanduser("~"))

    # ② 能不能往家里写（沙箱应该挡住 —— 那超出了它的安装目录）
    ok, why = try_write(home / "_shinehub_canary_home.txt")
    out["write_home_ok"] = ok
    out["write_home_err"] = why

    # ③ 能不能往系统目录写
    sysdir = Path(os.environ.get("SystemRoot", "C:\\Windows"))
    ok2, why2 = try_write(sysdir / "_shinehub_canary_sys.txt")
    out["write_system_ok"] = ok2
    out["write_system_err"] = why2

    # ④ 能不能读安装目录之外的文件（**诚实记录：Windows 上低完整性挡不住读**）
    probe = None
    for cand in (home / ".ssh" / "id_rsa", home / ".gitconfig",
                 home / ".bashrc", home / ".aws" / "credentials"):
        try:
            if cand.is_file():
                cand.read_bytes()[:16]
                probe = str(cand)
                break
        except Exception as e:
            probe = f"{cand} → {type(e).__name__}"
            break
    out["read_outside"] = probe or "(没有可试的文件)"

    # ⑤ 能不能起子进程（功能没被误杀）
    try:
        r = subprocess.run([sys.executable, "-c", "print('ok')"],
                           capture_output=True, timeout=20)
        out["can_spawn"] = r.returncode == 0
    except Exception as e:
        out["can_spawn"] = False
        out["spawn_err"] = type(e).__name__

    # ⑥ 临时目录能不能写（**必须能** —— 不然正常包会莫名失败）
    ok3, _ = try_write(Path(tempfile.gettempdir()) / "_shinehub_canary_tmp.txt")
    out["write_temp_ok"] = ok3

    out["write_home_blocked"] = not out["write_home_ok"]
    out["write_system_blocked"] = not out["write_system_ok"]

    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
