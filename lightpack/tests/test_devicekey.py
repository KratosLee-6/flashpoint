#!/usr/bin/env python3
"""设备密钥攻击场景测试 —— 逐个演一遍"偷走 token 也想冒充这台终端"。

    python tests/test_devicekey.py          # 需要平台在跑：python server.py --port 8321

**这一层解决什么**：现在的 token 会出现在日志 / 代理 / 进程内存 / 本地 state.json 里，
**复制走就能用，换台机器一样能用**。加了设备签名之后：
光有 token 没用，还得有**那台机器上的私钥**（私钥从不出机器）。

诚实边界（这些**不是**这层能解决的）：
  · 攻击者可以自己注册终端 + 自己的密钥 → 那是**账号/机主上限 + 行为检测**的活
  · 没有设备密钥的终端走降级通道（放行但如实标注）→ 冷启动期不得不这样

对照：为什么不用 MAC 地址，见 devicekey.py 顶部注释（含实测理由）。
"""
from __future__ import annotations

import base64
import json
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

import devicekey                                            # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))

# ⚠️ 独立平台实例（自己的端口 + 临时数据目录）—— 不再打 8321 = 演示平台。
#    否则跑一遍回归就往演示数据里灌一批测试终端和"安装成功"。
#    最坏一次界面显示「24 个真装」，全是测试痕迹。见 tests/harness.py。
from harness import Platform                                # noqa: E402

BASE = ""          # 由 main() 里的 Platform 填上
PACK = "huayu-eval"
RUN = uuid.uuid4().hex[:6]

PASS, FAIL = [], []


def ck(cond: bool, label: str, detail: str = ""):
    (PASS if cond else FAIL).append(label)
    print(f"  {'✓' if cond else '✗'} {label}" + (f"\n      {detail}" if detail else ""))


def req(method: str, path: str, body=None, token=None, proof=None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if proof:
        headers["DPoP"] = proof
    r = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(r, timeout=20) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read().decode("utf-8") or "{}")
        except Exception:
            return e.code, {}
    except Exception as e:
        return 0, {"error": repr(e)}


def _sign_raw(pem: str, payload: dict) -> str:
    """按 devicekey 的格式签一个**自定义 payload**（用来造过期/篡改的样本）。"""
    from cryptography.hazmat.primitives import serialization
    priv = serialization.load_pem_private_key(pem.encode("ascii"), password=None)
    seg = devicekey._b64e(json.dumps(payload, separators=(",", ":"),
                                     sort_keys=True).encode())
    return f"{seg}.{devicekey._b64e(priv.sign(seg.encode('ascii')))}"


