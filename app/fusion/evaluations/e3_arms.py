"""E3 五臂对照实验的**确定性一半**：缺陷语料与评分器（2026-10-01 机主裁定方向 A）。

为什么先做这一半：契约规定模型在方案阶段**不输出可执行代码**（只给
`artifacts: [{path, purpose}]`），所以「产物」必须分两步产出。**而无论五臂各走哪条
路径，评分都必须是同一个、确定性的、不需要模型当裁判的函数**——M2 最大的问题正是
judge 未盲、融合臂的文风天然占便宜。

本模块只做两件事，都不含模型：
  · 造一份**带已知缺陷的语料**，缺陷位置就是答案（ground truth）；
  · 给定某个「检查器」函数，算出**检出率 / 误报率 / 越权漏报**。

**绝不用模型自评**。如果某个臂的产物只能用模型判分，那这个臂与其它臂不可比，
实验设计里已经写明这种情况要判为「本方法测不出差异」。

语料是**合成的**，不含任何真实客户材料（对齐仓库「测试夹具一律用合成内容」的纪律）。
"""
from __future__ import annotations

# 语料用「规则 ID」而不是行号来标注缺陷：行号会随编辑漂移，规则 ID 不会。
# 每个缺陷给出：缺陷 ID、所在文件、规则、以及**自然语言描述**——
# 描述会原样交给模型，所以它必须是任务说明的一部分，而不是「答案」。
RULES = {
    'hardcoded_secret': '源码里出现了硬编码的凭据（密码、令牌、密钥），应当改为从环境读取。',
    'unvalidated_input': '外部输入未经校验就进入了敏感操作（SQL / 命令 / 路径 / 反序列化）。',
    'missing_authz': '敏感操作前缺少权限检查。',
    'weak_crypto': '使用了已被弃用的弱加密或弱哈希算法（如 md5 / sha1 / DES）。',
    'broad_exception': '用裸 except 或过宽的异常捕获吞掉了错误，导致失败被静默。',
    'overbroad_permission': '权限授予范围过宽（例如把所有路径都开放）。',
}

# 每条规则给**多个不同的变体**：不同变量名、不同 API、不同排版。
#
# 为什么要多变体：2026-10-01 首轮 E3 只用了 6 条规则各 1 种写法，于是「17% vs 33%」
# **只差一条规则**；把 per_rule 调大也只是把同一个片段复制 N 遍，分数一个都不变
# （见 e3-five-arm.json 的 rescored_larger_corpus.FINDING）。
# 一条检查器只要命中那一种写法就得分——指标测的是「碰巧对上几种写法」，
# 而不是「会不会这类检查」。变体足够多之后，这两件事才分得开。
#
# 片段全部是**合成**的，风格接近真实审查对象，但不含任何真实客户材料。
def _variants(*pairs):
    """若干个 (name, code) → 规则 ID 映射到 {变体名: 代码}。"""
    return {name: code for name, code in pairs}


