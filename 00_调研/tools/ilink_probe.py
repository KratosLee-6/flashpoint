"""直连 iLink Bot API 取证：微信「主动推送」到底能不能发？

背景：`hermes send --to weixin:...` 连续两次失败，报
  iLink sendmessage rate limited; cooldown active for 30.0s
但适配器的熔断阈值是 1，说明**第一次调用就被服务端拒了**。
本脚本绕过 Hermes 适配器，直接按 gateway/platforms/weixin.py 的协议
打 ilink/bot/sendmessage，把服务端原始返回码打出来，钉死根因。

取证三组对照：
  A. 不带 context_token（= 用户没先说话，纯主动推送）
  B. 带 context_token（= 用户先说过话，会话窗口内回复）
不打印任何密钥。
"""
import json
import os
import random
import urllib.request

ENV = os.path.expandvars(r"%LOCALAPPDATA%\hermes\.env")
ACC_DIR = os.path.expandvars(r"%LOCALAPPDATA%\hermes\weixin\accounts")
CHANNEL_VERSION = "2.2.0"
APP_CLIENT_VERSION = str((2 << 16) | (2 << 8) | 0)


def env():
    kv = {}
    with open(ENV, encoding="utf-8", errors="ignore") as f:
        for line in f:
            line = line.strip()
            if "=" in line and not line.startswith("#"):
                k, v = line.split("=", 1)
                kv[k.strip()] = v.strip().strip('"').strip("'")
    return kv


def post(base, token, endpoint, payload):
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    url = base.rstrip("/") + "/" + endpoint
    headers = {
        "Content-Type": "application/json",
        "AuthorizationType": "ilink_bot_token",
        "Content-Length": str(len(body.encode("utf-8"))),
        "X-WECHAT-UIN": str(random.randint(10**9, 10**10)),
        "iLink-App-Id": "bot",
        "iLink-App-ClientVersion": APP_CLIENT_VERSION,
        "Authorization": "Bearer " + token,
    }
    req = urllib.request.Request(url, data=body.encode("utf-8"), headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, json.loads(r.read().decode("utf-8", "ignore"))
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "ignore")[:400]
    except Exception as e:
        return None, f"{type(e).__name__}: {e}"


def main():
    kv = env()
    base = kv.get("WEIXIN_BASE_URL") or "https://ilinkai.weixin.qq.com"
    token = kv.get("WEIXIN_TOKEN") or ""
    account_id = kv.get("WEIXIN_ACCOUNT_ID") or ""
    to = kv.get("WEIXIN_HOME_CHANNEL") or ""
    print(f"[env] base={base} token_set={bool(token)} account={account_id[:8]}… to={to}")

    # 取 context_token（如果有）
    ctx = None
    p = os.path.join(ACC_DIR, f"{account_id}.context-tokens.json")
    if os.path.exists(p):
        try:
            d = json.load(open(p, encoding="utf-8"))
            ctx = d.get(to) or (list(d.values())[0] if d else None)
        except Exception as e:
            print("[ctx] 读取失败:", e)
    print(f"[ctx] context_token 存在={bool(ctx)}")

    def mkmsg():
        return {
            "from_user_id": "",
            "to_user_id": to,
            "client_id": f"probe-{random.randint(10**9,10**10)}",
            "message_type": 1,
            "message_state": 2,
            "item_list": [{"type": 1, "text_item": {"text": "【取证测试】iLink 主动推送探测（可忽略）"}}],
        }

    for label, with_ctx in (("A 不带 context_token（主动推送）", False),
                            ("B 带 context_token（会话窗口内回复）", True)):
        msg = mkmsg()
        if with_ctx and ctx:
            msg["context_token"] = ctx
        elif with_ctx and not ctx:
            print(f"[{label}] 跳过：没有 context_token")
            continue
        payload = {"msg": msg, "base_info": {"channel_version": CHANNEL_VERSION}}
        status, resp = post(base, token, "ilink/bot/sendmessage", payload)
        print(f"\n=== {label} ===")
        print("HTTP", status)
        if isinstance(resp, dict):
            keep = {k: resp.get(k) for k in ("ret", "errcode", "errmsg", "msg", "msgid", "message_id") if k in resp}
            print("关键返回:", json.dumps(keep, ensure_ascii=False))
            print("全量 keys:", list(resp.keys())[:15])
        else:
            print("原始返回:", resp)

    # --- 阶段 C：读接口连通性（判断是「token 失效」还是「只有发送被拒」）---
    print("\n=== C 读接口连通性（GET，不带 body）===")
    url = base.rstrip("/") + "/ilink/bot/getconfig"
    req = urllib.request.Request(url, headers={
        "iLink-App-Id": "bot",
        "iLink-App-ClientVersion": APP_CLIENT_VERSION,
        "AuthorizationType": "ilink_bot_token",
        "Authorization": "Bearer " + token,
    })
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            print("getconfig HTTP", r.status, r.read().decode("utf-8", "ignore")[:300])
    except urllib.error.HTTPError as e:
        print("getconfig HTTP", e.code, e.read().decode("utf-8", "ignore")[:300])
    except Exception as e:
        print("getconfig 异常:", type(e).__name__, str(e)[:200])


main()
