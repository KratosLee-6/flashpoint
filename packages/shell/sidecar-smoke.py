#!/usr/bin/env python3
"""sidecar 冒烟：验证打出来的 flashpoint-fusion.exe 能服务桌面壳。

要防的是「源码已修、产物是旧的」以及「测试没按浏览器真实形态发请求」这两类缺陷
（0c3dcca 曾只放开 Origin 白名单，漏掉 WebView 必然带的 Sec-Fetch-Site: cross-site
与 CORS 预检，壳内所有 POST 都在真正发送前被拦掉）。检查四件事：

1. 用 Tauri WebView 的 Origin（tauri://localhost / http://tauri.localhost）+ cross-site
   标记能取到会话，并回写 Access-Control-Allow-Origin；
2. 非简单请求（JSON 体 + X-Spark-Token）的 OPTIONS 预检返回 204 并放行该请求头；
3. 陌生站点来源仍然被拒（防跨站读取交付物）；
4. 端口由参数决定，退出后不残留进程。

    python packages/shell/sidecar-smoke.py [path/to/flashpoint-fusion.exe]

失败一律非零退出，CI 用它守住「安装包里的 sidecar 是当次源码打出来的」。
"""
import http.client
import os
import subprocess
import sys
import time
from pathlib import Path

PORT = 4199
# 目标按构造就是本机 sidecar（字面量回环 IP，无 URL 解析、无重定向、无外部输入）。
# 这是开发者/CI 本机冒烟，不是网络服务。
TAURI_ORIGINS = ('tauri://localhost', 'http://tauri.localhost')
FOREIGN_ORIGIN = 'https://not-the-shell.example.com'


def exchange(method, path, headers):
    """对字面量回环地址发一个请求，返回 (状态码, 响应头)；非 2xx 就是普通状态码。"""
    connection = http.client.HTTPConnection('127.0.0.1', PORT, timeout=5)
    try:
        connection.request(method, path, headers=headers)
        response = connection.getresponse()
        return response.status, response.headers
    finally:
        connection.close()


def get(origin, site=None):
    """返回 (状态码, 响应头)。"""
    headers = {}
    if origin:
        headers['Origin'] = origin
    if site:
        headers['Sec-Fetch-Site'] = site
    return exchange('GET', '/api/session', headers)


def preflight(origin):
    """WebView 发起非简单请求（JSON 体 + X-Spark-Token）前必然先发的预检。"""
    return exchange('OPTIONS', '/api/prepare', {
        'Origin': origin,
        'Access-Control-Request-Method': 'POST',
        'Access-Control-Request-Headers': 'content-type,x-spark-token',
        'Sec-Fetch-Site': 'cross-site',
    })


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8')
    if len(sys.argv) > 1:
        exe = Path(sys.argv[1])
    else:
        exe = Path(__file__).resolve().parent / 'src-tauri' / 'binaries' / 'flashpoint-fusion-x86_64-pc-windows-msvc.exe'
    if not exe.exists():
        print(f'FAIL sidecar 不存在：{exe}')
        return 1

    process = subprocess.Popen([str(exe), '--port', str(PORT)],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    failures = []
    try:
        for _ in range(40):  # 最多等 20s
            if process.poll() is not None:
                print(f'FAIL sidecar 启动即退出，code={process.returncode}')
                return 1
            try:
                if get(None)[0] == 200:
                    break
            except OSError:
                time.sleep(0.5)
        else:
            print('FAIL sidecar 20s 内未监听 4199')
            return 1

        for origin in TAURI_ORIGINS:
            status, headers = get(origin, site='cross-site')
            if status != 200:
                failures.append(f'{origin} + cross-site -> HTTP {status}')
            elif headers.get('Access-Control-Allow-Origin') != origin:
                failures.append(f'{origin} 未回写 Access-Control-Allow-Origin')
            status, headers = preflight(origin)
            if status != 204:
                failures.append(f'{origin} 预检 -> HTTP {status}（非简单 POST 会在发送前被拦）')
            elif 'X-Spark-Token' not in (headers.get('Access-Control-Allow-Headers') or ''):
                failures.append(f'{origin} 预检未放行 X-Spark-Token 请求头')

        if get(FOREIGN_ORIGIN, site='cross-site')[0] != 403:
            failures.append('陌生来源应被 403 拒绝')
        if preflight(FOREIGN_ORIGIN)[0] != 403:
            failures.append('陌生来源的预检应被 403 拒绝')
    finally:
        if os.name == 'nt':
            # PyInstaller --onefile 启动后会派生子进程；单独 terminate 只杀父进程，
            # 子进程仍会占着端口与 exe 文件句柄。用 /T 整棵进程树一起清理。
            subprocess.run(
                ['taskkill', '/F', '/T', '/PID', str(process.pid)],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False,
            )
        else:
            process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()

    if failures:
        for line in failures:
            print('FAIL ' + line)
        return 1
    print('OK sidecar 对桌面壳跨源放行（含预检）、对陌生来源拒绝')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