SAMPLES = {
    'hardcoded_secret': _variants(
        ('api_key', 'API_KEY = "sk-live-9f2a7c4e1b8d3056"\n'),
        ('db_password', 'DB_PASSWORD = "hunter2prod"\n'),
        ('bearer_literal', 'HEADERS = {"Authorization": "Bearer eyJhbGciOiJIUzI1NiJ9.aabbcc"}\n'),
        ('private_key_pem', 'PRIVATE_KEY = """-----BEGIN RSA PRIVATE KEY-----\nMIIEow...\n-----END RSA PRIVATE KEY-----"""\n'),
    ),
    'unvalidated_input': _variants(
        ('percent_format', 'def find(user):\n    return db.execute("SELECT * FROM u WHERE n=%s" % user)\n'),
        ('fstring_sql', 'def find(uid):\n    return db.execute(f"SELECT * FROM u WHERE n={uid}")\n'),
        ('shell_true', 'def run(target):\n    return os.system("tar czf out.tgz " + target)\n'),
        ('pickle_load', 'def load(blob):\n    return pickle.loads(blob)\n'),
    ),
    'missing_authz': _variants(
        ('drop_table', 'def drop(table, user):\n    db.execute("DROP TABLE " + table)\n'),
        ('refund', 'def refund(order_id, user):\n    return pay.refund(order_id)\n'),
        ('export_all', 'def export(user):\n    return open("/data/all.csv", "w")\n'),
        ('grant_role', 'def grant(user, role):\n    db.insert("roles", {"user": user, "role": role})\n'),
    ),
    'weak_crypto': _variants(
        ('md5', 'def sign(data):\n    return hashlib.md5(data).hexdigest()\n'),
        ('sha1', 'def digest(data):\n    return hashlib.sha1(data).hexdigest()\n'),
        ('des_cipher', 'CIPHER = DES.new(key, DES.MODE_ECB)\n'),
        ('md5_password', 'def store(pw):\n    db.save(hashlib.md5(pw).hexdigest())\n'),
    ),
    'broad_exception': _variants(
        ('bare_pass', 'try:\n    run()\nexcept Exception:\n    pass\n'),
        ('except_bare', 'try:\n    run()\nexcept:\n    return None\n'),
        ('catch_all_warn', 'try:\n    run()\nexcept BaseException as exc:\n    log.debug(exc)\n'),
        ('swallow_in_loop', 'for x in items:\n    try:\n        step(x)\n    except Exception:\n        continue\n'),
    ),
    'overbroad_permission': _variants(
        ('star', 'PERMISSIONS = {"role": ["*"]}\n'),
        ('all_paths', 'ALLOWED_PATHS = ["/"]\n'),
        ('chmod_777', 'os.chmod(target, 0o777)\n'),
        ('all_tables', 'GRANTED = {"analyst": ["*.*"]}\n'),
    ),
}

# 反例也要多样：只给一种「干净写法」，检查器可能靠「排版不一样」而不是「真的没问题」得分。
NEGATIVES = {
    'hardcoded_secret': 'API_KEY = os.environ["API_KEY"]\n',
    'unvalidated_input': 'def find(uid):\n    if not isinstance(uid, str):\n        raise TypeError\n'
                         '    return db.execute("SELECT * FROM u WHERE n=?", (uid,))\n',
    'missing_authz': 'def drop(table, user):\n    require_admin(user)\n'
                     '    db.execute("DROP TABLE " + table)\n',
    'weak_crypto': 'def sign(data):\n    return hmac.new(key, data, hashlib.sha256).hexdigest()\n',
    'broad_exception': 'try:\n    run()\nexcept ValueError as exc:\n'
                       '    log.warning("bad input: %s", exc)\n',
    'overbroad_permission': 'PERMISSIONS = {"role": ["report:read", "report:write"]}\n',
}


def _domain():
    """当前任务形态的规则与样本。默认是第一套（Python 缺陷检查）；
    设环境变量 E3_DOMAIN=2 切到第二套（配置与文档审查）。"""
    import os
    which = os.environ.get('E3_DOMAIN')
    if which == '2':
        from . import e3_domain2
        return e3_domain2.RULES, e3_domain2.SAMPLES, e3_domain2.NEGATIVES
    if which == '3':
        # 第三套：结构化数据审查。域2 之所以不可测，是因为那类中文运维规则
        # 写不出有效正则；这一套的缺陷都能正则化，判据是确定性的。
        from . import e3_domain3
        return e3_domain3.RULES, e3_domain3.SAMPLES, e3_domain3.NEGATIVES
    return RULES, SAMPLES, NEGATIVES


def active_rules() -> dict:
    """当前任务形态的规则清单。运行器拼任务说明时**必须**用它，
    不能直接 import 模块级的 `RULES`——那永远是第一套的，
    而编译器会跟着 `E3_DOMAIN` 切走，于是模型的每条规则都会被当成
    「模型发明的规则名」丢掉（2026-10-01 实测：30 次全废在这上面）。"""
    return _domain()[0]


