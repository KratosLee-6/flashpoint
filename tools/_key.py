"""密钥只从**环境变量或本地文件**读，绝不进命令行、绝不进仓库。

    from _key import load_key
    key = load_key()

## 为什么需要文件这条路

机主把 `FLASHPOINT_API_KEY` 设成了**用户级环境变量**。实测（tools 之外的独立实验）：

    [Environment]::SetEnvironmentVariable('FLASHPOINT_PROBE_X','...','User')  # 写成功
    [Environment]::GetEnvironmentVariable('FLASHPOINT_PROBE_X','User')         # 读得到
    [Environment]::GetEnvironmentVariable('FLASHPOINT_PROBE_X','Process')      # 本进程读不到

**用户级变量对本会话的进程不可见**——子进程继承的是运行时的环境快照，
不会重读注册表。要让它生效得重启桌面应用。

所以提供第二条路：把 key 写进 `%LOCALAPPDATA%\\flashpoint\\api-key`，
一个**仓库外、不会被提交、不在命令行**的位置。
用 `FLASHPOINT_KEY_FILE` 可以指向别的路径。

## 纪律

- 本模块**从不打印 key**，也不把 key 放进异常消息。
- 读到的内容按纯文本处理，去掉首尾空白与 BOM。
- 找不到就返回空串，由调用方按原样报「缺少密钥」。
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')

#: 仓库外的默认位置。放在 %LOCALAPPDATA% 下，不在任何 git 工作区内。
DEFAULT_KEY_FILE = Path(os.environ.get('LOCALAPPDATA', r'C:\Windows\Temp')) \
    / 'flashpoint' / 'api-key'

ENV_NAME = 'FLASHPOINT_API_KEY'


def key_file() -> Path:
    return Path(os.environ.get('FLASHPOINT_KEY_FILE') or DEFAULT_KEY_FILE)


def load_key() -> str:
    """按 环境变量 → 本地文件 的顺序取 key，取不到返回空串。"""
    k = os.environ.get(ENV_NAME, '')
    if k.strip():
        return k.strip().lstrip('﻿')
    p = key_file()
    try:
        if p.is_file():
            return p.read_text(encoding='utf-8-sig').strip()
    except OSError:
        return ''
    return ''


if __name__ == '__main__':
    # 自检：只说「有没有 / 从哪来」，绝不说值是什么。
    src = ('环境变量 %s' % ENV_NAME if os.environ.get(ENV_NAME) else
           ('文件 %s' % key_file() if key_file().is_file() else '都没有'))
    print('密钥来源：%s' % src)
    print('是否拿到：%s' % ('是' if load_key() else '否'))
