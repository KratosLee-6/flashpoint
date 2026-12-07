#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""闪光点 · 采集器 v0.2

把本机各个 agent 的会话，归一化成统一对象「光点」：
    一个光点 = 一次值得留存的产出（会话/任务）

数据源（全部只读，不动任何原文件）：
    hermes  %LOCALAPPDATA%/hermes/state.db   sessions / messages 表（1033 会话 / 109k 消息）
    claude  ~/.claude/projects/**/*.jsonl    31 个会话
    codex   ~/.codex/sessions/**/rollout-*.jsonl  90 个会话

v0.2 相对 v0.1 的关键修复：**归位**
    v0.1 归位率 9/1121（Hermes 会话没有 cwd）。
    v0.2 用三级证据链归位，每一级都记进 place_evidence：
      ① 路径直证  —— 会话里出现 `E:\\工作\\...` 字样（Hermes 从 messages 抽，Claude/Codex 用 cwd）
      ② cwd 解析  —— Claude/Codex 自带 cwd
      ③ 词表匹配  —— 标题 / 活动描述命中 E:\\工作 目录树里的项目名
      命不中就是「未归位」，**不猜**。

设计原则（跟财税 Demo 同一条）：**每个分数都能点回原始证据。**
score_parts 每一项都带 evidence；归位带 place_evidence。
"""
from __future__ import annotations

import glob
import json
import os
import re
import sqlite3
import time
from datetime import datetime, timezone

HOME = os.path.expanduser("~")
HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
os.makedirs(DATA, exist_ok=True)

HERMES_DB = os.path.join(os.environ.get("LOCALAPPDATA", ""), "hermes", "state.db")
CLAUDE_GLOB = os.path.join(HOME, ".claude", "projects", "**", "*.jsonl")
CODEX_GLOB = os.path.join(HOME, ".codex", "sessions", "**", "rollout-*.jsonl")
WORK_ROOT = r"E:\工作"

IDENTITY_RULES = [
    ("【汐构科技】", "汐构合伙人"),
    ("固垒", "固垒打工人"),
    ("画语", "教育课程"),
    ("KratosLee小红书", "个人社媒"),
    ("自媒体品牌搭建", "个人社媒"),
    ("AI闪光点", "汐构合伙人"),
]

GENERIC_DIRS = {
    "images", "img", "docs", "doc", "src", "data", "assets", "dist", "output", "out",
    "tmp", "temp", "node_modules", "scripts", "tests", "test", "web", "app", "demo",
    "screenshots", "archive", "_archive", "references", "templates", "static", "public",
    "venv", ".venv", ".git", "build", "cache", "logs", "media", "video", "audios", "audio",
}
GENERIC_EXT = (".lnk", ".tmp", ".bak", ".ini", ".cfg")


# ---------------------------------------------------------------- 项目词表

def load_lexicon(root: str = WORK_ROOT, max_depth: int = 3) -> dict:
    """扫 E:\\工作 目录树建「项目名 → 完整路径」词表，用于标题兜底归位。"""
    lex: dict[str, str] = {}
    if not os.path.isdir(root):
        return lex
    root_parts = len(os.path.normpath(root).split(os.sep))

    def walk(d: str, depth: int):
        if depth > max_depth:
            return
        try:
            entries = os.scandir(d)
        except (PermissionError, OSError):
            return
        with entries:
            for e in entries:
                try:
                    if not e.is_dir():
                        continue
                except OSError:
                    continue
                name = e.name
                if name.startswith(".") or name in GENERIC_DIRS:
                    continue
                if len(name) < 3:
                    continue
                # 只收录 >=4 个字符的名字做标题匹配（避免"旅游""珠宝"这类过泛词误命中）
                if len(name) >= 4 and name not in lex:
                    lex[name] = e.path
                walk(e.path, depth + 1)

    walk(root, 1)
    return lex


PATH_RE = re.compile(r"([A-Za-z]:[\\/][^\s\"'<>|*?\n\r]{2,240})")
_TRIM_CHARS = "`）)】」”\"'，。、；：！？…" + "\\/"


def paths_in(text: str) -> list[str]:
    """抽出候选路径（不验证）。正斜杠反斜杠都认。"""
    if not text:
        return []
    out = []
    for m in PATH_RE.findall(text):
        if WORK_ROOT.lower() in m.replace("/", "\\").lower():
            out.append(m)
    return out


def resolve_existing(raw: str) -> str | None:
    """把候选路径收敛到磁盘上**真实存在**的目录。

    路径后面常常粘着中文句子（`E:\\工作\\小说工程第1卷`），所以先按分隔符砍段，
    再从尾部逐字符回退，直到 os.path.isdir 为真。
    **不存在就不算数** —— 归位不接受猜测。
    """
    p = raw.replace("/", "\\").rstrip(_TRIM_CHARS).strip()
    if not p or not os.path.isdir(WORK_ROOT):
        return None
    # 先整体试
    if os.path.isdir(p):
        return p
    # 逐字符回退（上限 40 次，覆盖中文后缀长度）
    for i in range(1, min(len(p) - 1, 40)):
        cand = p[:-i]
        cand = cand.rstrip(_TRIM_CHARS + " \\")
        if len(cand) <= len(WORK_ROOT):
            break
        if WORK_ROOT.lower() not in cand.lower():
            break
        if os.path.isdir(cand):
            return cand
    return None


def parse_place(cwd: str | None):
    """从路径解析 (身份, 大类, 项目)。"""
    if not cwd:
        return ("未归位", "", "")
    norm = cwd.replace("/", "\\").strip('"').strip()
    idx = norm.lower().find(WORK_ROOT.lower())
    rel = norm[idx + len(WORK_ROOT):].strip("\\") if idx >= 0 else ""

    identity = "未归位"
    for key, name in IDENTITY_RULES:
        if key in norm:
            identity = name
            break

    segs = [s for s in rel.split("\\") if s]
    big = segs[0] if segs else ""
    project = ""
    if segs:
        last = segs[-1]
        if last.lower().endswith(GENERIC_EXT):
            last = os.path.splitext(last)[0]
        project = segs[-2] if (last.lower() in GENERIC_DIRS and len(segs) >= 2) else last
    # 项目名必须是真名字：≥2 字符，且含至少一个中日韩字或字母数字（挡掉 "..." "`" 这类垃圾）
    if project and (len(project) < 2 or not re.search(r"[\u4e00-\u9fffA-Za-z0-9]", project)):
        project = ""
    return (identity, big, project)


def place_by_lexicon(text: str, lex: dict) -> str | None:
    """标题/描述里命中项目名 → 返回该项目完整路径。取最长命中（更具体）。"""
    if not text:
        return None
    hits = [(name, path) for name, path in lex.items() if name in text]
    if not hits:
        return None
    hits.sort(key=lambda x: -len(x[0]))
    return hits[0][1]


# ---------------------------------------------------------------- 10 分制打分

def score_lightpoint(lp: dict) -> tuple[float, dict]:
    """10 分制「值得归档度」——**不是「做得好不好」**。

    v0.1 只衡量"这件东西够不够格收进档案柜"，每一项都能点回原始字段。
    "做得漂不漂亮"要人评，Phase 1 才做。
    """
    parts = {}

    ended = bool(lp.get("ended_at"))
    mc = lp.get("msg_count") or 0
    p1 = min(2.0, (1.0 if ended else 0.4) + min(1.0, mc / 40.0))
    parts["完整度"] = {
        "score": round(p1, 2), "max": 2.0,
        "why": f"{'已正常结束' if ended else '未见结束标记'}；{mc} 条消息",
        "evidence": "started_at / ended_at / message_count",
    }

    tc = lp.get("tool_calls") or 0
    p2 = min(2.0, tc / 15.0 * 2.0)
    parts["工具实证"] = {
        "score": round(p2, 2), "max": 2.0,
        "why": f"工具调用 {tc} 次",
        "evidence": "tool_call_count（Hermes）或会话文件内 tool_use 统计",
    }

    pe = lp.get("place_evidence") or ""
    p3 = 1.5 if lp.get("matched_project") else 0.0
    if lp.get("cwd") and not lp.get("matched_project"):
        p3 = 0.8
    parts["归位明确"] = {
        "score": round(p3, 2), "max": 1.5,
        "why": (f"落在「{lp.get('project')}」· {lp.get('identity')}｜依据：{pe}"
                if lp.get("matched_project") else
                ("有 cwd 但解析不出项目" if lp.get("cwd") else "没有路径证据，未归位")),
        "evidence": "place_evidence",
    }

    skills = lp.get("skills_used") or []
    mcp = lp.get("mcp_used") or []
    p4 = min(2.0, 0.8 * len(skills) + 0.6 * len(mcp) + (0.6 if lp.get("model") else 0.0))
    parts["能力使用"] = {
        "score": round(p4, 2), "max": 2.0,
        "why": f"skill {len(skills)} 个 · MCP {len(mcp)} 个 · 模型 {lp.get('model') or '未知'}",
        "evidence": "attributionSkill / attributionMcpServer / model",
    }

    title = (lp.get("title") or "").strip()
    p5 = 1.0 if len(title) > 6 else 0.0
    parts["有身份"] = {
        "score": round(p5, 2), "max": 1.0,
        "why": f"标题：{title[:40]}" if title else "没有标题",
        "evidence": "title / customTitle / aiTitle",
    }

    tok = (lp.get("output_tokens") or 0) + (lp.get("input_tokens") or 0)
    p6 = min(1.5, tok / 200_000.0 * 1.5) if tok else (0.7 if mc >= 20 else 0.2)
    parts["规模足够"] = {
        "score": round(p6, 2), "max": 1.5,
        "why": (f"tokens {tok:,}" if tok else f"无 token 记录，按 {mc} 条消息估"),
        "evidence": "input_tokens / output_tokens / message_count",
    }

    return round(sum(v["score"] for v in parts.values()), 1), parts


# ---------------------------------------------------------------- 采集器

def hermes_path_hints() -> dict[str, str]:
    """扫 Hermes 的 messages，为每个会话找出**最常出现的、且磁盘上真实存在**的工作路径。

    取值规则（每一步都留痕）：
      · user + assistant 消息都看（agent 自己打印的路径同样有效）
      · 跳过压缩摘要（[CONTEXT COMPACTION ...]），那是上一轮的记忆不是本轮的意图
      · 每个候选路径先过 resolve_existing（不存在不算数）
      · 同一会话多个候选时取**出现次数最多**的（比"第一次出现"更稳）
    """
    hints: dict[str, str] = {}
    if not os.path.exists(HERMES_DB):
        return hints
    con = sqlite3.connect(f"file:{HERMES_DB}?mode=ro", uri=True)
    try:
        rows = con.execute("""
            SELECT session_id, content FROM (
                SELECT session_id, content,
                       ROW_NUMBER() OVER (PARTITION BY session_id ORDER BY id) rn
                FROM messages
                WHERE role IN ('user','assistant')
                  AND content LIKE '%E:\\工作%'
                  AND content NOT LIKE '[CONTEXT COMPACTION%'
            ) WHERE rn <= 8
        """).fetchall()
    except sqlite3.Error as e:
        print(f"[hermes] 路径线索查询失败：{e}")
        rows = []

    cache: dict[str, str | None] = {}
    per_session: dict[str, dict[str, int]] = {}
    for sid, content in rows:
        votes = per_session.setdefault(sid, {})
        for cand in paths_in(content or ""):
            if cand not in cache:
                cache[cand] = resolve_existing(cand)
            real = cache[cand]
            if real:
                votes[real] = votes.get(real, 0) + 1
    for sid, votes in per_session.items():
        if votes:
            hints[sid] = max(votes.items(), key=lambda x: x[1])[0]
    con.close()
    print(f"[hermes] 从消息里抽到 {len(hints)} 条**已验证存在**的路径线索"
          f"（候选去重 {len(cache)} 个）")
    return hints


def channel_of(source: str, origin_json: str | None) -> str:
    if origin_json:
        try:
            d = json.loads(origin_json)
            plat = d.get("platform") or ""
            ct = d.get("chat_type") or ""
            name = (d.get("chat_name") or "").strip()
            return f"{plat}:{ct}" + (f"·{name}" if name else "")
        except Exception:
            pass
    return source or ""


def collect_hermes(hints: dict, lex: dict) -> list[dict]:
    out = []
    if not os.path.exists(HERMES_DB):
        print("[hermes] 找不到 state.db，跳过")
        return out
    con = sqlite3.connect(f"file:{HERMES_DB}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    rows = con.execute("""
        SELECT id, source, model, started_at, ended_at, end_reason,
               message_count, tool_call_count, input_tokens, output_tokens,
               estimated_cost_usd, title, cwd, git_branch, git_repo_root,
               profile_name, last_activity_description, origin_json
        FROM sessions WHERE COALESCE(hidden,0)=0
    """).fetchall()
    for r in rows:
        sid = r["id"]
        title = (r["title"] or r["last_activity_description"] or "").strip()
        cwd = r["cwd"] or r["git_repo_root"]
        place_path, evidence = None, ""

        if cwd and WORK_ROOT.lower() in cwd.lower():
            place_path, evidence = cwd, "cwd 字段（Hermes 直接记录）"
        elif sid in hints:
            place_path, evidence = hints[sid], "会话消息里出现的 E:\\工作 路径"
        else:
            hit = place_by_lexicon(title, lex)
            if hit:
                place_path, evidence = hit, f"标题命中项目词表（{os.path.basename(hit)}）"

        ident, big, proj = parse_place(place_path) if place_path else ("未归位", "", "")
        out.append({
            "lid": f"hermes:{sid}", "source": "hermes", "session_id": sid,
            "title": title, "cwd": cwd,
            "place_path": place_path, "place_evidence": evidence,
            "matched_project": proj,
            "identity": ident, "big_class": big, "project": proj,
            "started_at": r["started_at"], "ended_at": r["ended_at"],
            "end_reason": r["end_reason"],
            "msg_count": r["message_count"] or 0, "tool_calls": r["tool_call_count"] or 0,
            "input_tokens": r["input_tokens"] or 0, "output_tokens": r["output_tokens"] or 0,
            "cost_usd": r["estimated_cost_usd"] or 0.0,
            "model": r["model"] or "", "git_branch": r["git_branch"] or "",
            "skills_used": [], "mcp_used": [],
            "origin": r["source"] or "", "channel": channel_of(r["source"] or "", r["origin_json"]),
            "evidence_path": f"{HERMES_DB}#sessions.id={sid}",
        })
    con.close()
    print(f"[hermes] {len(out)} 个光点")
    return out


def collect_claude(lex: dict) -> list[dict]:
    out = []
    for path in glob.glob(CLAUDE_GLOB, recursive=True):
        try:
            sid = os.path.splitext(os.path.basename(path))[0]
            cwd = title = ai_title = None
            first_ts = last_ts = None
            n_user = n_asst = tools = 0
            skills, mcps, models = set(), set(), set()
            with open(path, encoding="utf-8", errors="ignore") as f:
                for line in f:
                    if not any(k in line for k in (
                            '"cwd"', '"type":"assistant"', '"type":"user"',
                            '"aiTitle"', '"customTitle"', '"attributionSkill"',
                            '"attributionMcpServer"', '"attributionMcpTool"')):
                        continue
                    try:
                        d = json.loads(line)
                    except Exception:
                        continue
                    if not isinstance(d, dict):
                        continue
                    cwd = d.get("cwd") or cwd
                    ts = d.get("timestamp")
                    if ts:
                        first_ts = first_ts or ts
                        last_ts = ts
                    t = d.get("type")
                    if t == "user":
                        n_user += 1
                    elif t == "assistant":
                        n_asst += 1
                        msg = d.get("message") or {}
                        if isinstance(msg, dict):
                            if msg.get("model"):
                                models.add(msg["model"])
                            for c in (msg.get("content") or []):
                                if isinstance(c, dict) and c.get("type") == "tool_use":
                                    tools += 1
                    if d.get("attributionSkill"):
                        skills.add(str(d["attributionSkill"]))
                    if d.get("attributionMcpServer") or d.get("attributionMcpTool"):
                        mcps.add(str(d.get("attributionMcpServer") or d.get("attributionMcpTool")))
                    if d.get("aiTitle"):
                        ai_title = str(d["aiTitle"])
                    if d.get("customTitle"):
                        title = str(d["customTitle"])
            title = (title or ai_title or "(无标题)").strip()
            ident, big, proj = parse_place(cwd)
            evidence = "cwd 字段（Claude Code 会话自带）" if proj else ""
            if not proj:
                hit = place_by_lexicon(title, lex)
                if hit:
                    ident, big, proj = parse_place(hit)
                    evidence = f"标题命中项目词表（{os.path.basename(hit)}）"
            out.append({
                "lid": f"claude:{sid}", "source": "claude", "session_id": sid,
                "title": title, "cwd": cwd, "place_path": cwd,
                "place_evidence": evidence, "matched_project": proj,
                "identity": ident, "big_class": big, "project": proj,
                "started_at": first_ts, "ended_at": last_ts, "end_reason": "session_end",
                "msg_count": n_user + n_asst, "tool_calls": tools,
                "input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0,
                "model": ", ".join(sorted(models))[:80], "git_branch": "",
                "skills_used": sorted(skills), "mcp_used": sorted(mcps),
                "origin": "claude-code", "channel": "cli",
                "evidence_path": path,
            })
        except Exception as e:
            print(f"[claude] 跳过 {os.path.basename(path)}: {type(e).__name__}")
    print(f"[claude] {len(out)} 个光点")
    return out


def collect_codex(lex: dict) -> list[dict]:
    """Codex 会话文件巨大（单个 117 MB），只解首行 session_meta + 数行 + 取尾行时间。"""
    out = []
    for path in glob.glob(CODEX_GLOB, recursive=True):
        try:
            meta, n_lines, last_ts = None, 0, None
            with open(path, encoding="utf-8", errors="ignore") as f:
                head = f.readline()
                try:
                    d0 = json.loads(head)
                    if d0.get("type") == "session_meta":
                        meta = d0.get("payload") or {}
                except Exception:
                    pass
                for line in f:
                    n_lines += 1
                    if '"timestamp"' in line:
                        m = re.search(r'"timestamp"\s*:\s*"([^"]+)"', line)
                        if m:
                            last_ts = m.group(1)
            if not meta:
                continue
            cwd = meta.get("cwd")
            ident, big, proj = parse_place(cwd)
            prov = ((meta.get("base_instructions") or {}).get("provenance") or {})
            model = prov.get("model") or ""
            cli = meta.get("cli_version") or ""
            evidence = "cwd 字段（Codex session_meta 自带）" if proj else ""
            out.append({
                "lid": f"codex:{meta.get('session_id')}", "source": "codex",
                "session_id": meta.get("session_id") or "",
                "title": f"Codex · {proj or (cwd or '未知位置')} · {cli}",
                "cwd": cwd, "place_path": cwd, "place_evidence": evidence,
                "matched_project": proj,
                "identity": ident, "big_class": big, "project": proj,
                "started_at": meta.get("timestamp"), "ended_at": last_ts,
                "end_reason": "rollout_end", "msg_count": n_lines, "tool_calls": 0,
                "input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0,
                "model": model, "git_branch": "",
                "skills_used": [], "mcp_used": [],
                "origin": meta.get("originator") or "", "channel": "cli",
                "evidence_path": path,
            })
        except Exception as e:
            print(f"[codex] 跳过 {os.path.basename(path)}: {type(e).__name__}")
    print(f"[codex] {len(out)} 个光点")
    return out


# ---------------------------------------------------------------- 落盘

def to_iso(v):
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        try:
            return datetime.fromtimestamp(float(v), tz=timezone.utc).isoformat()
        except Exception:
            return None
    return str(v)


def main():
    t0 = time.time()
    lex = load_lexicon()
    print(f"[词表] E:\\工作 下收录 {len(lex)} 个项目名")
    hints = hermes_path_hints()

    lps = collect_hermes(hints, lex) + collect_claude(lex) + collect_codex(lex)

    for lp in lps:
        lp["started_at"] = to_iso(lp["started_at"])
        lp["ended_at"] = to_iso(lp["ended_at"])
        dur = None
        try:
            if lp["started_at"] and lp["ended_at"]:
                a = datetime.fromisoformat(lp["started_at"].replace("Z", "+00:00"))
                b = datetime.fromisoformat(lp["ended_at"].replace("Z", "+00:00"))
                dur = round((b - a).total_seconds() / 60.0, 1)
        except Exception:
            pass
        lp["duration_min"] = dur
        s, parts = score_lightpoint(lp)
        lp["score"] = s
        lp["score_parts"] = parts

    # 去重（Codex resume 会为同一 session 生成多个 rollout 文件）
    dedup: dict[str, dict] = {}
    for lp in lps:
        cur = dedup.get(lp["lid"])
        if cur is None:
            dedup[lp["lid"]] = lp
            continue
        if (lp.get("msg_count") or 0, lp.get("ended_at") or "") > \
           (cur.get("msg_count") or 0, cur.get("ended_at") or ""):
            dedup[lp["lid"]] = lp
    dropped = len(lps) - len(dedup)
    if dropped:
        print(f"[去重] 合并掉 {dropped} 个重复 lid")
    lps = sorted(dedup.values(), key=lambda x: (x["score"], x["started_at"] or ""), reverse=True)

    dbp = os.path.join(DATA, "shanguangdian.db")
    if os.path.exists(dbp):
        os.remove(dbp)
    con = sqlite3.connect(dbp)
    con.execute("""
        CREATE TABLE lightpoints (
            lid TEXT PRIMARY KEY, source TEXT, session_id TEXT, title TEXT,
            cwd TEXT, place_path TEXT, place_evidence TEXT, matched_project INTEGER,
            identity TEXT, big_class TEXT, project TEXT,
            started_at TEXT, ended_at TEXT, duration_min REAL, end_reason TEXT,
            msg_count INTEGER, tool_calls INTEGER,
            input_tokens INTEGER, output_tokens INTEGER, cost_usd REAL,
            model TEXT, git_branch TEXT, origin TEXT, channel TEXT, evidence_path TEXT,
            skills_used TEXT, mcp_used TEXT, score REAL, score_parts TEXT
        )""")
    con.execute("CREATE INDEX idx_score ON lightpoints(score DESC)")
    con.execute("CREATE INDEX idx_project ON lightpoints(project)")
    con.execute("CREATE INDEX idx_identity ON lightpoints(identity)")
    for lp in lps:
        con.execute("""INSERT OR REPLACE INTO lightpoints VALUES
            (:lid,:source,:session_id,:title,:cwd,:place_path,:place_evidence,:matched_project,
             :identity,:big_class,:project,:started_at,:ended_at,:duration_min,:end_reason,
             :msg_count,:tool_calls,:input_tokens,:output_tokens,:cost_usd,:model,:git_branch,
             :origin,:channel,:evidence_path,:skills_json,:mcp_json,:score,:parts_json)""", {
            **{k: lp.get(k) for k in (
                "lid", "source", "session_id", "title", "cwd", "place_path",
                "place_evidence", "identity", "big_class", "project", "started_at",
                "ended_at", "duration_min", "end_reason", "msg_count", "tool_calls",
                "input_tokens", "output_tokens", "cost_usd", "model", "git_branch",
                "origin", "channel", "evidence_path", "score")},
            "matched_project": 1 if lp.get("matched_project") else 0,
            "skills_json": json.dumps(lp["skills_used"], ensure_ascii=False),
            "mcp_json": json.dumps(lp["mcp_used"], ensure_ascii=False),
            "parts_json": json.dumps(lp["score_parts"], ensure_ascii=False),
        })
    con.commit()
    con.close()

    with open(os.path.join(DATA, "lightpoints.json"), "w", encoding="utf-8") as f:
        json.dump(lps, f, ensure_ascii=False, indent=1)

    print(f"\n{'='*64}")
    print(f"共采集 {len(lps)} 个光点 · 用时 {time.time()-t0:.1f}s")

    placed = sum(1 for lp in lps if lp.get("matched_project"))
    print(f"归位率: {placed}/{len(lps)} = {placed/len(lps)*100:.0f}%")

    ev = {}
    for lp in lps:
        e = (lp.get("place_evidence") or "未归位").split("（")[0]
        ev[e] = ev.get(e, 0) + 1
    print("归位依据分布:", dict(sorted(ev.items(), key=lambda x: -x[1])))

    by_src = {}
    for lp in lps:
        by_src[lp["source"]] = by_src.get(lp["source"], 0) + 1
    print("按来源:", by_src)

    by_ident = {}
    for lp in lps:
        by_ident[lp["identity"]] = by_ident.get(lp["identity"], 0) + 1
    print("按身份:", dict(sorted(by_ident.items(), key=lambda x: -x[1])))

    by_ch = {}
    for lp in lps:
        c = (lp.get("channel") or "?").split("·")[0]
        by_ch[c] = by_ch.get(c, 0) + 1
    print("按渠道 Top10:", dict(sorted(by_ch.items(), key=lambda x: -x[1])[:10]))

    projs = {}
    for lp in lps:
        if lp.get("matched_project"):
            projs[lp["project"]] = projs.get(lp["project"], 0) + 1
    print(f"项目数: {len(projs)} · Top15:",
          dict(sorted(projs.items(), key=lambda x: -x[1])[:15]))

    print("\n光点 Top12（按 10 分制）:")
    for lp in lps[:12]:
        print(f"  {lp['score']:>4}  [{lp['source']:<6}] {lp['identity']:<5} "
              f"{(lp['project'] or '未归位'):<18} {(lp['title'] or '')[:30]}")
    print(f"\nDB   -> {dbp}")
    print(f"JSON -> {os.path.join(DATA,'lightpoints.json')}")


if __name__ == "__main__":
    main()
