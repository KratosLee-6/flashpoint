#!/usr/bin/env python3
"""鉴权场景测试 —— 把「绕过防刷」的攻击逐个演一遍。

为什么单独建这个文件：**鉴权是防刷层的地板**。
地板漏了，上面堆的一切（信号分级、哈希比对、三条零成本规则）全是摆设 ——
攻击者根本不用碰规则，直接冒充终端上报就行了。

    python tests/test_auth.py          # 需要平台在跑：python server.py --port 8321

**这一轮修的两个洞（2026-09-17）**：
  洞① `token` 只在注册时签发，**全代码库没有一处校验它**。
       任何人可以轮询任意终端的任务、冒充任意终端上报 → 整层防刷被绕过。
  洞② 重注册一个已知 `terminal_id` 会把它**现有的 token 原样返回**。
       等于"知道 id 就拿到钥匙"。

**这一轮没修的（诚实标注）**：
  攻击者**自己**注册一台终端、自己给自己派任务、然后谎报结果 —— 这挡不住，
  因为他合法持有自己的 token。挡它要靠**证据链 + 机主规则**（signals.py），
  而那层的上限也只是"必须真下载过这个包"。所以最后一个用例故意演示这个残留，
  免得以后有人以为"加了鉴权就安全了"。
"""
from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

# ⚠️ 用**独立平台实例**跑（自己的端口 + 自己的临时数据目录），不再打 8321。
#    之前写死 `127.0.0.1:8321` = 演示平台，于是**跑一遍回归就往演示数据里灌一批
#    "受害者终端/攻击者终端"和它们上报的"安装成功"**。最坏的一次界面上显示
#    「24 个真装」—— 那全是测试痕迹，**是在虚报数据**。（2026-09-18 踩到）
#    见 tests/harness.py。
from harness import Platform                            # noqa: E402

BASE = ""          # 由 main() 里的 Platform 填上
PACK = "huayu-eval"
# ⚠️ 每次跑用**独立 owner**：否则第二遍跑时攻击者会命中规则③
#    （上一轮那台机器同 owner 已装过 → SAME_OWNER），
#    测的就不是"证据链"而是"同人多机"了。
#    （2026-09-17 实测：不隔离的话第二遍必挂 —— 而这恰好证明规则会叠加。）
RUN = uuid.uuid4().hex[:6]

PASS, FAIL = [], []


def ck(cond: bool, label: str, detail: str = ""):
    (PASS if cond else FAIL).append(label)
    print(f"  {'✓' if cond else '✗'} {label}" + (f"\n      {detail}" if detail else ""))


def req(method: str, path: str, body=None, token: str | None = None):
    """返回 (状态码, json)。**不抛异常** —— 我们要的正是错误码。"""
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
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


