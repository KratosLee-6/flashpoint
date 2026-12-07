#!/usr/bin/env python3
"""测试用的**独立平台实例** —— 每个测试跑在自己的服务器 + 自己的数据目录上。

为什么需要它（2026-09-18 实际踩到，教训很贵）

    测试是打真实 HTTP 的（`BASE = http://127.0.0.1:8321`），
    而那个服务器用的数据目录就是 `lightpack/data/` —— **演示/生产的数据目录**。

    后果：每跑一遍回归，平台上就多出一批「受害者终端 / 攻击者终端」，
    外加它们上报的"安装成功"。跑得越多，数字越离谱。

    最坏的一次：界面上显示 **24 个真装** —— 那全是我的测试机，
    **不是 24 个真人**。而 KX 的铁律是「数据一点错误不能犯」。
    一个测试套件会污染它要保护的产品的数据，这本身就是 bug。

用法

    from harness import Platform

    with Platform() as p:
        print(p.base)          # http://127.0.0.1:53xxx
        print(p.data_dir)      # 临时目录，退出时删掉

也可以不写 with（手动起停）：

    p = Platform().start()
    ...
    p.stop()
"""
from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def free_port() -> int:
    """让系统给一个空闲端口 —— 不要写死，写死会撞上正在跑的平台。"""
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class Platform:
    """一个一次性的平台实例（自己的端口 + 自己的数据目录）。"""

    def __init__(self, pack: str = "huayu-eval", quiet: bool = True):
        self.port = free_port()
        self.base = f"http://127.0.0.1:{self.port}"
        self.data_dir = Path(tempfile.mkdtemp(prefix="lightpack-test-"))
        self.pack = pack
        self.quiet = quiet
        self.proc: subprocess.Popen | None = None

    # ── 生命周期 ────────────────────────────────────────────────────
    def start(self, timeout: float = 25.0) -> "Platform":
        env = dict(os.environ)
        env["SHINEHUB_DATA"] = str(self.data_dir)      # ← 关键：数据隔离
        log = (self.data_dir / "server.log").open("w", encoding="utf-8")
        self.proc = subprocess.Popen(
            [sys.executable, "server.py", "--port", str(self.port)],
            cwd=str(ROOT), env=env, stdout=log, stderr=subprocess.STDOUT)
        t0 = time.time()
        while time.time() - t0 < timeout:
            if self.proc.poll() is not None:
                raise RuntimeError(
                    f"服务器起不来（退出码 {self.proc.returncode}）—— "
                    f"看 {self.data_dir / 'server.log'}")
            try:
                with urllib.request.urlopen(self.base + "/api/state", timeout=2):
                    self.scan(self.pack)          # 先过检，否则推送会被拦
                    return self
            except Exception:
                time.sleep(0.3)
        raise RuntimeError(f"等 {timeout}s 服务器还没就绪：{self.base}")

    def scan(self, pack: str) -> dict:
        """扫一遍包 —— 不过检的包**不许上台**（这是产品的正确行为）。

        新实例的数据目录是空的，没有扫描结论，所以推送会被
        "「xxx」还没过安全扫描 —— 未过检不许上台" 挡下来。
        测试要先扫，才能测后面的推送/上报。
        """
        st, r = self.post("/api/scan", {"pack_id": pack})
        return r

    def stop(self) -> None:
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        shutil.rmtree(self.data_dir, ignore_errors=True)

    def __enter__(self) -> "Platform":
        return self.start()

    def __exit__(self, *exc) -> None:
        self.stop()

    # ── 常用动作 ────────────────────────────────────────────────────
    def post(self, path: str, body: dict, token: str | None = None,
             proof: dict | None = None) -> tuple[int, dict]:
        req = urllib.request.Request(
            self.base + path, data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"}, method="POST")
        if token:
            req.add_header("Authorization", "Bearer " + token)
        if proof:
            req.add_header("X-Device-Proof", json.dumps(proof))
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, json.loads(r.read().decode() or "{}")
        except urllib.error.HTTPError as e:
            raw = e.read().decode()
            try:
                return e.code, json.loads(raw or "{}")
            except Exception:
                return e.code, {"raw": raw}

    def get(self, path: str, token: str | None = None) -> tuple[int, dict]:
        req = urllib.request.Request(self.base + path)
        if token:
            req.add_header("Authorization", "Bearer " + token)
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, json.loads(r.read().decode() or "{}")
        except urllib.error.HTTPError as e:
            return e.code, {}

    def register(self, name: str, owner: str) -> tuple[str, str]:
        """注册一台终端，返回 (terminal_id, token)。"""
        st, r = self.post("/api/terminals", {
            "name": name, "owner": owner, "os": "test",
            "install_root": str(self.data_dir)})
        return r["terminal_id"], r["token"]

    def push(self, pack: str, terminal_id: str, token: str) -> dict:
        st, r = self.post("/api/push", {"pack_id": pack,
                                        "terminal_ids": [terminal_id]}, token)
        return r
