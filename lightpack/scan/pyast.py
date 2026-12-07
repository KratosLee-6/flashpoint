#!/usr/bin/env python3
"""能力提取（AST 版）—— 替代原来的正则实现。

为什么要换
    **正则是在「按文本猜语法」。** 2026-09-17 实测踩到三个结构性误报：

        open(image_path, "rb")         → 把**模式** "rb" 当成路径
        f.read_text(encoding="utf-8")  → 把**编码**当路径
        HERE / ".envmap.json"          → 解析不出 $INSTALL_DIR

    这三个都不是"正则写得不够好"，是**按文本猜的必然产物** ——
    补正则只是打地鼠。AST 直接看语法结构，这三类问题从根上不存在：
    第一个能分清"第 1 个参数是路径、第 2 个是模式"，
    第二个知道路径在**接收者**上而不是参数里，
    第三个能把 `A / B` 当拼接表达式求值。

纪律：**高精确度、低召回**（和调研给的结论一致）
    误报会让包作者流失，而作者流失比漏报几个越界严重得多。
    所以：
      · 静态解析不出来 → 报 `unresolved`（提醒，不阻断），**不猜**
      · 只有在语法上真看清了才判定越界

已知边界（诚实标注）
    · 只处理 Python（`.py`）。JS 要用 esprima，**未做**。
    · 作用域是"全文件平面表"，同名变量被赋过不同值就标为不确定（保守）。
    · 不做跨文件/跨函数的数据流追踪。

对外接口与原实现完全一致：`extract(root) -> list[usage]`
    usage = {cap, value, file, line, evidence, why, resolvable}
"""
from __future__ import annotations

import ast
from pathlib import Path

PACK_DIR = "$INSTALL_DIR"
TMP_DIR = "$TMP"
PY_EXT = {".py"}

# ── sink 表 ────────────────────────────────────────────────────────────
# 值含义：path0 = 第 1 个参数是路径；recv = 路径在接收者上；(r,w) = 读 src / 写 dst
READ_PATH0 = {
    "os.listdir", "os.scandir", "os.stat", "os.access", "os.readlink",
    "os.path.exists", "os.path.isfile", "os.path.isdir", "os.path.islink",
    "os.path.lexists", "os.path.getsize", "os.path.getmtime", "os.path.getctime",
    "os.path.getatime", "os.path.realpath", "os.path.samefile", "os.path.ismount",
    "shutil.disk_usage",
}
WRITE_PATH0 = {
    "os.remove", "os.unlink", "os.rmdir", "os.mkdir", "os.makedirs",
    "os.chmod", "os.chown", "os.truncate", "os.utime", "os.symlink", "os.link",
    "shutil.rmtree",
}
BOTH_PATHS = {           # 第 1 个参数读，第 2 个参数写
    "os.rename", "os.replace",
    "shutil.copy", "shutil.copy2", "shutil.copyfile", "shutil.copytree",
    "shutil.move",
}
# 路径对象上的方法（路径在**接收者**上 —— 这正是正则搞错的地方）
M_READ = {"read_text", "read_bytes", "readlines", "iterdir", "glob", "rglob",
          "stat", "lstat", "exists", "is_file", "is_dir", "is_symlink",
          "samefile", "readlink"}
# 注：`resolve()` / `absolute()` 不算读 —— 它们不出权限意义上的"读文件"，
#     报出来只是噪音（2026-09-17 实测：把 huayu-eval 的提醒从 8 条推到 13 条）。
M_WRITE = {"write_text", "write_bytes", "mkdir", "touch", "unlink", "rmdir",
           "rename", "replace", "chmod", "symlink_to", "hardlink_to", "link_to",
           "truncate", "write"}
