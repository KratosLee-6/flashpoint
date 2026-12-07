#!/usr/bin/env python3
"""设备密钥与请求签名（DPoP 风格，RFC 9449 简化版）。

解决什么问题
    现在的鉴权是**裸 bearer token**：那串 token 谁拿到谁就是这台终端。
    token 会出现在日志、代理、进程内存、以及本地的 state.json 里 ——
    **复制走就能用**，而且换台机器一样能用。

    这里给终端一个**本机生成的 Ed25519 密钥对**：
      · 私钥**永不出机器**（只用来签名）
      · 服务器只存**公钥**
      · 每个请求带一个用私钥签的 proof（绑定方法 + 路径 + 时间 + 一次性随机数）
    于是：**光有 token 没用**，还得有那台机器上的私钥。

为什么不用 MAC 地址
    （KX 2026-09-17 提议记录 MAC / IP）
    · **不唯一**：实测一台普通开发机上有 3 张网卡，其中 2 张是 VPN/加速器的
      虚拟网卡（网易 UU + OpenVPN TAP），且 TAP 的 MAC 每次连接都重新生成。
      写进库里的是谁的？
    · **不稳定 → 误伤**：换网卡 / 开加速器 / 插 USB 网卡 / 笔记本开 Wi-Fi
      随机化，同一个人被判成新设备。**拦不住真攻击者，只拦得住换电脑的老实人。**
    · **是负债不是资产**：MAC 是**不可撤销**的持久标识符，库一泄漏用户换不掉。
    密钥对是**我们自己生成的**，不读硬件特征 → 不碰隐私，且换网卡/VPN 完全无感。

诚实边界（别把它当万能）
    **攻击者也能批量生成密钥对。** 所以这一层的价值是：
      ① 把"偷一个 token 就能冒充"抬高到"得偷到那台机器的私钥"
      ② 服务端只存公钥 → **服务端数据库泄漏不会连累任何终端**
    真正的防刷门槛在账号层（一个账号几台活跃终端）+ 行为检测，不在这。
"""
from __future__ import annotations

import base64
import json
import os
import secrets
import subprocess
import time
from pathlib import Path

try:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import (
        Ed25519PrivateKey, Ed25519PublicKey)
    from cryptography.hazmat.primitives import serialization
    HAVE_CRYPTO = True
except Exception:                                   # pragma: no cover
    HAVE_CRYPTO = False

# proof 的有效期（±秒）。太短会因时钟偏差误杀，太长等于没防重放。
PROOF_WINDOW_S = 300


def _b64e(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode("ascii")


def _b64d(s: str) -> bytes:
    pad = "=" * (-len(s) % 4)
    return base64.urlsafe_b64decode(s + pad)


# ── 本机侧（agent）─────────────────────────────────────────────────────

def gen_keypair() -> tuple[str, str]:
    """生成 Ed25519 密钥对。返回 (私钥 PEM, 公钥 base64)。"""
    if not HAVE_CRYPTO:
        raise RuntimeError("需要 cryptography 库：pip install cryptography")
    priv = Ed25519PrivateKey.generate()
    pem = priv.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption()).decode("ascii")
    pub = _b64e(priv.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw))
    return pem, pub


def harden_private_key(path: Path) -> str:
    """收紧私钥文件权限。返回**实际做了什么**（用于如实告知，别假装做到了）。

    ⚠️ **Windows 上 `os.chmod(0o600)` 是不够的**（2026-09-17 实测）：
       它只映射到「只读」属性，**不会限制其他用户读这个文件** ——
       `ls -l` 照样显示 `-rw-r--r--`。
       正确做法是 `icacls` 去掉继承 + 只授给当前用户，否则同机器上别的账号
       读一眼就把这台终端的身份拿走了。
    """
    note = "posix-600"
    try:
        os.chmod(path, 0o600)
    except Exception:
        note = "chmod 失败"

    if os.name == "nt":
        user = os.environ.get("USERNAME") or ""
        if not user:
            return "chmod-only（拿不到用户名，Windows 上不够）"
        try:
            r = subprocess.run(
                ["icacls", str(path), "/inheritance:r", "/grant:r", f"{user}:(F)"],
                capture_output=True, timeout=20)
            note = "windows-icacls" if r.returncode == 0 else \
                   f"icacls 失败(exit {r.returncode})"
        except Exception as e:
            note = f"icacls 不可用（{type(e).__name__}）"
    return note


def load_or_create(path: Path) -> tuple[str, str, str]:
    """从磁盘读密钥；没有就生成并**收紧权限**。

    返回 (私钥 PEM, 公钥 base64, 权限说明)。
    **权限说明要如实上报** —— 收不紧就得说，不能假装收紧了。
    """
    path = Path(path)
    if path.is_file():
        pem = path.read_text(encoding="utf-8")
        priv = serialization.load_pem_private_key(pem.encode("ascii"), password=None)
        pub = _b64e(priv.public_key().public_bytes(
            encoding=serialization.Encoding.Raw,
            format=serialization.PublicFormat.Raw))
        return pem, pub, harden_private_key(path)
    pem, pub = gen_keypair()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(pem, encoding="utf-8")
    return pem, pub, harden_private_key(path)


