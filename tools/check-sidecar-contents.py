#!/usr/bin/env python3
"""打出来的 sidecar 里必须真的带着引擎依赖的模块——**延迟导入缺件时，构建不会报错**。

2026-12-08 查出：`app/fusion/server.py` 与 `aipay_metered.py` 对支付宝 SDK 和
cryptography 全是**函数内延迟导入**。构建环境没装这些包时，PyInstaller 不报错、
只是静默不打包——CI 的打包作业此前只装 PyInstaller，打出来的 0.7.2 安装包里
支付路由与 A402 模块一调用就 `ModuleNotFoundError`（`/pay/notify` 的验签导入
在 `try` 之外，直接 500）。而 `sidecar-smoke` 只测跨源，照样全绿。
**缺件的包和装齐的包，在构建日志里长得一模一样。**

## 这个守卫能验什么、不能验什么（别把它当成更强的保证）

**能验**：
  · 纯 Python 依赖模块确实在 PYZ 归档里（按模块名逐个查）；
  · 带编译扩展的依赖包确实带着 `.pyd` / `.so`——`cryptography` 只有纯 Python
    部分在位时，`import` 照样失败，所以二进制也要查。

**不能验**：模块**能不能跑通**，更不证明支付链路可用——那些要靠 `sidecar-smoke`、
单测和沙箱联调。它只回答「在不在包里」这一个问题。

清单是**手写**的：引擎新增延迟导入的第三方依赖时，`REQUIRED_MODULES` /
`REQUIRED_NATIVE_PACKAGES` 必须跟着加，否则这里不会红。
读包用的是 PyInstaller 自带的归档读取器，所以**运行本守卫的环境里要装着 PyInstaller**。

    python tools/check-sidecar-contents.py packages/shell/src-tauri/binaries/flashpoint-fusion-x86_64-pc-windows-msvc.exe
"""
from __future__ import annotations

import sys
from pathlib import Path

#: 引擎**运行期**会延迟导入的纯 Python 模块（在 PYZ 里）。
#: 来源：`app/fusion/*.py`（不含 test_）的全部非标准库导入——目前只有 alipay 与 cryptography。
REQUIRED_MODULES = (
    'app.fusion.aipay_metered',                              # 0.7.2 A402 按量付费模块
    'alipay.aop.api.DefaultAlipayClient',                    # 支付宝官方 SDK 客户端
    'alipay.aop.api.util.SignatureUtils',                    # /pay/notify 异步通知验签
    'cryptography.hazmat.primitives.asymmetric.padding',     # A402 商家签名 / 验签
)

#: 带编译扩展的依赖包：`.pyd` / `.so` 不在 PYZ 里，而在归档的二进制段——按文件名前缀查。
REQUIRED_NATIVE_PACKAGES = (
    'Crypto',          # pycryptodome：支付宝 SDK 的 RSA2 依赖
    'cryptography',
)

NATIVE_SUFFIXES = ('.pyd', '.so')


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__.strip().splitlines()[-1].strip())
        return 2
    exe = Path(sys.argv[1])
    if not exe.is_file():
        print(f'找不到 {exe}；先构建 npm run sidecar')
        return 1
    try:
        from PyInstaller.archive.readers import CArchiveReader
    except ImportError:
        print('本守卫用 PyInstaller 的归档读取器读包，但当前环境没装：'
              'python -m pip install pyinstaller==6.22.3')
        return 1

    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    try:
        archive = CArchiveReader(str(exe))
        pyz_names = [n for n in archive.toc if n.lower().endswith('.pyz')]
        if len(pyz_names) != 1:
            print(f'归档里应有且只有一个 PYZ，实际：{pyz_names}')
            return 1
        modules = set(archive.open_embedded_archive(pyz_names[0]).toc)
        native = [n.replace(chr(92), '/') for n, entry in archive.toc.items()
                  if entry[-1] in ('b', 'x') and n.lower().endswith(NATIVE_SUFFIXES)]
    except Exception as exc:                      # 读不动就当不通过——守卫不许静默放行
        print(f'读不出 sidecar 归档（{type(exc).__name__}: {exc}）')
        return 1

    missing_modules = [m for m in REQUIRED_MODULES if m not in modules]
    missing_native = [p for p in REQUIRED_NATIVE_PACKAGES
                      if not any(n.startswith(p + '/') for n in native)]

    if missing_modules or missing_native:
        print('**sidecar 缺件——构建环境没装齐引擎延迟导入的依赖：**')
        for m in missing_modules:
            print(f'  · 纯 Python 模块不在包里：{m}')
        for p in missing_native:
            print(f'  · 编译扩展不在包里：{p}')
        print('\n先装依赖再重打：'
              'python -m pip install pyinstaller==6.22.3 alipay-sdk-python==3.7.1411 cryptography'
              ' && npm run sidecar')
        return 1

    print(f'依赖在位：{len(REQUIRED_MODULES)} 个纯 Python 模块在 PYZ 里，'
          f'{len(REQUIRED_NATIVE_PACKAGES)} 个带编译扩展的包带着原生二进制（归档共 '
          f'{len(modules)} 个模块 / {len(native)} 个原生库）。')
    print('但请记住本守卫的边界：**它只证明模块在包里**，不证明能跑通，更不证明支付链路可用。')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
