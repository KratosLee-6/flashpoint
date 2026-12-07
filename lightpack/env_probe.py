#!/usr/bin/env python3
"""环境指纹 —— 给这台机器的 AI 环境拍一张**只看能力、不看密钥**的照片。

为什么需要它（这是「自我进化」能不能落地的地基）

    总纲 §3 定的三条硬约束里，第一条是「**模型是配置不是代码**」。
    它的好处是"换个模型不用改一行代码" —— 但好处要成立，得有个机制
    **发现"配置变了"**。没有它，"模型升级了"这件事产品永远不知道，
    所谓"自我进化"就只是一句口号。

    所以：每次终端回报心跳时，捎带一句"我这台机器的模型清单是这些"。
    清单变了 → 台上所有包**自动重测一遍**（见 retest.py）。

⚠️ **这个模块只往外送模型的名字，绝不送任何值。**

    环境变量里躺着 API key。指纹里出现一个 key 的**值**，
    就等于把密钥上传到了平台。所以这里做了三重保证：
      ① 白名单：只有名字**长得像模型**的变量才会被采集
      ② 值要过 `_looks_like_model()` 才收 —— API key 长得不像模型名
      ③ 最后再跑一遍 `assert_no_secret()` 兜底（宁可指纹变空，也不让它带密钥）

    三重是刻意的：单靠白名单，某天有人加个 `MY_MODEL_KEY` 就漏了。
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path

# ── 采集规则 ────────────────────────────────────────────────────────

# 变量名里出现这些词，才可能是"模型名"（而不是"密钥"）
NAME_HINTS = ("MODEL", "MODELS")

# 名字里出现这些词 → **直接排除**（即使名字含 MODEL）
# 例：`MODEL_API_KEY`、`MODELS_TOKEN` 是密钥不是模型名
NAME_DENY = ("KEY", "TOKEN", "SECRET", "PASSWORD", "PASSWD", "CRED",
             "AUTH", "SIG", "CERT", "COOKIE", "SESSION", "BEARER")

# 模型名的形状：字母数字，可带 . _ - : /，8~64 位，必须含字母
MODEL_SHAPE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._\-:/]{5,63}$")

# 密钥的典型形状 —— 分两套，**用途不同，不能混**：
#
#   VALUE_SECRET_SHAPES  带 `^...$` 锚点，用来判断**一个完整的值**像不像密钥
#                        （`_looks_like_model()` 用的）
#   TEXT_SECRET_PATTERNS 不带锚点，用来在**一整段文本**里搜密钥
#                        （`assert_no_secret()` 用的）
#
# ⚠️ 这两套混用过一次，代价是一道安全闸门**彻底失效**：
#    原来 `assert_no_secret` 拿锚点图案去 finditer 一段 JSON，
#    而 `^sk-` 在 `{"X": "sk-ant-..."}` 里永远匹配不到（`^` 只认字符串开头）
#    → **兜底检查从来没拦下过任何东西**，但代码看起来是对的。
#    是 `tests/test_retest.py` ② 那条"手工塞密钥该被拦住"把它抓出来的。
#    教训：安全代码的"没报错"不等于"在工作"，必须有攻击场景去证明它真的会拦。
SECRET_SHAPES = (
    re.compile(r"^sk-", re.I),
    re.compile(r"^ak-", re.I),
    re.compile(r"^Bearer\s", re.I),
    re.compile(r"^[A-Za-z0-9+/]{40,}={0,2}$"),   # 长 base64/hex 串
    re.compile(r"^[0-9a-f]{32,}$", re.I),        # 长十六进制
)

TEXT_SECRET_PATTERNS = (
    re.compile(r"sk-[A-Za-z0-9_\-]{12,}"),
    re.compile(r"ak-[A-Za-z0-9_\-]{12,}"),
    re.compile(r"Bearer\s+[A-Za-z0-9._\-]{12,}"),
    re.compile(r"eyJ[A-Za-z0-9._\-]{16,}"),                 # JWT
    re.compile(r"[A-Za-z0-9+/]{40,}={0,2}"),                # 长 base64
    re.compile(r"[0-9a-fA-F]{32,}"),                        # 长 hex
)


def _looks_like_model(v: str) -> bool:
    """这个**值**像模型名吗？

    故意严格 —— 判错两个方向的代价不对称：
      把密钥当模型名 → **泄漏**（不可挽回）
      把模型名漏掉   → 指纹少一项（下次重测晚一点，可挽回）
    """
    v = (v or "").strip()
    if not MODEL_SHAPE.match(v):
        return False
    if not re.search(r"[A-Za-z]", v):
        return False
    for pat in SECRET_SHAPES:
        if pat.match(v):
            return False
    # 全大写下划线 = 像环境变量名/枚举，不像模型 id
    if re.fullmatch(r"[A-Z0-9_]+", v):
        return False
    return True


def assert_no_secret(d: dict) -> None:
    """兜底闸门 —— **宁可指纹变空，也不让它带密钥出门。**

    前面两道（白名单 + 形状）是"尽量别采错"，这一道是"采错了也拦得住"。
    分层防御的意义就在这里：单一规则写错时不至于直接漏。

    ⚠️ 这里必须用 `TEXT_SECRET_PATTERNS`（不锚点），**不能用 `SECRET_SHAPES`**。
       用锚点图案去 finditer 一段 JSON 的话，`^sk-` 永远匹配不到 ——
       闸门会在"看起来有这道检查"的情况下**一次都不拦**。
       （2026-09-18 实际发生过，被 `tests/test_retest.py` ② 抓出来。）
    """
    blow = json.dumps(d, ensure_ascii=False)
    for pat in TEXT_SECRET_PATTERNS:
        m = pat.search(blow)
        if m and len(m.group(0)) >= 16:
            raise ValueError(
                f"指纹里出现了疑似密钥的串（{len(m.group(0))} 位，已隐藏）—— 拒绝上报")


def probe(env: dict | None = None, env_file: Path | None = None) -> dict:
    """采集环境指纹。

    `env`   直接给一份环境字典（测试用）
    `env_file`  从 .env 读（终端那边的常规用法）

    返回（**永远不含值之外的敏感信息**）：
        {
          "models": {"ANTHROPIC_MODEL": "claude-...", ...},   # 名字 → 模型 id
          "providers": ["anthropic", "minimax", ...],          # 从变量名推
          "n_vars": 40,                                        # 看到几个变量（只是个数量）
          "fp": "sha256:..."                                   # 模型清单的哈希
        }
    """
    if env is None:
        env = {}
        if env_file and Path(env_file).is_file():
            for line in Path(env_file).read_text(encoding="utf-8",
                                                 errors="replace").splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, _, v = line.partition("=")
                env[k.strip()] = v.strip().strip('"').strip("'")
        # 再叠上进程环境（.env 里的优先，因为那才是 agent 真正用的）
        for k, v in os.environ.items():
            env.setdefault(k, v)

    models: dict[str, str] = {}
    for k, v in env.items():
        ku = k.upper()
        if not any(h in ku for h in NAME_HINTS):
            continue
        if any(d in ku for d in NAME_DENY):
            continue
        if not _looks_like_model(v):
            continue
        models[k] = v.strip()

    # provider 从变量名前缀推（ANTHROPIC_MODEL → anthropic）
    providers = sorted({k.split("_")[0].lower() for k in models if "_" in k})

    fp_src = json.dumps({"models": models, "providers": providers},
                        sort_keys=True, ensure_ascii=False)
    out = {
        "models": models,
        "providers": providers,
        "n_vars": len(env),
        "fp": "sha256:" + hashlib.sha256(fp_src.encode()).hexdigest()[:16],
    }
    assert_no_secret(out)
    return out


def diff(old: dict | None, new: dict) -> dict:
    """两张指纹的差别。**只比模型清单，不比变量个数**（个数会因无关变量抖动）。"""
    om = (old or {}).get("models") or {}
    nm = new.get("models") or {}
    added = {k: v for k, v in nm.items() if k not in om}
    removed = {k: v for k, v in om.items() if k not in nm}
    upgraded = {k: {"from": om[k], "to": nm[k]}
                for k in om if k in nm and om[k] != nm[k]}
    changed = bool(added or removed or upgraded) or not old
    return {
        "changed": changed,
        "first_time": not old,
        "added": added,          # 新增的模型配置
        "removed": removed,      # 删掉的
        "upgraded": upgraded,    # **同名变量换了模型 id —— 这就是"换代"**
        "old_fp": (old or {}).get("fp"),
        "new_fp": new.get("fp"),
    }
