#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""闪光点 · 成品间页面生成器 v0.1

读 data/lightpoints.json → 生成自包含的 board.html（数据内嵌，双击就能开）。

页面的核心不是"好看"，是**每个分数都能点回原始证据**：
每条光点可展开，看到 6 个评分维度的 why + evidence。
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
OUT = os.path.join(HERE, "board.html")


def load():
    with open(os.path.join(DATA, "lightpoints.json"), encoding="utf-8") as f:
        return json.load(f)


def slim(lp: dict) -> dict:
    """压掉空字段，控制页面体积。"""
    keep = {
        "lid": lp["lid"], "s": lp["source"], "t": lp["title"] or "",
        "id": lp["identity"], "proj": lp["project"] or "",
        "st": (lp["started_at"] or "")[:16].replace("T", " "),
        "dur": lp.get("duration_min"), "mc": lp.get("msg_count") or 0,
        "tc": lp.get("tool_calls") or 0, "sc": lp["score"],
        "ch": (lp.get("channel") or "").split("·")[0],
        "ev": lp.get("evidence_path") or "",
        "pe": lp.get("place_evidence") or "",
        "md": lp.get("model") or "",
        "tok": (lp.get("input_tokens") or 0) + (lp.get("output_tokens") or 0),
        "sk": lp.get("skills_used") or [],
        "parts": {k: {"s": v["score"], "m": v["max"], "w": v["why"], "e": v["evidence"]}
                  for k, v in lp["score_parts"].items()},
    }
    return keep


def main():
    lps = load()
    rows = [slim(x) for x in lps]

    total = len(rows)
    placed = sum(1 for r in rows if r["proj"])
    total_msgs = sum(r["mc"] for r in rows)
    total_tools = sum(r["tc"] for r in rows)

    times = [r["st"] for r in rows if r["st"]]
    span = f"{min(times)[:10]} → {max(times)[:10]}" if times else "—"

    by_ident = Counter(r["id"] for r in rows)
    by_src = Counter(r["s"] for r in rows)
    by_ch = Counter(r["ch"] or "?" for r in rows)
    by_proj = Counter(r["proj"] for r in rows if r["proj"])
    ev = Counter((r["pe"] or "未归位").split("（")[0] for r in rows)

    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    payload = json.dumps(rows, ensure_ascii=False, separators=(",", ":"))

    ident_list = [k for k, _ in by_ident.most_common() if k != "未归位"]
    proj_list = [k for k, _ in by_proj.most_common()]

    def chips(items, counts, cls, dim):
        out = []
        for k in items:
            v = counts.get(k, 0)
            out.append(f'<button class="{cls}" data-dim="{dim}" data-k="{k}">{k}<i>{v}</i></button>')
        return "\n".join(out)

    ch_common = [k for k, _ in by_ch.most_common(8)]

    html = f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>闪光点 · 成品间</title>
<style>
:root{{
  --ink:#1B1B19; --ink2:#4A463E; --ink3:#8E897E;
  --paper:#F7F5F0; --paper2:#F1EEE6; --line:#E3DED3; --line2:#EAE5DA;
  --accent:#0F6B62; --warn:#A2621A;
  --mono:"Cascadia Code","JetBrains Mono",Consolas,monospace;
  --cjk:"Microsoft YaHei UI","Microsoft YaHei","PingFang SC",system-ui,sans-serif;
}}
*{{box-sizing:border-box;margin:0;padding:0}}
body{{font-family:var(--cjk);color:var(--ink);background:var(--paper);
  -webkit-font-smoothing:antialiased;min-width:1180px}}
