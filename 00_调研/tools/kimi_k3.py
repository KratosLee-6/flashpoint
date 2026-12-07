#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Kimi K3 (256k) 批量文本引擎 —— 给调研 subagent 处理大批量文本用。

用法（MSYS bash）：
    python "E:/工作/01_业务/【汐构科技】/客户跟进/AI闪光点/00_调研/tools/kimi_k3.py" \
        --prompt-file "C:/Users/Admin/AppData/Local/Temp/ask.md" \
        --out "C:/Users/Admin/AppData/Local/Temp/answer.md"

或管道：
    echo "你的问题" | python .../kimi_k3.py

要点：
  - 模型 id 是 `k3`（不是 kimi-k3-256，写错会 401 "Please set model id as `k3`"）
  - 端点 = hermes/.env 里的 KIMI_BASE_URL + /v1/chat/completions
  - 凭据从 .env 现场读取，不打印、不落盘
  - 用途：把抓下来的长网页/长列表丢给它做结构化抽取；它**没有联网能力**，不要拿它当搜索引擎
"""
import argparse
import json
import os
import sys
import urllib.request

ENV_PATH = os.path.expandvars(r"%LOCALAPPDATA%\hermes\.env")


def load_env(path=ENV_PATH):
    kv = {}
    try:
        with open(path, encoding="utf-8", errors="ignore") as f:
            for line in f:
                line = line.strip()
                if "=" in line and not line.startswith("#"):
                    k, v = line.split("=", 1)
                    kv[k.strip()] = v.strip()
    except FileNotFoundError:
        pass
    return kv


def ask(prompt, system=None, max_tokens=8000, temperature=0.3):
    kv = load_env()
    base = (kv.get("KIMI_BASE_URL") or "https://api.kimi.com/coding").rstrip("/")
    key = kv.get("KIMI_API_KEY") or kv.get("KIMI_CN_API_KEY")
    if not key:
        raise SystemExit("no KIMI key found in .env")
    msgs = []
    if system:
        msgs.append({"role": "system", "content": system})
    msgs.append({"role": "user", "content": prompt})
    body = json.dumps({
        "model": "k3",
        "messages": msgs,
        "max_tokens": max_tokens,
        "temperature": temperature,
    }).encode("utf-8")
    req = urllib.request.Request(
        base + "/v1/chat/completions",
        data=body,
        headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=600) as r:
        d = json.loads(r.read().decode("utf-8"))
    return d["choices"][0]["message"]["content"], d.get("usage", {})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--prompt-file")
    ap.add_argument("--out")
    ap.add_argument("--system-file")
    ap.add_argument("--max-tokens", type=int, default=8000)
    a = ap.parse_args()

    if a.prompt_file:
        with open(a.prompt_file, encoding="utf-8") as f:
            prompt = f.read()
    else:
        prompt = sys.stdin.read()
    system = None
    if a.system_file:
        with open(a.system_file, encoding="utf-8") as f:
            system = f.read()

    text, usage = ask(prompt, system, a.max_tokens)
    print("[usage]", usage, file=sys.stderr)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(text)
        print("[written]", a.out, file=sys.stderr)
    else:
        print(text)


if __name__ == "__main__":
    main()
