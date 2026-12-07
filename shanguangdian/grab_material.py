"""抽取碰撞素材：项目 → 代表光点标题 + 已装 skill 清单 + 火花池条目。"""
import json, os, sqlite3, glob
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
lps = json.load(open(os.path.join(HERE, "data", "lightpoints.json"), encoding="utf-8"))

by_proj = defaultdict(list)
for lp in lps:
    if lp.get("matched_project"):
        by_proj[lp["project"]].append((lp["score"], lp["title"], lp["identity"], lp["source"]))

print("=== 项目 → 代表光点（每项目取分最高的 2 条）===")
for p, items in sorted(by_proj.items(), key=lambda x: -len(x[1]))[:26]:
    items.sort(reverse=True)
    print(f"\n【{p}】({len(items)} 条 · {items[0][2]})")
    for sc, t, idn, src in items[:2]:
        print(f"   {sc}  {t[:60]}   [{src}]")

print("\n\n=== 已装 skill（按目录）===")
sd = os.path.expandvars(r"%LOCALAPPDATA%\hermes\skills")
cats = defaultdict(list)
for p in glob.glob(os.path.join(sd, "**", "SKILL.md"), recursive=True):
    rel = os.path.relpath(p, sd).replace("\\", "/")
    parts = rel.split("/")
    cat = parts[0] if len(parts) > 2 else "（未分类）"
    cats[cat].append(parts[-2])
for c, names in sorted(cats.items(), key=lambda x: -len(x[1])):
    print(f"\n[{c}] {len(names)} 个")
    print("   " + " · ".join(sorted(names)[:14]))
print("\nskill 总数:", sum(len(v) for v in cats.values()))

print("\n\n=== Obsidian 火花池 前 20 条标题 ===")
sp = r"D:\Myzhishiku\个人知识库\00-火花池.md"
if os.path.exists(sp):
    n = 0
    for line in open(sp, encoding="utf-8", errors="ignore"):
        if line.startswith("#"):
            print("  ", line.strip()[:80]); n += 1
            if n >= 22: break