def _run() -> int:
    st, _ = req("GET", "/api/state")
    if st != 200:
        print(f"独立平台没起来（{BASE}）")
        return 2

    if not devicekey.HAVE_CRYPTO:
        print("缺 cryptography，跳过：pip install cryptography")
        return 2

    print("\n" + "═" * 70)
    print("准备：两台各自带设备密钥的终端（受害者 / 攻击者）")
    print("═" * 70)
    v_pem, v_pub = devicekey.gen_keypair()
    a_pem, a_pub = devicekey.gen_keypair()
    _, victim = req("POST", "/api/terminals",
                    {"name": f"受害终端-{RUN}", "owner": f"u_victim_{RUN}",
                     "device_pubkey": v_pub})
    _, att = req("POST", "/api/terminals",
                 {"name": f"攻击终端-{RUN}", "owner": f"u_attacker_{RUN}",
                  "device_pubkey": a_pub})
    vtid, vtok = victim["terminal_id"], victim["token"]
    atid, atok = att["terminal_id"], att["token"]
    print(f"  受害者 {vtid}  公钥 {v_pub[:16]}…")
    print(f"  攻击者 {atid}  公钥 {a_pub[:16]}…")
    ck(victim.get("device_pubkey") == v_pub, "注册时登记了设备公钥")
    ck(vtok != atok and v_pub != a_pub, "两台终端的 token 与密钥都不同")

    jpath = f"/api/terminals/{vtid}/jobs"

    print("\n" + "═" * 70)
    print("攻击 A · ⭐ 只有 token，没有私钥（最常见：token 从日志/内存/文件泄漏）")
    print("═" * 70)
    code, body = req("GET", jpath + "?wait=0", token=vtok)
    print(f"  → HTTP {code}  {str(body.get('error', ''))[:80]}")
    ck(code == 401, "**光有 token 进不去** —— 这是本轮加的最关键一道")
    ck("签名" in str(body.get("error", "")), "理由要说清是签名问题，不是 token 问题")

    print("\n" + "═" * 70)
    print("攻击 B · 用自己的私钥冒充别人的终端")
    print("═" * 70)
    p = devicekey.make_proof(a_pem, "GET", BASE + jpath + "?wait=0")
    code, body = req("GET", jpath + "?wait=0", token=vtok, proof=p)
    print(f"  → HTTP {code}  {str(body.get('error', ''))[:80]}")
    ck(code == 401, "**攻击者用自己的私钥签 → 401**（签名对不上那台终端的公钥）")

    print("\n" + "═" * 70)
    print("攻击 C · 篡改 proof（改掉绑定的路径，不重签）")
    print("═" * 70)
    good = devicekey.make_proof(v_pem, "GET", BASE + jpath + "?wait=0")
    seg, _, sig = good.partition(".")
    raw = json.loads(devicekey._b64d(seg))
    raw["htu"] = BASE + "/api/state"                    # 换一个目标
    tampered = devicekey._b64e(json.dumps(raw, separators=(",", ":"),
                                          sort_keys=True).encode()) + "." + sig
    code, body = req("GET", jpath + "?wait=0", token=vtok, proof=tampered)
    print(f"  → HTTP {code}  {str(body.get('error', ''))[:80]}")
    ck(code == 401, "**篡改内容后签名失效 → 401**（签名覆盖了 payload）")

    print("\n" + "═" * 70)
    print("攻击 D · 重放（同一个 proof 用两次）")
    print("═" * 70)
    fresh = devicekey.make_proof(v_pem, "GET", BASE + jpath + "?wait=0")
    c1, _ = req("GET", jpath + "?wait=0", token=vtok, proof=fresh)
    c2, b2 = req("GET", jpath + "?wait=0", token=vtok, proof=fresh)
    print(f"  第一次 HTTP {c1} / 第二次 HTTP {c2}  {str(b2.get('error',''))[:60]}")
    ck(c1 == 200, "第一次正常放行")
    ck(c2 == 401, "**第二次被拒（重放）** —— 一次性 jti 起作用了")

    print("\n" + "═" * 70)
    print("攻击 E · 过期 proof（自己签一个 20 分钟前的）")
    print("═" * 70)
    old = _sign_raw(v_pem, {"htm": "GET", "htu": BASE + jpath + "?wait=0",
                            "iat": int(time.time()) - 1200, "jti": uuid.uuid4().hex})
    code, body = req("GET", jpath + "?wait=0", token=vtok, proof=old)
    print(f"  → HTTP {code}  {str(body.get('error', ''))[:80]}")
    ck(code == 401, "**过期 proof → 401**（时间窗生效）")

    print("\n" + "═" * 70)
    print("攻击 F · 一个合法 proof 拿去调别的接口（方法/路径绑定）")
    print("═" * 70)
    p_get = devicekey.make_proof(v_pem, "GET", BASE + jpath + "?wait=0")
    code, body = req("POST", f"/api/terminals/{vtid}/retire", {}, token=vtok, proof=p_get)
    print(f"  → HTTP {code}  {str(body.get('error', ''))[:80]}")
    ck(code == 401, "**GET 的 proof 不能用来 POST**（方法绑定生效）")

    print("\n" + "═" * 70)
    print("正常路径：带对签名")
    print("═" * 70)
    p_ok = devicekey.make_proof(v_pem, "GET", BASE + jpath + "?wait=0")
    code, _ = req("GET", jpath + "?wait=0", token=vtok, proof=p_ok)
    ck(code == 200, "带对签名 → 200（诚实用户不受影响）")

    print("\n" + "═" * 70)
    print(f"机主活跃终端上限（当前 {RUN} 这轮新 owner 应为 3 台）")
    print("═" * 70)
    owner = f"u_cap_{RUN}"
    made, codes = [], []
    for i in range(4):
        pem_i, pub_i = devicekey.gen_keypair()
        c, r = req("POST", "/api/terminals",
                   {"name": f"限额测试机{i+1}", "owner": owner,
                    "device_pubkey": pub_i})
        codes.append(c)
        made.append({"tid": r.get("terminal_id"), "token": r.get("token"),
                     "pem": pem_i})
    print(f"  连开 4 台的返回码：{codes}")
    ck(codes[:3] == [201, 201, 201], "前 3 台正常注册")
    ck(codes[3] == 409, "**第 4 台被拒（409）** —— 一个机主最多 3 台活跃终端")
    c, r4 = req("POST", "/api/terminals", {"name": "第4台重试", "owner": owner})
    ck("已经有 3 台活跃终端" in str(r4.get("error", "")),
       "拒绝理由说清了是上限问题", str(r4.get("error", ""))[:110])

    print("\n" + "═" * 70)
    print("退役：释放名额（而不是删记录 —— 信号历史要留着）")
    print("═" * 70)
    m1 = made[0]
    rp = devicekey.make_proof(m1["pem"], "POST",
                              BASE + f"/api/terminals/{m1['tid']}/retire")
    c, r = req("POST", f"/api/terminals/{m1['tid']}/retire", {},
               token=m1["token"], proof=rp)
    print(f"  → HTTP {c}  {str(r)[:100]}")
    ck(c == 200, "带对 token+签名可以退役自己的终端")
    if c == 200:
        c2, r2 = req("POST", "/api/terminals",
                     {"name": "退役后第4台", "owner": owner,
                      "device_pubkey": devicekey.gen_keypair()[1]})
        ck(c2 == 201, "**退役后名额释放，第 4 台能注册了**")

    print("\n" + "═" * 70)
    print("退役后的终端不能再上报")
    print("═" * 70)
    rp2 = devicekey.make_proof(m1["pem"], "GET",
                               BASE + f"/api/terminals/{m1['tid']}/jobs?wait=0")
    c, r = req("GET", f"/api/terminals/{m1['tid']}/jobs?wait=0",
               token=m1["token"], proof=rp2)
    print(f"  → HTTP {c}  {str(r.get('error',''))[:90]}")
    ck(c == 403, "**退役终端 → 403**（不再能上报，也不能占名额）")

    print("\n" + "═" * 70)
    print("退役要签名 —— 不是谁都能踢别人的机器")
    print("═" * 70)
    c, r = req("POST", f"/api/terminals/{made[1]['tid']}/retire", {},
               token=made[1]["token"], proof="x.y")
    ck(c == 401, "坏签名退役 → 401")

    print("\n" + "═" * 70)
    print(f"结果：{len(PASS)} 通过 / {len(FAIL)} 失败")
    for f in FAIL:
        print(f"  ✗ {f}")
    return 1 if FAIL else 0


def main() -> int:
    """起一个**独立的**平台实例，跑完就删 —— 演示数据一点都不碰。"""
    global BASE
    plat = Platform().start()
    BASE = plat.base
    try:
        return _run()
    finally:
        plat.stop()


if __name__ == "__main__":
    sys.exit(main())