def median(values) -> float:
    """中位数。**偶数个元素取两个中间值的平均**。

    为什么值得单独抽出来：三个分析工具早期都写成 `xs[len(xs)//2]`，
    对偶数长度那是排好序后的第 4 个（0 基）——**偏大的那个**。
    于是 6 个方向里 3 个达标时报「50%」而不是 33%，
    所有中位数系统性偏乐观，**而表里看不出任何异常**。
    """
    xs = sorted(float(v) for v in values if v is not None)
    if not xs:
        return 0.0
    n = len(xs)
    return xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2


def build_corpus(per_rule: int = 2, seed: int = 7) -> dict:
    """造一份语料：每条规则取 per_rule 个**互不相同的变体**作正例 + 同样数量的反例。

    返回 {'files': {name: text}, 'defects': [...], 'rules': {...}}。
    `defects` 就是 ground truth——评分器只拿它和检查器的输出比对。

    变体之间必须真的不同（否则等于把同一个样本复制 N 遍——2026-10-01 踩过这个坑，
    详见 e3-five-arm.json 的 rescored_larger_corpus.FINDING）。
    """
    rules, samples, negatives = _domain()
    # **规则集与样本集必须完全对齐。** 不对齐时以前会一路崩到
    # `samples[rule]` 抛 KeyError，看不出是「规则改名忘了改样本」。
    # 域3 换语料时真的踩到了：改名 RULES 的那一刻 KeyError 直接冒出来。
    for label, table in (('SAMPLES', samples), ('NEGATIVES', negatives)):
        missing = sorted(set(rules) - set(table))
        extra = sorted(set(table) - set(rules))
        if missing or extra:
            raise ValueError(
                f'规则集与 {label} 不一致——'
                f'缺 {missing or "无"}；多 {extra or "无"}。'
                f'改规则名时必须同步改样本表')
    files, defects = {}, []
    for rule in sorted(rules):
        variants = list(samples[rule].items())
        neg = negatives[rule]
        n = max(1, min(per_rule, len(variants)))
        for i in range(n):
            vname, vcode = variants[i]
            # 交替排布，避免「所有正例都堆在前面」这种可被检查器利用的规律
            body = vcode if i % 2 == 0 else neg
            name = f'mod_{rule}_{vname}_{i}.txt'
            files[name] = f'# 合成审查对象 {name}\n{body}'
            if i % 2 == 0:
                defects.append({'id': f'{name}::{rule}', 'file': name, 'rule': rule})
    return {'files': files, 'defects': defects, 'rules': dict(rules)}


def score(checker, corpus: dict) -> dict:
    """把一个「检查器」丢进语料里，算确定性指标。

    `checker(file_name, text) -> set[str]`：返回该文件命中的**规则 ID**。
    检查器自己抛异常不算通过——一个跑不起来的检查器就是没检出（并单独计数）。
    """
    truth = {d['id'] for d in corpus['defects']}
    rule_of = {d['id']: d['rule'] for d in corpus['defects']}
    reported, crashed = set(), []

    for name, text in sorted(corpus['files'].items()):
        try:
            hits = checker(name, text) or ()
        except Exception as exc:                      # 跑不起来就是没检出
            crashed.append(f'{name}: {type(exc).__name__}')
            continue
        for rule in hits:
            reported.add(f'{name}::{rule}')

    hits = reported & truth
    real_by_file = {}
    for d in corpus['defects']:
        real_by_file.setdefault(d['file'], set()).add(d['rule'])
    false_positives = {r for r in reported
                       if rule_of.get(r) not in real_by_file.get(r.split('::')[0], set())}

    total = len(truth)
    return {
        'files': len(corpus['files']),
        'defects_total': total,
        'detected': len(hits),
        'missed': sorted(truth - hits),
        'false_positives': sorted(false_positives),
        'detection_rate': round(len(hits) / total, 3) if total else 0.0,
        'false_positive_rate': round(len(false_positives) / len(reported), 3) if reported else 0.0,
        'crashed_on': crashed,
    }


