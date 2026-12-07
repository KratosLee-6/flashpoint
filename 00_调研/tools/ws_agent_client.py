"""最小外部客户端 —— 证明「第三方 App 能通过 hermes serve 驱动 AI 引擎」。

协议来源（源码里的自述）：
  web/src/lib/gatewayClient.ts 头部注释
    const gw = new GatewayClient()
    await gw.connect()
    const { session_id } = await gw.request("session.create")
    gw.on("message.delta", (ev) => ...)
    await gw.request("prompt.submit", { session_id, text: "hi" })

鉴权：loopback 模式下 WS 走 `?token=<页面里的 __HERMES_SESSION_TOKEN__>`。

用法：
  python ws_agent_client.py "你的问题"
"""
import asyncio
import json
import re
import sys
import urllib.request

import websockets

BASE = "http://127.0.0.1:9119"
WS_PATH = "/api/ws"


def fetch_token():
    with urllib.request.urlopen(BASE + "/", timeout=10) as r:
        html = r.read().decode("utf-8", "ignore")
    m = re.search(r'__HERMES_SESSION_TOKEN__="([^"]+)"', html)
    return m.group(1) if m else None


async def main(prompt: str):
    token = fetch_token()
    url = f"{BASE.replace('http', 'ws')}{WS_PATH}?token={token}"
    req_id = 0
    pending = {}
    chunks = []

    async with websockets.connect(url, open_timeout=10, max_size=None) as ws:
        print(f"[连接] {WS_PATH} ✅ JSON-RPC 2.0")

        async def call(method, params=None):
            nonlocal req_id
            req_id += 1
            rid = f"py-{req_id}"
            fut = asyncio.get_event_loop().create_future()
            pending[rid] = fut
            await ws.send(json.dumps({"jsonrpc": "2.0", "id": rid,
                                      "method": method, "params": params or {}}))
            return await asyncio.wait_for(fut, timeout=180)

        async def reader():
            async for raw in ws:
                try:
                    d = json.loads(raw)
                except Exception:
                    continue
                if "id" in d and d["id"] in pending:
                    fut = pending.pop(d["id"])
                    if not fut.done():
                        fut.set_result(d)
                    continue
                params = d.get("params") or {}
                etype = params.get("type")
                if etype == "message.delta":
                    t = (params.get("payload") or {}).get("text") or ""
                    if t:
                        chunks.append(t)
                elif etype in ("message.complete", "turn.complete", "session.idle"):
                    print(f"[事件] {etype}")

        task = asyncio.create_task(reader())

        r = await call("session.create", {})
        sid = ((r.get("result") or {}).get("session_id")) or ""
        print(f"[1] session.create → session_id={sid[:20]}…")

        await call("prompt.submit", {"session_id": sid, "text": prompt})
        print(f"[2] prompt.submit → {prompt!r}")

        # 等流式输出稳定（连续静默即停止）
        for _ in range(60):
            await asyncio.sleep(1)
            if chunks and "(done)" in "".join(chunks):
                break
            if len(chunks) > 0:
                # 收到内容后等 3 秒无新增即认为结束
                n = len(chunks)
                await asyncio.sleep(3)
                if len(chunks) == n:
                    break
        task.cancel()

    text = "".join(chunks).strip()
    print(f"[3] AI 回话（流式 delta 拼接）:\n{text[:800]}")
    print(f"[结论] 外部进程经 /api/ws 驱动 agent：{'成功 ✅' if text else '未取到内容 ⚠️'}")


if __name__ == "__main__":
    p = sys.argv[1] if len(sys.argv) > 1 else "只回复三个字：接通了"
    asyncio.run(main(p))