NET_CALLS = {
    "urllib.request.urlopen", "urllib.request.urlretrieve", "urllib.request.Request",
    "urllib.urlopen", "urlopen",
    "requests.get", "requests.post", "requests.put", "requests.delete",
    "requests.patch", "requests.head", "requests.request",
    "httpx.get", "httpx.post", "httpx.put", "httpx.delete", "httpx.request",
    "socket.create_connection",
}
EXEC_CALLS = {
    "subprocess.run", "subprocess.Popen", "subprocess.call",
    "subprocess.check_call", "subprocess.check_output",
    "os.system", "os.popen", "os.execv", "os.execve", "os.execl", "os.spawnl",
    "os.posix_spawn",
    "asyncio.create_subprocess_exec", "asyncio.create_subprocess_shell",
}
ENV_CALLS = {"os.getenv", "os.environ.get", "os.environ.setdefault"}
LISTEN_CALLS = {"socket.socket", "http.server.HTTPServer", "socketserver.TCPServer",
                "socketserver.ThreadingTCPServer", "uvicorn.run"}

# 这些名字是**包装函数/模块**，不是数据 —— 判断"是不是外部来的"时不算数
WRAPPER_NAMES = {"str", "bytes", "int", "float", "bool", "list", "dict", "tuple",
                 "set", "Path", "pathlib", "os", "sys", "json", "re", "print"}

# 这些名字单独出现时不算"可解析"，但也绝不是越界（框架魔法、自身解释器）
BENIGN = {"sys.executable", "__file__", "sys.argv"}