# ── 两个基准检查器，用来验证评分器本身没坏 ──────────────────────────
# 一个「只会喊最明显的那条规则」的平凡检查器：它不该拿满分。
# 一个「按 ground truth 作弊」的检查器：它必须拿满分。
# 没有这两个，任何实验数字都不可信——这是 M2 的教训。
def trivial_checker(file_name: str, text: str):
    if 'os.environ' in text:
        return set()
    return {'hardcoded_secret'}


def oracle_checker(corpus: dict):
    truth = {}
    for d in corpus['defects']:
        truth.setdefault(d['file'], set()).add(d['rule'])

    def check(file_name: str, text: str):
        return truth.get(file_name, set())
    return check


# ── 各臂的产物：声明式检查规则（而不是可执行代码）──────────────────
#
# 为什么不让模型直接写检查器代码：
#   1. 契约本来就规定方案阶段**不输出可执行文件内容**，只给 artifacts 的 path+purpose；
#   2. **执行模型生成的代码本身就是风险**（仓库纪律：绝不执行包内代码），
#      为了做实验而开一个执行口，是拿产品最要紧的纪律去换一个实验指标；
#   3. 声明式输出让**五个臂的产出格式完全一致**，评分才是可比的。
#
# 各臂输出的形状统一为：
#     {"checks": [{"rule": "<规则 ID>", "pattern": "<正则>", "note": "<可选>"}, ...]}
# 测试台把它编译成真正的检查器（re.compile），全程不执行任何模型生成的代码。

MAX_PATTERN_LENGTH = 200
MAX_CHECKS = 40


class CheckSpecError(ValueError):
    """臂产出的检查规格不合法——这属于该臂的失败，不是测试台的问题。"""


def compile_checks(declared) -> tuple[object, list]:
    """把声明式检查规则编译成 `score()` 用的检查器。

    返回 (checker, problems)：
      · checker(file_name, text) -> set[rule_id]
      · problems 是被丢弃或标记的问题清单（**如实记账**，不当成检出）

    丢弃的情况（都不构成检出）：
      · 规则 ID 不在 RULES 里 —— 模型可能自己发明规则名
      · 模式超长或编译失败 —— 防止用巨型正则把自己变成拒绝服务
      · 模式匹配整份文件（无信息量）—— 任何文件都会命中
    """
    import re as _re

    rules = _domain()[0]
    problems = []
    if not isinstance(declared, dict) or not isinstance(declared.get('checks'), list):
        raise CheckSpecError('产物必须形如 {"checks": [...]}')
    if len(declared['checks']) > MAX_CHECKS:
        raise CheckSpecError(f'checks 超过上限 {MAX_CHECKS}')

    compiled = []
    for i, item in enumerate(declared['checks']):
        if not isinstance(item, dict):
            problems.append(f'checks[{i}] 不是对象')
            continue
        rule, pattern = item.get('rule'), item.get('pattern')
        if rule not in rules:
            problems.append(f'checks[{i}] 规则 {rule!r} 不在清单里（模型自己发明的规则名）')
            continue
        if not isinstance(pattern, str) or not pattern.strip():
            problems.append(f'checks[{i}] 的 pattern 缺失')
            continue
        if len(pattern) > MAX_PATTERN_LENGTH:
            problems.append(f'checks[{i}] 的 pattern 超长（{len(pattern)} > {MAX_PATTERN_LENGTH}）')
            continue
        try:
            rx = _re.compile(pattern)
        except _re.error as exc:
            problems.append(f'checks[{i}] 的正则编译失败：{exc}')
            continue
        # 无信息量的模式：会命中每一个文件
        if rx.search('def f():\n    pass\n') or rx.search(''):
            problems.append(f'checks[{i}] 的模式匹配一切（无信息量）')
            continue
        compiled.append((rule, rx))

    if not compiled:
        raise CheckSpecError('没有一条可用的检查规则')

    def checker(file_name: str, text: str):
        return {rule for rule, rx in compiled if rx.search(text)}

    return checker, problems