button{{font:inherit;color:inherit;background:none;border:0;cursor:pointer}}
::-webkit-scrollbar{{width:9px;height:9px}}
::-webkit-scrollbar-thumb{{background:#C9C4B9;border-radius:9px}}

header{{background:#1B1B19;color:#EFEBE2;padding:15px 26px;
  display:flex;align-items:baseline;gap:20px;position:sticky;top:0;z-index:40}}
header h1{{font-size:16px;letter-spacing:.04em;font-weight:600}}
header .sub{{font-family:var(--mono);font-size:10.5px;color:#8E897E;letter-spacing:.1em}}
header .stats{{margin-left:auto;display:flex;gap:26px;font-family:var(--mono);font-size:11px;color:#A8A39A}}
header .stats b{{color:#EFEBE2;font-weight:500;font-size:13px;display:block;letter-spacing:0}}
header .stats span{{letter-spacing:.08em}}

.wrap{{display:flex;height:calc(100vh - 62px);min-height:640px}}
nav{{width:236px;flex:none;border-right:1px solid var(--line);background:var(--paper2);
  overflow-y:auto;padding-bottom:20px}}
nav .grp{{font-family:var(--mono);font-size:9.5px;letter-spacing:.16em;color:var(--ink3);
  padding:15px 16px 6px}}
nav button{{display:flex;width:100%;align-items:center;gap:8px;padding:5px 16px;
  font-size:12.5px;color:var(--ink2);text-align:left;line-height:1.4}}
nav button:hover{{background:#E8E4DA}}
nav button.on{{color:var(--accent);font-weight:600;box-shadow:inset 2px 0 0 var(--accent);
  background:#EDEAE2}}
nav button i{{margin-left:auto;font-family:var(--mono);font-size:10px;color:var(--ink3);
  font-style:normal;flex:none}}
nav button em{{font-style:normal;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}}

main{{flex:1;min-width:0;display:flex;flex-direction:column}}
.toolbar{{display:flex;align-items:center;gap:10px;padding:10px 20px;
  border-bottom:1px solid var(--line);background:var(--paper)}}
.toolbar input{{font:inherit;font-size:12.5px;padding:6px 10px;width:280px;
  border:1px solid #DAD4C8;background:#fff;border-radius:2px;outline:none}}
.toolbar input:focus{{border-color:var(--accent)}}
.toolbar .srt{{font-size:11.5px;padding:4px 10px;border:1px solid #DAD4C8;
  border-radius:2px;color:var(--ink2)}}
.toolbar .srt.on{{background:var(--accent);border-color:var(--accent);color:#fff}}
.toolbar .cnt{{margin-left:auto;font-family:var(--mono);font-size:11px;color:var(--ink3)}}

.feed{{flex:1;overflow-y:auto}}
.row{{padding:11px 20px;border-bottom:1px solid var(--line2);cursor:pointer;
  display:grid;grid-template-columns:56px 1fr auto;gap:4px 14px}}
.row:hover{{background:var(--paper2)}}
.row.open{{background:#EDF2F0}}
.sc{{font-family:var(--mono);font-size:17px;text-align:right;color:var(--ink2);
  padding-top:1px;letter-spacing:-.02em}}
.sc.hi{{color:var(--accent);font-weight:600}}
.row h3{{font-size:14px;font-weight:600;line-height:1.45;
  overflow:hidden;text-overflow:ellipsis;white-space:nowrap}}
.meta{{display:flex;gap:11px;flex-wrap:wrap;margin-top:4px;
  font-family:var(--mono);font-size:10.5px;color:var(--ink3)}}
.meta .src{{color:var(--accent)}}
.meta .pj{{color:var(--warn)}}
.row .right{{text-align:right;font-family:var(--mono);font-size:10.5px;
  color:var(--ink3);white-space:nowrap}}
.detail{{grid-column:1/-1;display:none;margin-top:11px;
  border-top:1px dashed var(--line);padding-top:11px}}
.row.open .detail{{display:block}}
.parts{{display:grid;grid-template-columns:repeat(3,1fr);gap:8px 14px;margin-bottom:11px}}
.part{{background:#fff;border:1px solid var(--line);border-radius:3px;padding:8px 10px}}
.part .hd{{display:flex;align-items:baseline;gap:6px;margin-bottom:4px}}
.part .nm{{font-size:12px;font-weight:600}}
.part .vl{{font-family:var(--mono);font-size:11px;color:var(--accent);margin-left:auto}}
.part .mx{{font-family:var(--mono);font-size:9.5px;color:var(--ink3)}}
.part .why{{font-size:11.5px;color:var(--ink2);line-height:1.55}}
.part .evd{{font-family:var(--mono);font-size:10px;color:var(--ink3);margin-top:5px;
  padding-top:5px;border-top:1px solid var(--line2);overflow-wrap:anywhere}}
.proof{{font-family:var(--mono);font-size:10px;color:var(--ink3);line-height:1.7;
  word-break:break-all}}
.proof b{{color:var(--ink2);font-weight:500}}
.skx{{display:flex;gap:5px;flex-wrap:wrap;margin-top:8px}}
.skx span{{font-family:var(--mono);font-size:10px;padding:2px 7px;
  border:1px solid var(--line);border-radius:2px;color:var(--ink2);background:#fff}}

aside{{width:266px;flex:none;border-left:1px solid var(--line);background:var(--paper2);
  overflow-y:auto;padding-bottom:24px}}
aside .blk{{padding:14px 16px;border-bottom:1px solid var(--line)}}
aside .blk h4{{font-family:var(--mono);font-size:9.5px;letter-spacing:.16em;
  color:var(--ink3);margin-bottom:9px}}
aside .kv{{display:flex;justify-content:space-between;font-size:12px;
  padding:3px 0;color:var(--ink2)}}
aside .kv b{{font-family:var(--mono);font-weight:500;color:var(--ink)}}
aside p{{font-size:11.5px;line-height:1.75;color:var(--ink2)}}
aside p+p{{margin-top:8px}}
aside .warn{{background:#FBF4E8;border-left:2px solid var(--warn);
  padding:10px 11px;font-size:11.5px;line-height:1.7;color:#6B5A3E}}
</style>
</head>
<body>
<header>
  <h1>闪光点</h1>
  <span class="sub">成品间 v0.1 · 采集于 {now}</span>
  <div class="stats">
    <div><b>{total}</b><span>光点</span></div>
    <div><b>{placed}</b><span>已归位</span></div>
    <div><b>{total_msgs:,}</b><span>消息</span></div>
    <div><b>{total_tools:,}</b><span>工具调用</span></div>
    <div><b>{len(by_proj)}</b><span>项目</span></div>
  </div>
</header>

<div class="wrap">
  <nav>
    <div class="grp">全部</div>
    <button class="f" data-dim="all" data-k=""><em>所有光点</em><i>{total}</i></button>
    <button class="f" data-dim="noplace" data-k=""><em>待归位</em><i>{total - placed}</i></button>
    <div class="grp">身份</div>
    {chips(ident_list, by_ident, "f i", "i")}
    <div class="grp">项目 · {len(by_proj)}</div>
    {chips(proj_list, by_proj, "f p", "p")}
    <div class="grp">渠道</div>
    {chips(ch_common, by_ch, "f c", "c")}
  </nav>

  <main>
    <div class="toolbar">
      <input id="q" placeholder="搜标题 / 项目 / 模型…">
      <button class="srt on" data-srt="score">按分数</button>
      <button class="srt" data-srt="time">按时间</button>
      <span class="cnt" id="cnt"></span>
    </div>
    <div class="feed" id="feed"></div>
  </main>

  <aside>
    <div class="blk">
      <h4>时间跨度</h4>
      <p style="font-family:var(--mono);font-size:11.5px">{span}</p>
    </div>
    <div class="blk">
      <h4>按来源</h4>
      {"".join(f'<div class="kv"><span>{k}</span><b>{v}</b></div>' for k, v in by_src.most_common())}
    </div>
    <div class="blk">
      <h4>按身份</h4>
      {"".join(f'<div class="kv"><span>{k}</span><b>{v}</b></div>' for k, v in by_ident.most_common())}
    </div>
    <div class="blk">
      <h4>归位依据（可审计）</h4>
      {"".join(f'<div class="kv"><span style="font-size:11px">{k}</span><b>{v}</b></div>' for k, v in ev.most_common())}
    </div>
    <div class="blk">
      <h4>这一版怎么读</h4>
      <p><b>分数是「值得归档度」，不是「做得好不好」。</b>它衡量一件东西够不够格收进档案柜——正常结束、真调了工具、能归位、有身份、规模够。</p>
      <p>「做得好不好」需要人评，那是下一版的事。这一版不敢替你下那个判断。</p>
    </div>
    <div class="blk">
      <h4>已知缺口</h4>
      <div class="warn">
        {total - placed} 个光点<b>没有归位</b>，因为它们的会话里从没出现过 <code>E:\\工作</code> 路径，也没有 cwd。
        主要是 cron、acp、desktop 三类渠道的会话。<br>
        <b>没有猜——猜出来的归位比没有归位更糟。</b>
      </div>
    </div>
    <div class="blk">
      <h4>数据来源</h4>
      <p style="font-family:var(--mono);font-size:10.5px;line-height:1.8">
        hermes · state.db<br>
        claude · ~/.claude/projects<br>
        codex · ~/.codex/sessions<br>
        <span style="color:var(--ink3)">全部只读，未改动任何原文件</span>
      </p>
    </div>
  </aside>
</div>

<script>
const ROWS = {payload};
let filter = {{dim:"all", k:""}}, sort = "score", q = "";

const feed = document.getElementById("feed");
const cnt  = document.getElementById("cnt");

function match(r){{
  if (filter.dim === "noplace") {{ if (r.proj) return false; }}
  else if (filter.dim === "i") {{ if (r.id !== filter.k) return false; }}
  else if (filter.dim === "p") {{ if (r.proj !== filter.k) return false; }}
  else if (filter.dim === "c") {{ if ((r.ch||"?") !== filter.k) return false; }}
  if (q) {{
    const hay = (r.t+" "+r.proj+" "+r.id+" "+r.md+" "+r.s).toLowerCase();
    if (!hay.includes(q)) return false;
  }}
  return true;
}}

function esc(s){{ return (s||"").replace(/[&<>"]/g, c => ({{"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}})[c]); }}

function render(){{
  let list = ROWS.filter(match);
  list.sort((a,b) => sort === "score" ? b.sc - a.sc : (b.st||"").localeCompare(a.st||""));
  cnt.textContent = list.length + " / " + ROWS.length + " 条";
  const out = [];
  for (const r of list) {{
    const parts = Object.entries(r.parts).map(([k,v]) =>
      `<div class="part"><div class="hd"><span class="nm">${{k}}</span>
        <span class="vl">${{v.s.toFixed(2)}}</span><span class="mx">/ ${{v.m}}</span></div>
       <div class="why">${{esc(v.w)}}</div><div class="evd">证据 · ${{esc(v.e)}}</div></div>`).join("");
    const sk = (r.sk||[]).length ? `<div class="skx">${{r.sk.map(s=>`<span>${{esc(s)}}</span>`).join("")}}</div>` : "";
    out.push(`<div class="row" data-lid="${{esc(r.lid)}}">
      <div class="sc ${{r.sc>=8.5?"hi":""}}">${{r.sc.toFixed(1)}}</div>
      <div>
        <h3>${{esc(r.t) || "(无标题)"}}</h3>
        <div class="meta">
          <span class="src">${{r.s}}</span>
          ${{r.proj?`<span class="pj">${{esc(r.proj)}}</span>`:`<span>待归位</span>`}}
          <span>${{esc(r.id)}}</span>
          ${{r.ch?`<span>${{esc(r.ch)}}</span>`:""}}
          <span>${{esc(r.md)}}</span>
        </div>
      </div>
      <div class="right">${{(r.st||"").slice(0,16)}}<br>${{r.mc}} 消息 · ${{r.tc}} 工具</div>
      <div class="detail">
        <div class="parts">${{parts}}</div>
        ${{sk}}
        <div class="proof">
          <b>归位依据</b> · ${{esc(r.pe) || "（未归位）"}}<br>
          <b>原始证据</b> · ${{esc(r.ev)}}
          ${{r.tok?`<br><b>tokens</b> · ${{r.tok.toLocaleString()}}`:""}}
          ${{r.dur!=null?`<br><b>时长</b> · ${{r.dur}} 分钟`:""}}
        </div>
      </div>
    </div>`);
  }}
  feed.innerHTML = out.join("");
  feed.querySelectorAll(".row").forEach(el =>
    el.addEventListener("click", () => el.classList.toggle("open")));
}}

document.querySelectorAll("nav .f").forEach(b => b.addEventListener("click", () => {{
  document.querySelectorAll("nav .f").forEach(x => x.classList.remove("on"));
  b.classList.add("on");
  filter = {{dim: b.dataset.dim, k: b.dataset.k}};
  render();
}}));
document.querySelectorAll(".srt").forEach(b => b.addEventListener("click", () => {{
  document.querySelectorAll(".srt").forEach(x => x.classList.remove("on"));
  b.classList.add("on"); sort = b.dataset.srt; render();
}}));
document.getElementById("q").addEventListener("input", e => {{
  q = e.target.value.trim().toLowerCase(); render();
}});
render();
</script>
</body>
</html>
"""
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"页面已生成: {OUT}")
    print(f"  光点 {total} · 已归位 {placed} · 项目 {len(by_proj)} · 体积 {os.path.getsize(OUT):,} bytes")


if __name__ == "__main__":
    main()
