"""受限执行适配层——模型生成的代码在这里跑，边界**如实标注**，不伪装强沙箱。

## 为什么需要这一层（Phase 2，2026-11-01 落地路线）

物化/selftest/行为判分都要执行模型生成的代码。此前 `run_selftest` 与
`run_slice_grader` 直接 `subprocess.run`：没有统一的时间/输出上限口径、
没有对输入目录 reparse point（符号链接/junction）的拒绝、Windows 桌面壳里
还可能弹出控制台窗口。本模块把这些散落口径收成**一份可记录的执行策略**。

## 明确不做什么（诚实边界）

- **不是强沙箱**：标准库无法在 Windows 上可靠禁止网络、限制内存或
  终止整个进程树。`policy` 里 `network_enforced=False`、
  `process_tree_kill=False` 是如实记录，不是能力声明。
- 只承诺：超时终止直接子进程、输出尾部封顶、拒绝 reparse point 输入、
  不弹控制台窗口（CREATE_NO_WINDOW）。
- 强隔离（OS 级/容器/作业对象）留给后续专门工作；届时替换本层实现，
  调用方接口不变。

## 判据

- 退出码即判据；超时 `exit_code=None` + `timed_out=True`，绝不编造失败原因。
- stdout/stderr 只保留尾部（`MAX_OUTPUT_BYTES`），截断如实标注 `truncated`。
"""
from __future__ import annotations

import os
import stat
import subprocess
import sys
import time
from pathlib import Path

from .packages import FusionError

#: 输出尾部上限。CHECK 行协议每行 <200 字符、上限 50 项，64KB 足够；
#: 超限说明输出本身异常，截断并标注，不静默吞掉。
MAX_OUTPUT_BYTES = 64 * 1024
#: Windows 上不弹控制台窗口（桌面壳 sidecar 场景必需）。
CREATE_NO_WINDOW = 0x08000000 if sys.platform == 'win32' else 0


def _is_reparse(info: os.stat_result) -> bool:
    reparse_flag = getattr(stat, 'FILE_ATTRIBUTE_REPARSE_POINT', 0x400)
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, 'st_file_attributes', 0) & reparse_flag)


def check_no_reparse(path: str | Path) -> Path:
    """拒绝符号链接/junction/reparse point 输入目录——只跑我们写出的真实目录。

    必须在 `resolve()` 之前用 `lstat` 查原始路径及各级父目录：
    先 `resolve()` 再 `stat()` 会直接穿透链接到达目标目录，拦不住符号链接/junction。
    """
    raw = Path(path)
    try:
        lst = os.lstat(raw)
    except OSError as exc:
        raise FusionError('执行目录不存在：%s' % raw.name) from exc
    if _is_reparse(lst):
        raise FusionError('执行目录是符号链接/reparse point，拒绝执行')
    for parent in raw.absolute().parents:
        try:
            if _is_reparse(os.lstat(parent)):
                raise FusionError('执行目录路径含符号链接/reparse point，拒绝执行')
        except OSError:
            continue
    resolved = raw.resolve()
    if not resolved.is_dir():
        raise FusionError('执行目录不存在：%s' % resolved.name)
    return resolved


def run_checked(argv: list, *, cwd: str | Path, timeout: int = 120,
                env: dict | None = None) -> dict:
    """按受限策略运行一条命令，返回**如实**的运行记录。

    返回：{exit_code, stdout, stderr, timed_out, truncated,
           duration_seconds, policy}。
    超时时终止直接子进程并如实标注；不做进程树清扫（记录在 policy）。
    """
    workdir = check_no_reparse(cwd)
    policy = {'network_enforced': False, 'process_tree_kill': False,
              'output_tail_bytes': MAX_OUTPUT_BYTES, 'timeout_seconds': int(timeout),
              'platform': sys.platform}
    started = time.monotonic()
    try:
        proc = subprocess.run(argv, cwd=str(workdir), capture_output=True,
                              timeout=max(1, int(timeout)), env=env,
                              creationflags=CREATE_NO_WINDOW)
        stdout = proc.stdout or b''
        stderr = proc.stderr or b''
        out = {'exit_code': proc.returncode, 'timed_out': False}
    except subprocess.TimeoutExpired as exc:
        stdout, stderr = exc.stdout or b'', exc.stderr or b''
        out = {'exit_code': None, 'timed_out': True}
    duration = round(time.monotonic() - started, 2)
    text_out = stdout.decode('utf-8', errors='replace') if isinstance(stdout, bytes) else str(stdout)
    text_err = stderr.decode('utf-8', errors='replace') if isinstance(stderr, bytes) else str(stderr)
    truncated = len(text_out) > MAX_OUTPUT_BYTES or len(text_err) > MAX_OUTPUT_BYTES
    out.update({'stdout': text_out[-MAX_OUTPUT_BYTES:],
                'stderr': text_err[-MAX_OUTPUT_BYTES:],
                'truncated': truncated, 'duration_seconds': duration, 'policy': policy})
    return out