def _run() -> int:
    st, _ = req("GET", "/api/state")
    if st != 200:
        print(f"独立平台没起来（{BASE}）")
        return 2

    print("\n" + "═" * 68)
    print("准备：注册两台合法终端（注册本身是允许的 —— 谁都能有自己的终端）")
    print("═" * 68)
    _, victim = req("POST", "/api/terminals",
                    {"name": f"受害者终端-{RUN}", "owner": f"u_victim_{RUN}"})
    _, t2 = req("POST", "/api/terminals",
                {"name": f"攻击者终端-{RUN}", "owner": f"u_attacker_{RUN}"})
    vtid, vtok = victim["terminal_id"], victim["token"]
    atid, atok = t2["terminal_id"], t2["token"]
    print(f"  受害者 {vtid[:22]}…  token {vtok[:10]}…")
    print(f"  攻击者 {atid[:22]}…  token {atok[:10]}…")
    ck(bool(vtok) and bool(atok), "各自拿到 token")
    ck(vtok != atok, "两台终端的 token 不同")

    print("\n" + "═" * 68)
    print("攻击 A · 不带 token 轮询别人的任务（把派给别人的包拉走）")
    print("═" * 68)
    code, body = req("GET", f"/api/terminals/{vtid}/jobs?wait=0")
    print(f"  → HTTP {code}  {body.get('error','')}")
    ck(code == 401, "**无 token 轮询 → 401**（修前是 200，任务能被拉走）")

    print("\n" + "═" * 68)
    print("攻击 B · 拿自己的 token 去轮询别人的任务")
    print("═" * 68)
    code, body = req("GET", f"/api/terminals/{vtid}/jobs?wait=0", token=atok)
    print(f"  → HTTP {code}  {body.get('error','')}")
    ck(code == 401, "**拿错 token → 401**（token 隔离到终端，不是「有 token 就行」）")

    print("\n" + "═" * 68)
    print("攻击 C · 骗 token（重注册一个已知 terminal_id）")
    print("═" * 68)
    code, body = req("POST", "/api/terminals", {"terminal_id": vtid, "name": "我要劫持"})
    print(f"  → HTTP {code}  {str(body.get('error',''))[:80]}")
    ck(code == 401, "**知道 terminal_id 也要不到 token**（修前会原样返回别人的 token）")
    ck("token" not in body or body.get("token") != vtok,
       "响应里没有泄漏受害者 token")

    print("\n" + "═" * 68)
    print("攻击 D · 换身份（改 owner 规避「同一人多台机器」规则）")
    print("═" * 68)
    code, body = req("POST", "/api/terminals",
                     {"terminal_id": vtid, "owner": "u_someone_else"}, token=vtok)
    print(f"  → HTTP {code}  {str(body.get('error',''))[:90]}")
    ck(code == 409, "**owner 不可改 → 409**（允许随时改 = 规则形同虚设）")

    print("\n" + "═" * 68)
    print("攻击 E · ⭐ 核心：冒充终端伪造一条「安装并跑通」")
    print("═" * 68)
    print("  这是最要命的一条 —— 它绕过的不是规则，是**整层防刷**：")
    print("  攻击者只需 POST 一个 {verify_ok:true}，就能凭空造出 VERIFIED 信号，")
    print("  而且注册无限个终端 = 无限个「独立终端」。")
    # 给受害者派个真任务，拿到真实 job_id
    code, pushed = req("POST", "/api/push", {"pack_id": PACK, "terminal_ids": [vtid]})
    jid = (pushed.get("jobs") or [{}])[0].get("job_id", "")
    print(f"  （先给受害者派任务 {jid}，模拟一个真实存在的 job）")
    forged = {"verify_ok": True, "status": "VERIFIED", "steps": [], "log": "伪造", "proof": None}
    if jid:
        code, _ = req("POST", f"/api/jobs/{jid}/result", forged)          # 无 token
        ck(code == 401, "**无 token 伪造上报 → 401**（修前是 200，防刷直接失效）")
        code, _ = req("POST", f"/api/jobs/{jid}/result", forged, token=atok)   # 别人的 token
        ck(code == 401, "**拿别人的 token 替它上报 → 401**（任务必须属于这个终端）")
        code, _ = req("POST", f"/api/jobs/{jid}/result", forged, token=vtok)   # 正确 token
        ck(code == 200, "带对 token 才放行（正常路径不受影响）")
    else:
        ck(False, "没能派发任务，攻击 E 没测成", str(pushed)[:200])

    print("\n" + "═" * 68)
    print("诚实标注 · 鉴权**挡不住**的那一半（别以为加了鉴权就安全了）")
    print("═" * 68)
    print("  攻击者**自己**注册终端、自己给自己派任务、然后谎报结果 —— 挡不住，")
    print("  因为他合法持有自己的 token。剩下的防线只有两条：")
    print("    ① 证据链（必须真下载过这个包，哈希才对得上）→ 最多拿到 VERIFIED 0.6")
    print("    ② AUDITED 才换繁殖权，而它要抽查（v0.5）")
    print("  下面演示：不装、不带证据直接上报 → 只能拿到 UNVERIFIED，不是 VERIFIED。")
    code, pushed2 = req("POST", "/api/push", {"pack_id": PACK, "terminal_ids": [atid]})
    jid2 = (pushed2.get("jobs") or [{}])[0].get("job_id", "")
    if jid2:
        code, out = req("POST", f"/api/jobs/{jid2}/result",
                        {"verify_ok": True, "status": "VERIFIED", "steps": [], "log": "没装就报"},
                        token=atok)
        print(f"  → HTTP {code}  任务状态 {out.get('status')}")
        sigs = req("GET", "/api/state")[1].get("signals") or []
        mine = [s for s in sigs if s["terminal_id"] == atid]
        lv = mine[-1]["level"] if mine else "(无)"
        print(f"     它拿到的信号档位：{lv}")
        ck(lv == "UNVERIFIED", "**没证据只能拿 UNVERIFIED 0.3**，拿不到 VERIFIED 0.6")
        ck(lv != "VERIFIED", "「谎报 + 有效 token」不等于「已验证」")

    print("\n" + "═" * 68)
    print(f"结果：{len(PASS)} 通过 / {len(FAIL)} 失败")
    for f in FAIL:
        print(f"  ✗ {f}")
    return 1 if FAIL else 0


def main() -> int:
    """起一个**独立的**平台实例，跑完就删 —— 演示数据一点都不碰。

    为什么要包一层：测试会注册终端、推任务、上报安装结果。
    打演示平台的话，这些都会**留痕并显示在界面上** ——
    界面上写着"N 个真装"，而 N 是测试跑出来的，那就是虚报。
    """
    global BASE
    plat = Platform().start()
    BASE = plat.base
    try:
        return _run()
    finally:
        plat.stop()


if __name__ == "__main__":
    sys.exit(main())