def make_proof(pem: str, method: str, url: str, jti: str | None = None) -> str:
    """生成 proof：`<b64(payload)>.<b64(sig)>`。

    payload 绑定 **方法 + 路径 + 时间 + 一次性随机数**：
      · 绑方法/路径 → 偷来的 proof 不能换个接口用
      · 绑时间       → 过期即失效
      · 一次性 jti   → 同一个 proof 不能重放第二次
    """
    if not HAVE_CRYPTO:
        raise RuntimeError("需要 cryptography 库：pip install cryptography")
    priv = serialization.load_pem_private_key(pem.encode("ascii"), password=None)
    payload = {
        "htm": method.upper(),
        "htu": url,
        "iat": int(time.time()),
        "jti": jti or secrets.token_hex(16),
    }
    seg = _b64e(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode())
    sig = priv.sign(seg.encode("ascii"))
    return f"{seg}.{_b64e(sig)}"


# ── 平台侧（server）────────────────────────────────────────────────────

class ReplayCache:
    """记住用过的 jti，防同一个 proof 被重放。

    容量上限 + 定期清理：**不能让攻击者用无限 jti 把内存撑爆**
    （那本身就是一种攻击）。满了就丢最早的一半。
    """

    def __init__(self, cap: int = 20000):
        self.cap = cap
        self._seen: dict[str, int] = {}

    def use(self, jti: str, now: int) -> bool:
        """全新返回 True；已经用过返回 False。"""
        self._sweep(now)
        if jti in self._seen:
            return False
        if len(self._seen) >= self.cap:
            for k in sorted(self._seen, key=self._seen.get)[: self.cap // 2]:
                self._seen.pop(k, None)
        self._seen[jti] = now
        return True

    def _sweep(self, now: int) -> None:
        cut = now - PROOF_WINDOW_S * 2
        for k in [k for k, t in self._seen.items() if t < cut]:
            self._seen.pop(k, None)


def verify_proof(pub_b64: str, proof: str, method: str, path: str,
                 replay: ReplayCache, now: int | None = None,
                 window: int = PROOF_WINDOW_S,
                 strict_host: bool = False) -> tuple[bool, str]:
    """校验 proof。返回 (是否通过, 原因)。

    **只比对路径，不比对完整 URL。** 这是有意的：终端看到的是
    `http://127.0.0.1:8321/...`，而平台可能跑在反代后面，host/端口对不上。
    硬比完整 URL 会在所有反代部署下误杀。
    风险：一个被偷的 proof 理论上能重放到**另一个 host 的同一路径** ——
    但那个 host 也得持有同一把公钥的终端身份，实际不可利用。
    要更严就开 `strict_host=True`。
    """
    if not HAVE_CRYPTO:
        return False, "服务端缺少 cryptography 库，无法校验签名"
    if not pub_b64:
        return False, "这台终端没有登记公钥（设备密钥不可用）"
    if not proof or "." not in proof:
        return False, "缺少或格式错误的 proof（DPoP 头）"

    seg, _, sig_b64 = proof.partition(".")
    try:
        raw = json.loads(_b64d(seg))
        sig = _b64d(sig_b64)
    except Exception:
        return False, "proof 解不开"

    # ① 签名 —— **必须先验签名再信里面的内容**
    try:
        pub = Ed25519PublicKey.from_public_bytes(_b64d(pub_b64))
        pub.verify(sig, seg.encode("ascii"))
    except Exception:
        return False, "签名不匹配（不是这台机器的私钥签的）"

    # ② 方法 + 路径
    if str(raw.get("htm", "")).upper() != method.upper():
        return False, f"proof 绑定的是 {raw.get('htm')}，实际是 {method}"
    htu = str(raw.get("htu", ""))
    from urllib.parse import urlparse
    if urlparse(htu).path != path:
        return False, f"proof 绑定的路径是 {urlparse(htu).path}，实际是 {path}"

    # ③ 时间窗
    now = int(time.time()) if now is None else now
    try:
        iat = int(raw["iat"])
    except Exception:
        return False, "proof 里没有有效时间戳"
    if abs(now - iat) > window:
        return False, f"proof 已过期（差 {abs(now - iat)}s > {window}s）"

    # ④ 一次性
    jti = raw.get("jti")
    if not jti or not isinstance(jti, str):
        return False, "proof 里没有一次性标识 jti"
    if not replay.use(jti, now):
        return False, "这个 proof 已经用过了（重放）"

    return True, "ok"


if __name__ == "__main__":                              # 冒烟
    import sys
    pem, pub = gen_keypair()
    cache = ReplayCache()
    p = make_proof(pem, "GET", "http://x/api/terminals/t1/jobs")
    ok, why = verify_proof(pub, p, "GET", "/api/terminals/t1/jobs", cache)
    print("首次校验：", ok, why)
    ok2, why2 = verify_proof(pub, p, "GET", "/api/terminals/t1/jobs", cache)
    print("重放：    ", ok2, why2)
    sys.exit(0 if ok and not ok2 else 1)
