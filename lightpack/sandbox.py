#!/usr/bin/env python3
"""进程沙箱 —— 第四道防线。

纪律（来自调研，写死在这里）
    **档 B（环境净化 + 工作目录）单独存在没有意义，绝不能对外叫「沙箱」。**
    想叫沙箱，必须每平台各拿一个**真的隔离原语**。
    而且要**上报 sandbox_level 且禁止静默降级** ——
    降级了却不说，等于骗用户说"有沙箱保护"。

所以这个模块的两条铁规
    ① **等级是"量"出来的，不是"声称"的**：
       每次启动都跑一遍 canary（在沙箱内部真去试几个动作），
       按实测结果算等级。写死的等级会随时间/环境悄悄失真，量出来的不会。
    ② **做不到就说做不到**：缺哪个原语，就在 canary 里如实标红。

Windows 上到底能拿到什么（**这是最容易吹过头的地方，写清楚**）
    ✅ 环境净化        —— 只给声明的变量。**这条最实在**：不然包能读到你
                          所有 API key、飞书/DingTalk 凭据（实测一次载入 18 个）
    ✅ 作业对象(Job)   —— 附带的孙进程一起被杀 + 进程数/内存上限。
                          防"起个后台守护进程赖着不走"
    ⚠️ 低完整性级别    —— 能挡**写**（system 目录、大部分用户目录），
                          **挡不住读**（Low IL 进程照样能读用户能读的文件）
    ❌ 受限令牌        —— 需要 CreateProcessAsUser + 特权，普通用户跑不通
    ❌ 网络白名单      —— Windows 上要 WFP/防火墙规则，要管理员
    ❌ 文件读白名单    —— Windows 没有等价 Landlock 的东西，要 ACL

    **所以：Windows 上我们诚实地叫它「进程围栏」，不叫沙箱。**
    macOS 有 sandbox-exec、Linux 有 Landlock —— 那两个才配叫沙箱。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

# ── 等级：**按实测的原语数量算，不是按愿望** ────────────────────────────
LEVELS = {
    0: "NONE",
    1: "ENV_ONLY",
    2: "PROCESS_JAIL",
    3: "PARTIAL_OS",
    4: "FULL_OS",
}
LEVEL_DESC = {
    "NONE": "没有隔离（直接跑）",
    "ENV_ONLY": "只做了环境净化 —— **这不能叫沙箱**",
    "PROCESS_JAIL": "进程围栏（连带杀进程 + 资源上限）+ 环境净化 —— 仍不是沙箱",
    "PARTIAL_OS": "平台隔离原语**部分**生效",
    "FULL_OS": "平台隔离原语全部生效",
}

# 子进程必须保留的系统变量（否则连 python 都跑不起来）
KEEP_ALWAYS = {
    "PATH", "PATHEXT", "SystemRoot", "SystemDrive", "windir", "COMSPEC",
    "TEMP", "TMP", "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE",
    "PROCESSOR_IDENTIFIER", "OS", "LANG", "LC_ALL", "PYTHONIOENCODING",
    "PYTHONUTF8", "APPDATA", "LOCALAPPDATA", "USERPROFILE",
    "HOMEDRIVE", "HOMEPATH", "USERNAME", "USERDOMAIN",
}

CANARY = Path(__file__).resolve().parent / "sandbox_canary.py"


def build_env(allowed: list[str], source: dict | None = None) -> dict:
    """只给白名单里的变量。

    **这条是 Windows 上最实在的一道**：不做的话，包能读到 agent 进程里
    全部环境变量 —— 用户的所有 API key、飞书/DingTalk 凭据、数据库密码。
    """
    src = source if source is not None else dict(os.environ)
    out = {k: v for k, v in src.items() if k in KEEP_ALWAYS}
    missing: list[str] = []
    for name in allowed or []:
        if name in src:
            out[name] = src[name]
        else:
            missing.append(name)
    if missing:
        # 声明的凭据在环境里没有 —— 记下来，verify 会因此失败，但要说清原因
        # （不然用户看到"失败"却不知道为什么）
        out["_SHINEHUB_MISSING_ENV"] = ",".join(missing)
    return out


# ── Windows 作业对象 ────────────────────────────────────────────────────
def _win_job(handle_proc: int, max_processes: int = 16,
             mem_mb: int = 2048) -> object:
    """给进程挂一个作业对象：**关闭时连带杀掉整棵进程树** + 进程数/内存上限。

    为什么必须有：不然包可以起一个后台守护进程赖在用户机器上，
    主进程跑完退出了它还在 —— 用户根本不知道。
    """
    import ctypes
    from ctypes import wintypes

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)

    class IO_COUNTERS(ctypes.Structure):
        _fields_ = [("ReadOperationCount", ctypes.c_ulonglong),
                    ("WriteOperationCount", ctypes.c_ulonglong),
                    ("OtherOperationCount", ctypes.c_ulonglong),
                    ("ReadTransferCount", ctypes.c_ulonglong),
                    ("WriteTransferCount", ctypes.c_ulonglong),
                    ("OtherTransferCount", ctypes.c_ulonglong)]

    class JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_longlong),
                    ("PerJobUserTimeLimit", ctypes.c_longlong),
                    ("LimitFlags", wintypes.DWORD),
                    ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t),
                    ("ActiveProcessLimit", wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t),
                    ("PriorityClass", wintypes.DWORD),
                    ("SchedulingClass", wintypes.DWORD)]

    class JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
        _fields_ = [("BasicLimitInformation", JOBOBJECT_BASIC_LIMIT_INFORMATION),
                    ("IoInfo", IO_COUNTERS),
                    ("ProcessMemoryLimit", ctypes.c_size_t),
                    ("JobMemoryLimit", ctypes.c_size_t),
                    ("PeakProcessMemoryUsed", ctypes.c_size_t),
                    ("PeakJobMemoryUsed", ctypes.c_size_t)]

    JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000
    JOB_OBJECT_LIMIT_ACTIVE_PROCESS = 0x00000008
    JOB_OBJECT_LIMIT_PROCESS_MEMORY = 0x00000100
    JobObjectExtendedLimitInformation = 9

    job = k32.CreateJobObjectW(None, None)
    if not job:
        raise OSError("CreateJobObject 失败")
    info = JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
    info.BasicLimitInformation.LimitFlags = (
        JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        | JOB_OBJECT_LIMIT_ACTIVE_PROCESS
        | JOB_OBJECT_LIMIT_PROCESS_MEMORY)
    info.BasicLimitInformation.ActiveProcessLimit = max_processes
    info.ProcessMemoryLimit = mem_mb * 1024 * 1024
    if not k32.SetInformationJobObject(job, JobObjectExtendedLimitInformation,
                                       ctypes.byref(info), ctypes.sizeof(info)):
        raise OSError("SetInformationJobObject 失败")
    if not k32.AssignProcessToJobObject(job, wintypes.HANDLE(handle_proc)):
        raise OSError("AssignProcessToJobObject 失败")
    return job


CREATE_SUSPENDED = 0x00000004
CREATE_NO_WINDOW = 0x08000000


def run(cmd: list[str], cwd: Path, allowed_env: list[str], *,
        timeout: float = 300, measure: bool = True) -> dict:
    """在能拿到的最强隔离下跑一条命令，**并如实报告实际拿到了什么**。

    返回 {exit, out, err, seconds, sandbox_level, sandbox_desc, primitives, canary}
    """
    env = build_env(allowed_env)
    started = time.time()
    primitives: dict[str, bool] = {"env_scrubbed": True, "job_object": False,
                                   "os_isolation": False}
    job = None
    proc = None

    creationflags = 0
    if os.name == "nt":
        creationflags = CREATE_NO_WINDOW | CREATE_SUSPENDED

    try:
        proc = subprocess.Popen(
            cmd, cwd=str(cwd), env=env,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            creationflags=creationflags)
    except Exception as e:
        return {"exit": -1, "out": "", "err": f"起不来：{e!r}",
                "seconds": round(time.time() - started, 2),
                "sandbox_level": "NONE", "sandbox_desc": LEVEL_DESC["NONE"],
                "primitives": primitives, "canary": None}

    # 先挂作业对象**再恢复** —— 不这么做，子进程可能在挂上之前就生出孙进程，
    # 那些孙进程就逃出围栏了（经典的挂载竞态）。
    if os.name == "nt":
        try:
            job = _win_job(int(proc._handle))
            primitives["job_object"] = True
        except Exception:
            primitives["job_object"] = False
        try:
            import ctypes
            ntdll = ctypes.WinDLL("ntdll")
            ntdll.NtResumeProcess(ctypes.c_void_p(int(proc._handle)))
        except Exception:
            primitives["job_object"] = False

    try:
        out, err = proc.communicate(timeout=timeout)
        code = proc.returncode
    except subprocess.TimeoutExpired:
        proc.kill()
        out, err = proc.communicate()
        code = -9
        err = (err or b"") + f"\n[沙箱] 超过 {timeout}s 被中止".encode()

    canary = None
    if measure and CANARY.is_file():
        canary = measure_canary(cwd, allowed_env)
        if canary.get("ok"):
            # 环境净化：**看沙箱里还剩几个"像密钥"的变量**（实测，不是声称）
            primitives["env_scrubbed"] = len(canary.get("secret_env_seen") or []) == 0
            # OS 隔离：**以"能不能往用户家目录写"为准**。
            # 不用"能不能写 C:\Windows" —— 那是普通用户本来就没权限的，
            # 拿它当判据会把所有环境都判成"已隔离"（假阳性）。
            primitives["os_isolation"] = bool(
                canary.get("write_home_blocked")
                and canary.get("write_system_blocked"))

    lvl = _level_of(primitives)
    if job is not None:
        try:
            import ctypes
            ctypes.WinDLL("kernel32").CloseHandle(ctypes.c_void_p(job))
        except Exception:
            pass

    return {"exit": code,
            "out": (out or b"").decode("utf-8", "replace"),
            "err": (err or b"").decode("utf-8", "replace"),
            "seconds": round(time.time() - started, 2),
            "sandbox_level": LEVELS[lvl], "sandbox_desc": LEVEL_DESC[LEVELS[lvl]],
            "primitives": primitives, "canary": canary}


def _level_of(p: dict) -> int:
    n = 0
    if p.get("env_scrubbed"):
        n = 1
    if p.get("job_object"):
        n = max(n, 2)
    if p.get("os_isolation"):
        n = max(n, 3)
    return n


# ── canary：在沙箱里真去试几个动作，用实测结果定等级 ────────────────────
_CANARY_CACHE: dict | None = None


def measure_canary(cwd: Path, allowed_env: list[str]) -> dict:
    """跑一遍探针，**用实测决定等级**。

    为什么要真去试：写死的等级会随系统更新、权限变化、策略调整悄悄失真。
    "我们实现了 X" 和 "X 真的生效了" 是两件事 —— 只有探针能分辨。
    """
    global _CANARY_CACHE
    try:
        env = build_env(allowed_env)
        env["_SHINEHUB_CANARY_HOME"] = os.environ.get("USERPROFILE", "")
        r = subprocess.run([sys.executable, str(CANARY)], cwd=str(cwd), env=env,
                           capture_output=True, timeout=60)
        raw = r.stdout.decode("utf-8", "replace")
        line = [x for x in raw.splitlines() if x.startswith("{")]
        data = json.loads(line[-1]) if line else {"ok": False, "err": raw[-300:]}
        _CANARY_CACHE = data
        return data
    except Exception as e:
        return {"ok": False, "err": f"探针没跑成：{e!r}"}


def describe(level: str, primitives: dict | None = None,
             canary: dict | None = None) -> str:
    """给用户看的一句话。**不许说"有沙箱保护"除非真的是沙箱。**"""
    if level in ("FULL_OS", "PARTIAL_OS"):
        return f"隔离等级 {level}：{LEVEL_DESC[level]}"
    if level == "PROCESS_JAIL":
        return ("隔离等级 PROCESS_JAIL —— **这不是沙箱**："
                "只做到了环境净化 + 进程围栏。它仍然能读你的文件。")
    if level == "ENV_ONLY":
        return "隔离等级 ENV_ONLY —— **这不是沙箱**，只挡住了环境变量泄漏。"
    return "隔离等级 NONE —— **没有任何隔离**，这个包在你的账号下裸跑。"