# ── 上下文：别名表 + 变量表 ─────────────────────────────────────────────
class Ctx:
    """一次分析一个文件。aliases 把 `import os as o` / `from x import y` 归一。

    env 是**全文件平面表**：`HERE = Path(__file__).resolve().parent` 这类赋值
    会因为 AST 看起来像调用而解析不出，所以额外做一次**源码文本回填**
    （见 `_seed_env_from_source`）—— 这是有意为之的窄口子，只认那一种写法。
    """

    def __init__(self, src: str):
        self.src = src
        self.aliases: dict[str, str] = {}
        self.env: dict[str, str | None] = {}
        self.ambiguous: set[str] = set()
        # **函数参数名**（全文件平面收集）。用途：区分两种"解析不出"——
        #   · 参数/循环变量 → 每个函数都有，报它等于报"这里有函数"，**降级为提醒**
        #   · 计算出来的表达式 → 值得看一眼，**保持中等**
        self.params: set[str] = set()
        # 循环变量遍历**字面量集合**时，能精确展开（`for k in ("A","B"): getenv(k)`）
        self.multi: dict[str, list[str]] = {}
        # 从 sys.argv / input() / 环境读来的名字 —— 同样是"外面来的数据"
        self.external: set[str] = set()
        try:
            self.tree = ast.parse(src)
        except SyntaxError:
            self.tree = None

    def is_external(self, node) -> bool:
        """这个值是不是「外面来的」？

        用途：区分两种"解析不出"，只有前者该被当成可疑：
          · **外面来的**（函数参数 / 循环变量 / argv / 环境变量）→ 正常写法，降级为提醒
          · **算出来的**（拼接、字典取值、条件分支）→ 值得看一眼，保持中等

        **为什么必须区分**：每个函数都收参数、每个循环都有循环变量。
        把它们一律报成"中等提醒"，报告会被几十条"无法静态确定"淹掉 ——
        **一栏全是噪音，等于没有这一栏。**
        """
        if node is None:
            return False
        known = self.params | self.external
        if isinstance(node, ast.Name):
            return node.id in known
        # 复合表达式（`src or "默认值"` / `str(x)`）：里面用到的**数据名**全是外部来的
        # → 整体也算外部。包装函数名（str/Path/os…）不算数据。
        names = [x for x in ast.walk(node) if isinstance(x, ast.Name)]
        data = [x for x in names if x.id not in WRAPPER_NAMES]
        return bool(data) and all(x.id in known for x in data)

    def values_for(self, node) -> list[str] | None:
        """返回该表达式**可能取到的字符串值列表**；解析不出返回 None。

        单值也返回长度 1 的列表 —— 调用方统一按列表处理。
        """
        if isinstance(node, ast.Name) and node.id in self.multi:
            return list(self.multi[node.id])
        v = self.path(node)
        return [v] if v else None

    # — 名字还原 —
    def name(self, node) -> str:
        if isinstance(node, ast.Name):
            return self.aliases.get(node.id, node.id)
        if isinstance(node, ast.Attribute):
            base = self.name(node.value)
            return f"{base}.{node.attr}" if base else node.attr
        if isinstance(node, ast.Call):
            return self.name(node.func)
        if isinstance(node, ast.Subscript):
            return self.name(node.value)
        return ""

    def short(self, canonical: str) -> str:
        """把规范名压回后缀，便于匹配（subprocess.run / run 都能命中）。"""
        return canonical

    # — 路径求值 —
    def path(self, node) -> str | None:
        """把一个表达式求成路径字符串；求不出返回 None（**不猜**）。"""
        if node is None:
            return None
        # 字面量
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return node.value
        # 名字 → 查表
        if isinstance(node, ast.Name):
            if node.id in BENIGN:
                return None
            return self.env.get(node.id)
        # f-string：全部是常量段才拼（保守）
        if isinstance(node, ast.JoinedStr):
            parts = []
            for v in node.values:
                if isinstance(v, ast.Constant) and isinstance(v.value, str):
                    parts.append(v.value)
                else:
                    return None
            return "".join(parts)
        # 调用包装
        if isinstance(node, ast.Call):
            nm = self.name(node.func)
            # Path.home() → ~
            if nm.endswith("Path.home"):
                return "~"
            # Path("x") / str(x) / os.fspath(x) / os.path.expanduser("x")
            if (nm in ("str", "Path", "pathlib.Path", "os.fspath", "os.path.abspath",
                       "os.path.expanduser", "expanduser", "os.path.normpath",
                       "os.path.realpath", "os.path.expandvars")) and node.args:
                return self.path(node.args[0])
            return None
        # `A / B` 拼接（Path 的除号）
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
            left = self.path(node.left)
            right = self.path(node.right)
            if left is None or right is None:
                return None
            if left == "~":
                return "~/" + right.lstrip("/\\")
            return left.rstrip("/\\") + "/" + right.lstrip("/\\")
        # 属性链：`X.parent` / `X.resolve()` 之类
        if isinstance(node, ast.Attribute):
            if self._mentions_file(node) and node.attr == "parent":
                return PACK_DIR
            if node.attr in ("parent", "resolve", "absolute", "expanduser"):
                return self.path(node.value)
            if isinstance(node.value, ast.Name) and node.value.id in ("self", "cls"):
                return None
            return None
        # 下标：os.environ["X"] 不是路径
        return None

    @staticmethod
    def _mentions_file(node) -> bool:
        return any(isinstance(n, ast.Name) and n.id == "__file__" for n in ast.walk(node))

    # — 主机名 —
    def host(self, node) -> str | None:
        """从 URL 参数里取主机名。只认字面量 —— 变量就报 unresolved。"""
        if isinstance(node, ast.Name):
            v = self.env.get(node.id)
            return self._host_of(v) if v else None
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return self._host_of(node.value)
        if isinstance(node, ast.JoinedStr):
            for v in node.values:
                if isinstance(v, ast.Constant) and isinstance(v.value, str):
                    h = self._host_of(v.value)
                    if h:
                        return h
            return None
        if isinstance(node, ast.Call):
            nm = self.name(node.func)
            if nm.endswith("Request") and node.args:      # urllib Request("url")
                return self.host(node.args[0])
        return None

    @staticmethod
    def _host_of(s: str | None) -> str | None:
        if not s:
            return None
        i = s.find("://")
        if i < 0:
            return None
        rest = s[i + 3:]
        for sep in ("/", "?", "#", ":"):
            j = rest.find(sep)
            if j >= 0:
                rest = rest[:j]
        return rest or None

    # — 命令명 —
    def cmd(self, node) -> str | None:
        """从 exec 的第 1 个参数取命令名。"""
        if isinstance(node, ast.List) and node.elts:
            first = node.elts[0]
            if isinstance(first, ast.Constant) and isinstance(first.value, str):
                return first.value
            # [sys.executable, "x.py"] → 跑自己的脚本，不算外部命令
            if isinstance(first, ast.Attribute) and self.name(first) == "sys.executable":
                return "(自解释器)"
            if isinstance(first, ast.Name) and first.id in self.env:
                v = self.env[first.id]
                return v.split()[0] if v else None
            return None
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return node.value.split()[0] if node.value.strip() else None
        if isinstance(node, ast.Name):
            if node.id == "sys.executable" or self.name(node) == "sys.executable":
                return "(自解释器)"
            v = self.env.get(node.id)
            return v.split()[0] if v else None
        return None


def _reads_outer(node) -> bool:
    """RHS 是不是"从外面读进来的"（argv / input / 环境变量）。"""
    for x in ast.walk(node):
        if isinstance(x, ast.Attribute) and x.attr in ("argv", "environ"):
            return True
        if isinstance(x, ast.Call) and isinstance(x.func, ast.Name) \
                and x.func.id == "input":
            return True
    return False


def _collect(ctx: Ctx) -> None:
    """收集 import 别名与赋值表。"""
    if ctx.tree is None:
        return
    for n in ast.walk(ctx.tree):
        if isinstance(n, ast.Import):
            for a in n.names:
                if a.asname:
                    ctx.aliases[a.asname] = a.name
                else:
                    # ⚠️ `import urllib.request` 绑定的是**顶层名** `urllib`，不是 `urllib.request`。
                    #    绑错会变成 `urllib.request.request.urlopen` → 匹配不上 sink 表
                    #    → **网络出站检测全部静默失效**（2026-09-17 实测踩到，
                    #    越界夹具里的 net:out 两条一条都没抓到）。
                    root = a.name.split(".")[0]
                    ctx.aliases[root] = root
        elif isinstance(n, ast.ImportFrom):
            mod = n.module or ""
            for a in n.names:
                ctx.aliases[a.asname or a.name] = f"{mod}.{a.name}" if mod else a.name

    # 赋值：先收集，冲突的标为不确定
    for n in ast.walk(ctx.tree):
        if isinstance(n, ast.Assign):
            for t in n.targets:
                if isinstance(t, ast.Name):
                    v = ctx.path(n.value)
                    if t.id in ctx.env and ctx.env[t.id] != v:
                        ctx.ambiguous.add(t.id)
                    ctx.env[t.id] = v
    for k in ctx.ambiguous:
        ctx.env[k] = None

    # 函数参数名（含 lambda）
    for n in ast.walk(ctx.tree):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            a = n.args
            for grp in (a.posonlyargs, a.args, a.kwonlyargs):
                for x in grp:
                    ctx.params.add(x.arg)
            if a.vararg:
                ctx.params.add(a.vararg.arg)
            if a.kwarg:
                ctx.params.add(a.kwarg.arg)

    # 循环 / 推导式 / with-as 绑定的名字 —— 同样是"外面来的数据"
    for n in ast.walk(ctx.tree):
        if isinstance(n, ast.For):
            for x in ast.walk(n.target):          # 含元组解包 `for a, b in ...`
                if isinstance(x, ast.Name):
                    ctx.params.add(x.id)
        elif isinstance(n, ast.withitem) and isinstance(n.optional_vars, ast.Name):
            ctx.params.add(n.optional_vars.id)
        elif isinstance(n, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
            for gen in n.generators:
                for x in ast.walk(gen.target):
                    if isinstance(x, ast.Name):
                        ctx.params.add(x.id)

    # 从 argv / input() / 环境 读来的名字
    # ⚠️ 不能拿 `ast.dump()` 做子串匹配 —— `sys.argv[1]` 的 dump 里
    #    `id='sys'` 和 `attr='argv'` 是**分开**的，拼不出连续的 "sys.argv"。
    #    （2026-09-17 踩到：`img = Path(sys.argv[1])` 一直判不出是外部输入。）
    for n in ast.walk(ctx.tree):
        if not isinstance(n, ast.Assign) or not n.targets:
            continue
        if not _reads_outer(n.value):
            continue
        for t in ast.walk(n.targets[0]):
            if isinstance(t, ast.Name):
                ctx.external.add(t.id)

    # 派生传播（**只做一轮**）：参数派生出来的变量还是"外面来的"。
    #    例：`em` 是参数 → `src = em.get("X")` → src 也算外部。
    #    只做一轮是有意的：再往下追就会把"从外部数据拼出来的可疑路径"
    #    也洗成正常写法。纪律是高精确度低召回，宁可少报也别把可疑洗白。
    outer = ctx.params | ctx.external
    for n in ast.walk(ctx.tree):
        if not isinstance(n, ast.Assign) or not n.targets:
            continue
        used = {x.id for x in ast.walk(n.value) if isinstance(x, ast.Name)}
        if not (used & outer):
            continue
        for t in ast.walk(n.targets[0]):
            if isinstance(t, ast.Name):
                ctx.external.add(t.id)

    # 循环变量遍历字面量集合 → 可以精确展开，不是猜
    for n in ast.walk(ctx.tree):
        if not isinstance(n, ast.For):
            continue
        tgt = n.target
        if not isinstance(tgt, ast.Name):
            continue
        it = n.iter
        if isinstance(it, (ast.Tuple, ast.List, ast.Set)):
            vals = [e.value for e in it.elts
                    if isinstance(e, ast.Constant) and isinstance(e.value, str)]
            if vals and len(vals) == len(it.elts):
                ctx.multi[tgt.id] = vals
    _seed_env_from_source(ctx)


def _seed_env_from_source(ctx: Ctx) -> None:
    """把 `HERE = Path(__file__).resolve().parent` 这类认出来 → $INSTALL_DIR。

    为什么需要这条窄口子：AST 里它是 `Call(Attribute(Attribute(Call(Path,[__file__]),'resolve'),'parent'))`，
    而 `Path(__file__)` 的 `__file__` 在 AST 里只是个 Name —— 求不出运行时值。
    但**这一种写法是包目录的通用惯例**，认它收益远大于风险（认错了最多把一处
    本该越界的算成包内；而包目录本来就可读写）。
    只认"表达式里出现 __file__ 且带 .parent"，别的一概不认。
    """
    if ctx.tree is None:
        return
    for n in ast.walk(ctx.tree):
        if not isinstance(n, ast.Assign):
            continue
        if not (n.value and Ctx._mentions_file(n.value)):
            continue
        if "parent" not in ast.dump(n.value):
            continue
        for t in n.targets:
            if isinstance(t, ast.Name) and ctx.env.get(t.id) is None:
                ctx.env[t.id] = PACK_DIR


# ── 主入口 ─────────────────────────────────────────────────────────────
def _usage(cap, val, why, rel, line, src_line, resolvable=True, soft=False) -> dict:
    """soft=True 表示"这条解析不出是正常的"（参数/循环变量），报告里降级。

    为什么要区分：每个函数都收参数。把它们一律报成"中等提醒"，
    报告会被几十条"无法静态确定"淹掉，用户就再也不看这一栏了 ——
    **一栏全是噪音，等于没有这一栏。**
    """
    return {"cap": cap, "value": val, "file": rel, "line": line,
            "evidence": src_line.strip()[:180], "why": why,
            "resolvable": resolvable, "soft": soft}


UNRESOLVED = "(无法静态确定)"


def _scan_file(p: Path, rel: str) -> list[dict]:
    try:
        src = p.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return []
    if not src.strip():
        return []

    ctx = Ctx(src)
    _collect(ctx)
    if ctx.tree is None:
        return [{
            "cap": "fs:read", "value": UNRESOLVED, "file": rel, "line": 1,
            "evidence": "（这个文件解析不了）", "why": "语法错误，无法分析",
            "resolvable": False,
        }]

    lines = src.splitlines()

    def raw(ln: int) -> str:
        return lines[ln - 1] if 0 < ln <= len(lines) else ""

    out: list[dict] = []

    for n in ast.walk(ctx.tree):
        # ── os.environ["X"]（下标，不是调用）
        if isinstance(n, ast.Subscript) and ctx.name(n.value) in ("os.environ", "environ"):
            key = n.slice
            vals = ctx.values_for(key)
            if vals:
                for v in vals:
                    out.append(_usage("env", v, "读环境变量", rel, n.lineno, raw(n.lineno)))
            else:
                out.append(_usage("env", UNRESOLVED, "读环境变量（键不是字面量）",
                                  rel, n.lineno, raw(n.lineno), resolvable=False,
                                  soft=ctx.is_external(key)))
            continue
        if not isinstance(n, ast.Call):
            continue

        nm = ctx.name(n.func)
        if not nm:
            continue
        line = getattr(n, "lineno", 1)
        ev = raw(line)

        # ① open(路径, 模式) —— **分开看两个参数**，这正是正则搞错的地方
        if nm in ("open", "io.open", "codecs.open", "os.open"):
            arg = n.args[0] if n.args else None
            mode = ""
            if len(n.args) > 1 and isinstance(n.args[1], ast.Constant) \
                    and isinstance(n.args[1].value, str):
                mode = n.args[1].value
            for kw in n.keywords:
                if kw.arg == "mode" and isinstance(kw.value, ast.Constant) \
                        and isinstance(kw.value.value, str):
                    mode = kw.value.value
            writing = any(c in mode for c in "wax+")
            cap = "fs:write" if writing else "fs:read"
            why = "以写模式打开" if writing else "读取文件"
            vals = ctx.values_for(arg)
            if vals:
                for v in vals:
                    out.append(_usage(cap, v, why, rel, line, ev))
            else:
                out.append(_usage(cap, UNRESOLVED, "open() 的路径不是字面量",
                                  rel, line, ev, resolvable=False,
                                  soft=ctx.is_external(arg)))
            continue

        # ③ 路径工具函数 —— **必须排在"对象方法"之前**。
        #    `os.path.exists(x)` 的 attr 也叫 `exists`，会被对象方法分支截走，
        #    而它的"接收者"是模块 `os.path` 不是变量 → 被误判成"解析不出"。
        #    （2026-09-17 踩到：和"规则③要排在规则②之前"是同一类顺序错误。）
        if nm in READ_PATH0 or nm in WRITE_PATH0:
            cap = "fs:write" if nm in WRITE_PATH0 else "fs:read"
            arg = n.args[0] if n.args else None
            vals = ctx.values_for(arg)
            if vals:
                for v in vals:
                    out.append(_usage(cap, v, f"调用 {nm}()", rel, line, ev))
            else:
                out.append(_usage(cap, UNRESOLVED, f"调用 {nm}()", rel, line, ev,
                                  resolvable=False, soft=ctx.is_external(arg)))
            continue

        # ④ 源+目标（rename / copy / move）
        if nm in BOTH_PATHS:
            a0 = n.args[0] if len(n.args) > 0 else None
            a1 = n.args[1] if len(n.args) > 1 else None
            src, dst = ctx.path(a0), ctx.path(a1)
            out.append(_usage("fs:read", src or UNRESOLVED, f"{nm}() 读源路径",
                              rel, line, ev, resolvable=bool(src),
                              soft=ctx.is_external(a0)))
            out.append(_usage("fs:write", dst or UNRESOLVED, f"{nm}() 写目标路径",
                              rel, line, ev, resolvable=bool(dst),
                              soft=ctx.is_external(a1)))
            continue

        # ② 路径对象上的方法 —— **路径在接收者上**，不是参数
        #    （这正是正则搞错的地方：它去参数里找路径，把 `open(x,"rb")` 的 `"rb"` 当成路径）
        if isinstance(n.func, ast.Attribute) and n.func.attr in (M_READ | M_WRITE):
            attr = n.func.attr
            recv = n.func.value
            cap = "fs:write" if attr in M_WRITE else "fs:read"
            # `.write(数据)` 是写内容，receiver 是文件对象不是路径 → 不在这里判
            if attr == "write":
                continue
            path = ctx.path(recv)
            if path:
                out.append(_usage(cap, path, f"调用 .{attr}()", rel, line, ev))
            elif ctx.name(recv) not in ("sys.stdout", "sys.stderr"):
                out.append(_usage(cap, UNRESOLVED, f".{attr}() 的接收者不是字面量路径",
                                  rel, line, ev, resolvable=False,
                                  soft=ctx.is_external(recv)))
            continue

        # ⑤ 网络出站
        if nm in NET_CALLS:
            arg = n.args[0] if n.args else None
            # socket.create_connection(("host", port))
            if isinstance(arg, ast.Tuple) and arg.elts:
                arg = arg.elts[0]
            h = ctx.host(arg)
            out.append(_usage("net:out", h or UNRESOLVED, "发起网络请求",
                              rel, line, ev, resolvable=bool(h)))
            continue
        # sock.connect(("host", port))
        if isinstance(n.func, ast.Attribute) and n.func.attr in ("connect", "connect_ex"):
            arg = n.args[0] if n.args else None
            if isinstance(arg, ast.Tuple) and arg.elts:
                arg = arg.elts[0]
            h = ctx.host(arg) or (arg.value if isinstance(arg, ast.Constant)
                                  and isinstance(arg.value, str) else None)
            out.append(_usage("net:out", h or UNRESOLVED, "TCP 连接",
                              rel, line, ev, resolvable=bool(h)))
            continue

        # ⑥ 执行外部命令
        if nm in EXEC_CALLS:
            arg = n.args[0] if n.args else None
            c = ctx.cmd(arg)
            if c == "(自解释器)":
                out.append(_usage("exec", "(自解释器)",
                                  "用 sys.executable 跑自己的脚本（不用声明）",
                                  rel, line, ev))
            else:
                out.append(_usage("exec", c or UNRESOLVED, "执行外部命令",
                                  rel, line, ev, resolvable=bool(c)))
            continue

        # ⑦ 读环境变量（函数形式）
        if nm in ENV_CALLS or nm == "os.environ.get":
            key = n.args[0] if n.args else None
            vals = ctx.values_for(key)
            if vals:
                for v in vals:
                    out.append(_usage("env", v, "读环境变量", rel, line, ev))
            else:
                out.append(_usage("env", UNRESOLVED, "读环境变量（键不是字面量）",
                                  rel, line, ev, resolvable=False,
                                  soft=ctx.is_external(key)))
            continue

        # ⑧ 监听端口
        if nm in LISTEN_CALLS:
            host = port = None
            a = n.args[0] if n.args else None
            if isinstance(a, ast.Tuple) and len(a.elts) >= 2:
                host = a.elts[0].value if isinstance(a.elts[0], ast.Constant) else None
                port = a.elts[1].value if isinstance(a.elts[1], ast.Constant) else None
            else:
                for kw in n.keywords:
                    if kw.arg == "host":
                        host = kw.value.value if isinstance(kw.value, ast.Constant) else None
                    if kw.arg == "port":
                        port = kw.value.value if isinstance(kw.value, ast.Constant) else None
            if host is not None or port is not None:
                v = f"{host if host is not None else '*'}:{port if port is not None else '*'}"
                out.append(_usage("listen", v, "监听端口", rel, line, ev))
            else:
                out.append(_usage("listen", UNRESOLVED, "监听端口（参数非字面量）",
                                  rel, line, ev, resolvable=False))
            continue

    return out


def extract(root: Path) -> list[dict]:
    """遍历包里的 Python 文件，提取能力使用点。接口与旧实现一致。"""
    uses: list[dict] = []
    skip = {"__pycache__", ".git", ".svn", "node_modules", ".venv", "venv", ".tox"}
    for p in sorted(root.rglob("*")):
        if not p.is_file() or p.suffix.lower() not in PY_EXT:
            continue
        if any(part in skip for part in p.relative_to(root).parts):
            continue
        rel = p.relative_to(root).as_posix()
        uses.extend(_scan_file(p, rel))

    # 去重（同一行同一能力同一值只报一次）
    seen, uniq = set(), []
    for u in uses:
        k = (u["cap"], u["value"], u["file"], u["line"])
        if k in seen:
            continue
        seen.add(k)
        uniq.append(u)
    uniq.sort(key=lambda u: (u["file"], u["line"] or 0))
    return uniq
