"""五基线对照实验跑批器（46 号文批次 2b 的可执行部分）。

    python tools/five_arm.py --result <full-result.json> --orientation C \
        --pair libai,anti-cheat-scoring --stage 0

## 阶段

- `--stage 0`：只生成判分器 + 可证伪性检查（零五臂消耗，先验证判分器可用）；
- `--stage 1`：本包对全量（五臂 × `--n` 次，判分器必须已冻结）。

## 纪律（46 号文，写死在代码里）

- **五臂唯一变量 = 材料形态**：任务语句（problem + success_criterion + 产物路径）
  五臂逐字同一份；生成管道同一套（materialize.generate_files：哨兵传输 + 本地校验 + 定点重试）；
- **泄漏守卫**：非 fusion 臂的 plan **不允许**出现 new_mechanism / workflow /
  contribution 等机制字段——任务语句只说「建什么」，机制让各臂自己长出来；
- **判分器冻结**：生成 → 语法检查 → 对「空骨架包」必须 FAIL（可证伪性硬门槛）→
  sha256 记档；跑臂途中判分器不变，变了就五臂全部重跑；
- **留档**：`app/fusion/evaluations/five-arm/<pair>/<arm>-<n>.json` 逐次留档，
  已存在即拒绝（换 --tag，不覆盖）；鉴权失败不写留档（同 ab-blocksplit 纪律）。

## 判分口径

- 被测包得分 = 判分器通过项数 / 总项数；退出码非 0 记 0 分；被判分器崩溃记 0 分并留 detail；
- 被测包自身 selftest（模型写的）结果只作参考列，不进主表——「可运行」≠「满足验收」。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _key import load_key                                    # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.fusion.engine import chat_complete, unfence          # noqa: E402
from app.fusion.materialize import (check_file, failed_check_lines, generate_files,  # noqa: E402
                                    parse_selftest_checks, parse_sentinel,
                                    plan_context, repair_round, run_selftest)
from app.fusion.packages import FusionError                  # noqa: E402
from app.fusion.slices import (build_composition_graph, parent_symbol_whitelist as slice_symbols,
                               slice_manifest, validate_slice_spec, verify_manifest)  # noqa: E402

EVAL = ROOT / 'app' / 'fusion' / 'evaluations' / 'five-arm'
ENDPOINT = os.environ.get('FLASHPOINT_ENDPOINT', 'https://open.bigmodel.cn/api/paas/v4/chat/completions')
MODEL = os.environ.get('FLASHPOINT_MODEL', 'glm-4.5-air')
THINKING = os.environ.get('FLASHPOINT_THINKING', 'disabled') or None
MAX_TOKENS = int(os.environ.get('FLASHPOINT_MAX_TOKENS', '16384'))
TIMEOUT = int(os.environ.get('FLASHPOINT_TIMEOUT', '300'))
CONNECT_RETRIES = int(os.environ.get('FLASHPOINT_CONNECT_RETRIES', '0'))
ARMS = ('A_only', 'B_only', 'concatenation', 'model_only', 'fusion')
#: 非 fusion 臂的 plan 里禁止出现的机制字段（46 号文 §三 泄漏守卫）。
MECHANISM_KEYS = ('new_mechanism', 'workflow', 'contribution', 'ablation', 'gaps_to_fill')
AUTH_HINT = re.compile(r'login fail|密钥无效|未提供|unauthor|invalid api key|401', re.I)
#: 配额/余额类死亡（2026-10-14 实测：DeepSeek 402 Insufficient Balance 中途烧穿，
#: round-2 后 13 次全是 1s 死调用还落了盘——这类失败不是实验数据，照鉴权纪律不写档）。
QUOTA_HINT = re.compile(r'HTTP 402|insufficient balance|余额不足|429|quota|限额', re.I)

GRADER_SYSTEM = (
    'You author a deterministic offline grader script for a Skill package task. '
    'Reply with RAW file content only — the FIRST line must be exactly '
    '"===PATH: grader.py===" and the LAST line exactly "===END===", everything '
    'between them is the complete Python file. The script is run as '
    '`python grader.py <package_dir>` where argv[1] is the directory of the '
    'package under test. It may import ONLY the standard library and modules '
    'found inside that package directory (insert argv[1] into sys.path). It must '
    'actually exercise behavior: call the package functions with inputs you '
    'construct inline and check real outputs — a check that passes on empty or '
    'stub files is invalid. Print exactly one line per check before exiting: '
    '"[CHECK] PASS <short name>" or "[CHECK] FAIL <short name> - <reason>". '
    'Exit 0 only when every check passes, otherwise exit 1.')


def locate(name: str) -> Path:
    """查找顺序：仓库内 curated 目录 → 本机 SkillHub 下载区（同 ab-blocksplit / fuse-pair）。"""
    for folder in ('skillhub-skill', 'app/examples'):
        p = ROOT / folder / name
        if (p / 'SKILL.md').exists():
            return p
    external = Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) \
        / 'flashpoint' / 'skillhub-packs' / name
    if (external / 'SKILL.md').exists():
        return external
    raise SystemExit('missing package: ' + name)


def lean_text(root: Path, budget: int) -> tuple:
    """SKILL.md 必留，其余按体积升序整文件装满预算。返回 (text, included, dropped)。"""
    skill = root / 'SKILL.md'
    if not skill.is_file():
        raise SystemExit('missing SKILL.md: %s' % root)
    files = []
    for path in sorted(root.rglob('*')):
        if path.is_file():
            rel = path.relative_to(root).as_posix()
            if rel == 'SKILL.md' or path.stat().st_size <= budget:
                files.append((rel, path))
    parts, included, used = [skill.read_text(encoding='utf-8', errors='replace')], ['SKILL.md'], 0
    for rel, path in sorted(files, key=lambda item: item[1].stat().st_size):
        if rel == 'SKILL.md':
            continue
        text = path.read_text(encoding='utf-8', errors='replace')
        if used + len(text) > budget:
            continue
        parts.append('===== %s =====\n%s' % (rel, text))
        included.append(rel)
        used += len(text)
    dropped = [rel for rel, _ in files if rel not in included]
    return '\n\n'.join(parts), included, dropped


def sample_focus(cand: dict, k: int = 2, seed: int | None = None) -> str:
    """机制1（Skill-Mix 式）：从候选的验收判据里随机抽 k 个能力要素组合成聚焦子句。

    目的：固定任务三轮全零——任务难度死锁。随机组合让任务难度天然分档，
    且组合空间天文级大 → 天然测试「未见组合」。同一 run 内五臂共享同一采样
    （seed 固定），保持可比。"""
    import random
    rng = random.Random(seed)
    crit = (cand.get('evaluation') or [{}])[0].get('success_criterion') or ''
    # 判据通常是分号/句号分隔的多个行为要求——抽取前 k 个作为聚焦子句
    parts = [x.strip() for x in re.split(r'[；;。]', crit) if x.strip()]
    if len(parts) <= k:
        return crit
    picked = rng.sample(parts, k)
    return '本轮聚焦以下 %d 项验收要求（其余不要求）：' % k + '；'.join(picked)


def load_slice_spec(path: str | Path) -> dict:
    try:
        return validate_slice_spec(json.loads(Path(path).read_text(encoding='utf-8')))
    except (OSError, ValueError) as exc:
        raise SystemExit('切片契约无效：%s' % exc) from exc


def sha256_text(text: str) -> str:
    normalized = text.replace('\\r\\n', '\\n').replace('\\r', '\\n')
    return hashlib.sha256(normalized.encode('utf-8')).hexdigest()


def task_statement(cand: dict, focus: str = '', slice_spec: dict | None = None) -> dict:
    """Build one frozen task contract shared by all five arms."""
    criterion = (cand.get('evaluation') or [{}])[0].get('success_criterion')
    d = {'title': cand['title'], 'problem': cand['problem'],
         'success_criterion': criterion,
         'artifact_paths': sorted(a['path'] for a in cand.get('artifacts') or [])}
    if slice_spec:
        slice_spec = validate_slice_spec(slice_spec)
        d['slice'] = dict(slice_spec)
        d['success_criterion'] = slice_spec['success_criterion']
        d['problem'] = slice_spec['problem']
        d['interface_contract'] = slice_spec.get('interface_contract', {})
        d['slice_manifest_sha256'] = hashlib.sha256(
            json.dumps(slice_spec, ensure_ascii=False, sort_keys=True).encode('utf-8')).hexdigest()
        if slice_spec.get('artifact_paths'):
            d['artifact_paths'] = sorted(slice_spec['artifact_paths'])
    elif focus:
        d['focus'] = focus
    return d


def arm_plan(arm: str, task: dict, result: dict, orientation: str,
             a_text: str, b_text: str) -> dict:
    """每臂的 plan dict。fusion 臂带机制；所有臂共用完全相同的切片验收契约。"""
    if arm == 'fusion':
        plan = dict(plan_context(result, orientation)['plan'])
        if task.get('slice'):
            # 2026-11-14（审计 P1-D 产品侧落地后对齐）：plan_context 现已原生携带
            # parent_summaries + parent_evidence（46 号文「+双方能力摘要」的产品实现），
            # 切片模式保留这两个键——fusion 臂材料 = 机制摘要 + 母包知识（摘要+逐字
            # 引文），与历史 derived_NE 批次（「唯一材料差异是 plan 内证据引文」）
            # 语义一致。2026-11-12 的手动注入已由原生实现取代。非 fusion 臂不注入
            # （泄漏守卫不变；模型臂材料形态仍是零材料/单包材料）。
            plan = {key: plan[key] for key in ('new_mechanism', 'workflow',
                                               'parent_summaries', 'parent_evidence')
                    if key in plan}
        plan.update(title=task['title'], problem=task['problem'],
                    success_criterion=task['success_criterion'],
                    artifact_paths=task['artifact_paths'])
        if task.get('slice'):
            plan['slice'] = task['slice']
            if task.get('interface_contract'):
                plan['interface_contract'] = task['interface_contract']
        return plan
    plan = {'title': task['title'], 'problem': task['problem'],
            'success_criterion': task['success_criterion'],
            'artifact_paths': task['artifact_paths']}
    if task.get('slice'):
        plan['slice'] = task['slice']
        if task.get('interface_contract'):
            plan['interface_contract'] = task['interface_contract']
        if task.get('slice_manifest_sha256'):
            plan['slice_manifest_sha256'] = task['slice_manifest_sha256']
    if task.get('focus'):
        plan['focus'] = task['focus']
    if arm == 'A_only':
        plan['materials'] = a_text
    elif arm == 'B_only':
        plan['materials'] = b_text
    elif arm == 'concatenation':
        plan['materials'] = ('===== 母包 A =====\n%s\n\n===== 母包 B =====\n%s' % (a_text, b_text))
    elif arm != 'model_only':
        raise ValueError(arm)
    for key in MECHANISM_KEYS:
        assert key not in plan, '泄漏守卫：%s 臂 plan 不允许出现 %s' % (arm, key)
    return plan


def grader_user_prompt(task: dict) -> str:
    scope = ('本轮只验收 slice.success_criterion；严格实现 interface_contract；'
             '不得要求或计分其他全量任务要求。'
             if task.get('slice') else '')
    return ('【判分器生成 · 任务语句】\n%s\n\n%s\n'
            '请写 grader.py：按 success_criterion 逐项检查 <package_dir> 里的包是否真的做到；'
            '每一项检查都要真实调用包内代码并核对行为，检查文件存在不算检查。'
            % (json.dumps(task, ensure_ascii=False, indent=1), scope))


def author_grader(task: dict, *, endpoint, model, api_key, retries: int = 2) -> str:
    """按任务语句生成判分器源码（哨兵传输 + 语法检查 + 定点重试）。"""
    wire = [{'role': 'system', 'content': GRADER_SYSTEM},
            {'role': 'user', 'content': grader_user_prompt(task)}]
    issues = ['尚未调用']
    for attempt in range(1 + retries):
        reply = chat_complete(wire, endpoint=endpoint, model=model, api_key=api_key,
                              timeout=TIMEOUT, max_tokens=MAX_TOKENS, thinking=THINKING,
                              json_mode=False)  # 哨兵裸文本传输：json_object 会把输出锁成 JSON，哨兵必丢
        if reply.get('truncated') or not reply.get('finish_reason'):
            issues = ['输出不完整']
        else:
            got_path, content, issue = parse_sentinel(unfence(reply['text']))
            if issue:
                issues = [issue]
            elif got_path != 'grader.py':
                issues = ['哨兵声明 %r，要求 grader.py' % got_path]
            else:
                issues = check_file('grader.py', content, {'grader.py'})
            if not issues:
                return content
        wire = [dict(wire[0]),
                {'role': 'user', 'content': wire[-1]['content']
                 + '\n\n【判分器未通过本地校验，必须逐条修复】\n'
                 + '\n'.join('  %d. %s' % (i + 1, x) for i, x in enumerate(issues[:5]))}]
    raise SystemExit('判分器 %d 次未通过语法检查：%s' % (1 + retries, issues[:2]))


def make_stub(paths: set, root: Path) -> Path:
    """空骨架包：产物路径一个不少、内容全空——可证伪性的「必败」对照物。"""
    if root.exists():
        raise SystemExit('拒绝：%s 已存在' % root)
    root.mkdir(parents=True)
    for path in sorted(paths):
        dest = root / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text('', encoding='utf-8')
    return root


def run_grader(pkg_dir: Path, grader_src: str, workdir: Path) -> dict:
    """`python grader.py <被测包目录>`；返回 {exit_code, checks, score, detail}。"""
    grader = workdir / 'grader.py'
    grader.write_text(grader_src, encoding='utf-8')
    try:
        proc = subprocess.run([sys.executable, str(grader), str(pkg_dir)],
                              capture_output=True, text=True, timeout=120,
                              encoding='utf-8', errors='replace', cwd=str(pkg_dir))
        checks = parse_selftest_checks(proc.stdout or '')
        total = len(checks)
        passed = sum(1 for c in checks if c['passed'])
        score = (passed / total) if total and proc.returncode == 0 else 0.0
        return {'exit_code': proc.returncode, 'checks': checks, 'score': round(score, 4),
                'detail': ((proc.stderr or '')[-400:] if proc.returncode else '')}
    except subprocess.TimeoutExpired:
        return {'exit_code': None, 'checks': [], 'score': 0.0, 'detail': 'grader 超时'}


def parent_symbol_whitelist(a_root: Path, b_root: Path) -> str:
    """机制3（SkillComposer 式约束生成）：从两父包源码 AST 提取顶层符号白名单。

    产物引用白名单外的符号 = 凭空捏造（Skill-Mix 判分器同理只认声明过的技能）。
    回喂时附此清单——模型把 API 对齐到父包真实存在的符号上。
    """
    import ast as _ast
    names = set()
    for root in (a_root, b_root):
        if not root.is_dir():
            continue
        for py in root.rglob('*.py'):
            try:
                tree = _ast.parse(py.read_text(encoding='utf-8', errors='replace'))
            except Exception:
                continue
            for node in tree.body:
                if isinstance(node, (_ast.FunctionDef, _ast.AsyncFunctionDef, _ast.ClassDef)):
                    names.add(node.name)
                elif isinstance(node, _ast.Assign):
                    for tgt in node.targets:
                        if isinstance(tgt, _ast.Name):
                            names.add(tgt.id)
    if not names:
        return ''
    return '父包顶层符号白名单（产物 import/引用应限于这些）：' + ', '.join(sorted(names)[:60])


def grader_contract_hints(grader_src: str) -> str:
    """从冻结的 grader.py 静态提取「判分器怎么用你的包」的接口契约（round-2h）。

    round-2g 修补不推进的第二个根因：失败项只说「No usable ledger API found」，
    判分器期望的模块名/类名/属性名一个字没传达——模型只能瞎猜接口。
    本函数静态提取这些期望；判分器本身不动（sha 不变，分数可比）。
    """
    lines = []
    mods = sorted(set(__import__('re').findall(r"['\"]([A-Za-z_][\w]*ledger[\w]*)\.py['\"]", grader_src))
                  | set(__import__('re').findall(r"['\"](qc_signal_ledger)['\"]", grader_src)))
    if mods:
        lines.append('判分器会 import 的模块文件名（去 .py）：' + ', '.join(sorted(set(mods))))
    classes = sorted(set(__import__('re').findall(r"for clsname in \[([^\]]+)\]", grader_src)))
    if classes:
        names = [c.strip().strip("'\"") for c in classes[0].split(',')]
        lines.append('判分器优先实例化的类名（提供其中之一最稳）：' + ', '.join(names))
    attrs = sorted(set(__import__('re').findall(r"for attr in \[([^\]]+)\]", grader_src)))
    if attrs:
        names = [a.strip().strip("'\"") for a in attrs[0].split(',')]
        lines.append('判分器读取结论的属性名：' + ', '.join(names))
    if 'dir(ledger)' in grader_src or 'dir(' in grader_src:
        lines.append('API 发现机制：判分器 import 账本模块后扫**顶层**可调用对象（dir()）——'
                     '对外能力必须做成模块顶层函数或类，不要藏在局部作用域。')
    return '\n'.join(lines)


def falsifiable(grader_src: str, paths: set, workdir: Path) -> dict:
    """可证伪性硬门槛：判分器对空骨架包必须 FAIL。"""
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        stub = make_stub(paths, Path(tmp) / 'stub')
        verdict = run_grader(stub, grader_src, Path(tmp))
        if verdict['exit_code'] in (0, None):
            return {'ok': False, 'verdict': verdict}
    return {'ok': True, 'verdict': verdict}


def executable_on_real_package(grader_src: str, workdir: Path,
                                real_pkg: Path | None = None,
                                input_json: Path | None = None) -> dict:
    """**可执行门槛**：判分器必须在一个真实可运行的包上**真的执行过 check**。

    为什么需要这一道（2026-10-20 接手时发现的真事故）：

    round-1 的判分器用 `importlib` 动态加载被测包，但**没把模块注册进
    `sys.modules`**。`@dataclass` 装饰器要取 `sys.modules.get(cls.__module__)`，
    拿不到就是 None → 判分器在**第一条 check 就崩**。而 `main` 把异常原样当
    失败原因打印，于是 5 条 check 全部输出同一个
    `'NoneType' object has no attribute '__dict__'`——**第 2~5 条根本没跑**。

    「可证伪性检查」抓不到它：空骨架包在第 1 行就崩，退出码也是 1，一样「可证伪」。
    **会拒 ≠ 会测。** round-1/2/2f 的判分器层读数因此全部作废。

    本门槛要求：判分器在一个**真实可运行**的包上跑，**至少有一条 check 真的
    执行过**（不是全部因异常失败）。若全部 check 都以同一条异常信息失败，
    判为「判分器自己崩了」，拒绝冻结。

    参照包由调用方给（`--real-pkg`）；没有参照包时本门槛**拒绝冻结**——
    没有参照就不能证明它会测。
    """
    if input_json:
        verdict = run_grader(input_json.parent, grader_src, workdir)
    elif real_pkg:
        verdict = run_grader(real_pkg, grader_src, workdir)
    else:
        return {'ok': False, 'reason': '没有提供真实可运行参照包（--real-pkg）或切片输入（--slice-input）——'
                                       '无法证明判分器「会测」而不是「只会崩」'}
    checks = verdict.get('checks') or []
    if not checks:
        return {'ok': False, 'reason': '判分器在真实包上没有任何输出（checks 为空）',
                'verdict': verdict}
    # 所有 check 都以同一条异常信息失败 = 判分器自己崩了（异常被当成失败原因打印）
    details = [(c.get('detail') or '').strip() for c in checks if not c.get('passed')]
    passed = [c for c in checks if c.get('passed')]
    if not passed and details and len(set(details)) == 1:
        return {'ok': False,
                'reason': '判分器在真实可运行包上**全部 check 以同一条异常失败**'
                          '（%s）——这是判分器自己崩了，不是包的行为不达标。'
                          % details[0][:120],
                'verdict': verdict}
    return {'ok': True, 'verdict': verdict, 'passed': len(passed),
            'total': len(checks)}


def run_once(arm: str, plan: dict, allowed: set, workroot: Path, *, key: str,
             fix_rounds: int = 0, grader_rounds: int = 0,
             a_root=None, b_root=None, relationship: str = '') -> dict:
    """一次生成 + （可选）修复回路 + selftest（参考列）+ 判分。

    fix_rounds>0 时与产品物化同款回路（materialize.repair_round）：selftest 失败 → 
    真实 traceback 回喂模型 → 定点修一个文件 → 重跑（2026-10-14 机主裁定选项 B；
    46 号文 round-2 重新登记口径，五臂统一深度）。

    grader_rounds>0 是**新增的第二档**（46 号文 round-2g）：判分器判分后把**失败项**
    回喂模型定点修 —— 补上「程序能跑但没做到验收要求」这一档的反馈信号。
    round-2f 读数：8/25 可运行却无一满足行为验收——那一档此前完全没有反馈。
    """
    t0 = time.time()
    record = {'arm': arm, 'when': time.strftime('%Y-%m-%d %H:%M:%S'), 'fix_rounds_used': 0,
              'grader_rounds_used': 0,
              'relationship': relationship or 'legacy_unclassified'}
    try:
        json_mode = os.environ.get('FLASHPOINT_JSON_MODE', '').strip().lower() in {'1', 'true', 'on'}
        files, diag = generate_files(plan, allowed, endpoint=ENDPOINT, model=MODEL,
                                     api_key=key, timeout=TIMEOUT,
                                     max_tokens=MAX_TOKENS, thinking=THINKING,
                                     connect_retries=CONNECT_RETRIES,
                                     json_mode=json_mode)
        record['calls'] = diag['calls']
        record['generation_diagnostics'] = diag.get('blocks', [])
        if not files:
            record.update(outcome='no_files', score=0.0, elapsed=round(time.time() - t0, 1))
            return record
        # 2026-11-14 修复（审计 P0-A）：generate_files 单文件重试耗尽后**静默跳过**
        # （materialize.py 只记 diag），run_once 此前只拦「零文件」——缺主产物的包
        # 带着 selftest.py 一路跑到判分器，outcome 恒为 graded，与产品链路
        # materialize_candidate 的 integrity 闸（缺文件 → materialize_verdict 判
        # failed）语义不一致。对齐产品口径：声明产物缺失 = incomplete（score 0，
        # 如实列缺失清单），不进入判分；仍属「生成质量差异如实计 0 分，不重试到过」
        # 的 46 号文纪律，只是把「graded 0」的假读数改成诚实的 incomplete。
        missing = sorted(a for a in allowed if a not in files)
        if missing:
            record.update(outcome='incomplete', score=0.0, missing=missing,
                          elapsed=round(time.time() - t0, 1))
            return record
        pkg = workroot / arm
        pkg.mkdir(parents=True, exist_ok=True)
        input_fixture = getattr(run_once, 'slice_input', None)
        if input_fixture and input_fixture.is_file():
            target = pkg / input_fixture.name
            target.write_bytes(input_fixture.read_bytes())
        for path, content in files.items():
            dest = pkg / path
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(content, encoding='utf-8')
        st = run_selftest(pkg, timeout=120) if 'selftest.py' in files else {'exit_code': None}
        # ── 第一档：跑不起来 → traceback 回喂 ──
        while (st.get('exit_code') not in (0, None) and fix_rounds > 0
               and 'selftest.py' in files):
            fix = repair_round(pkg, files, st, endpoint=ENDPOINT, model=MODEL,
                               api_key=key, timeout=TIMEOUT, max_tokens=MAX_TOKENS,
                               thinking=THINKING, retries=1,
                               connect_retries=CONNECT_RETRIES,
                               json_mode=json_mode)
            record['fix_rounds_used'] += 1
            record['calls'] += fix.get('calls', 0)
            record.setdefault('fix_patches', []).append(
                {'applied': any(p.get('applied') for p in fix.get('patches', [])),
                 'paths': [p.get('path') for p in fix.get('patches', []) if p.get('applied')]})
            fix_rounds -= 1
            st = run_selftest(pkg, timeout=120)
        record['selftest_exit'] = st.get('exit_code')
        grader = (workroot / 'grader.py').read_text(encoding='utf-8')
        verdict = run_grader(pkg, grader, workroot)
        # ── 第二档：判分器失败项回喂（round-2g 新增；round-2h 修回喂形状）──
        # 只在「判分器有明确失败项」时回喂；无失败项（满分）不浪费调用。
        # round-2h 修复①：repair_round 读的是 run['stdout_tail'/'stderr_tail']——
        # verdict 没有这两个键，round-2g 时模型实际收到「(无输出)」而非 FAIL 行。
        # 修复②：附判分器接口契约（grader_contract_hints，静态提取，判分器不动）。
        while grader_rounds > 0 and verdict.get('checks'):
            failed = failed_check_lines(verdict)
            if not failed:
                break
            hints = grader_contract_hints(grader)
            # round-3（机制2）：回喂附判分器接口契约——FAIL 行只说「没找到 API」，
            # 判分器期望的模块/类/属性名此前一个字没传达，模型只能瞎猜。
            # 机制3：附加父包符号白名单（产物引用限于父包真实存在的符号）。
            # independent C（2026-10-31）：不注入父包白名单——独立 C 不借用 A/B，
            # 父包符号只会诱导它去引用不属于自己血缘的 API。
            wl = ''
            if a_root and b_root and relationship != 'independent_new_skill':
                wl = parent_symbol_whitelist(a_root, b_root)
            guidance = hints + (('\n' + wl) if wl else '')
            verdict_as_run = {**verdict,
                              'extra_guidance': ('【判分器接口契约——把你的 API 对齐到这些期望】\n' + guidance
                                                 if guidance else None)}
            fix = repair_round(pkg, files, verdict_as_run, endpoint=ENDPOINT, model=MODEL,
                               api_key=key, timeout=TIMEOUT, max_tokens=MAX_TOKENS,
                               thinking=THINKING, retries=1,
                               connect_retries=CONNECT_RETRIES,
                               json_mode=json_mode)
            record['grader_rounds_used'] += 1
            record['calls'] += fix.get('calls', 0)
            record.setdefault('grader_patches', []).append(
                {'applied': any(p.get('applied') for p in fix.get('patches', [])),
                 'paths': [p.get('path') for p in fix.get('patches', []) if p.get('applied')],
                 'failed_before': failed[:8]})
            grader_rounds -= 1
            verdict = run_grader(pkg, grader, workroot)
        # round-3（机制2：Skill-Mix 两段式判分）：判分器给分后，第二模型独立核验
        # 失败项真实性——judge（判分器）与 verifier（核验模型）分离，防判分器单点误判。
        # 核验模型 = 同端点非判分器角色的独立调用（只问「这些失败是否真实」，不重判分）。
        cross_check = None
        if verdict['exit_code'] != 0:
            try:
                cc = chat_complete(
                    [{'role': 'system',
                      'content': ('You are a verification checker. A grader ran behavioral '
                                  'checks on a skill package and reported failures. Independently '
                                  'verify: for each claimed failure, is it REAL (the package '
                                  'genuinely lacks the behavior) or FALSE (the grader itself '
                                  'misused the package API)? Reply ONLY a JSON object '
                                  '{"verdicts": [{"name": "...", "real": true/false, "reason": "..."}]} '
                                  'covering every claimed failure.')},
                     {'role': 'user', 'content': json.dumps(
                         {'package_files': sorted(files.keys()),
                          'claimed_failures': failed_check_lines(verdict)[:10]},
                         ensure_ascii=False)}],
                    endpoint=endpoint, model=MODEL, api_key=key,
                    timeout=TIMEOUT, max_tokens=2048, thinking=THINKING,
                    json_mode=True, connect_retries=CONNECT_RETRIES)
                cross_check = {'text': (cc.get('text') or '')[:600],
                               'finish': cc.get('finish_reason')}
                record['calls'] += 1
            except Exception as exc:
                cross_check = {'error': str(exc)[:200]}
            record['cross_check'] = cross_check
        record.update(outcome='graded', score=verdict['score'],
                      grader_exit=verdict['exit_code'],
                      grader_detail=verdict['detail'][:300],
                      grader_failed=len(failed_check_lines(verdict)),
                      elapsed=round(time.time() - t0, 1))
    except Exception as exc:                                  # noqa: BLE001
        message = '%s: %s' % (type(exc).__name__, exc)
        record.update(outcome='error', score=0.0, detail=message[:500],
                      elapsed=round(time.time() - t0, 1))
    return record


def write_guard(records: list) -> str:
    if not records:
        return '没有任何采样结果'
    if all(r['outcome'] == 'error' and AUTH_HINT.search(r.get('detail') or '')
           for r in records):
        return '全部 %d 次都卡在鉴权上。这不是产品行为，留档保持原样。' % len(records)
    if any(r['outcome'] == 'error' and QUOTA_HINT.search(r.get('detail') or '')
           for r in records):
        return ('臂内出现配额/余额类失败（402/429）——本臂数据不完整，'
                '不写留档；充值或换模型后 --resume 续跑。')
    if records and all(r['outcome'] == 'error' for r in records):
        return ('全部 %d 次都是 error（配置/基础设施类）——不是实验数据，不写留档；'
                '修正配置后 --resume 续跑。' % len(records))
    return ''


def main() -> int:
    ap = argparse.ArgumentParser(description='五基线对照实验跑批器（46 号文）')
    ap.add_argument('--result', required=True, help='synthesize 全量结果 JSON')
    ap.add_argument('--orientation', default='C', choices=['A', 'B', 'C'])
    ap.add_argument('--pair', required=True, help='母包对，逗号分隔，如 libai,anti-cheat-scoring')
    ap.add_argument('--stage', type=int, default=0, choices=[0, 1])
    ap.add_argument('--n', type=int, default=5, help='每臂次数（stage 1）')
    ap.add_argument('--budget', type=int, default=30000, help='单包材料字符预算')
    ap.add_argument('--tag', default='', help='留档后缀，避免覆盖')
    ap.add_argument('--sample-k', type=int, default=0,
                    help='机制1（Skill-Mix 式随机组合采样）：从候选验收判据随机抽 k 项'
                         '组成聚焦子句，五臂共享同一采样（可比）。0=不采样（用全量判据）')
    ap.add_argument('--sample-seed', type=int, default=0,
                    help='采样种子（同 seed 同采样，保证五臂可比与复现）')
    ap.add_argument('--slice-spec', default='',
                    help='冻结切片契约 JSON；其 problem/success_criterion 替代全量任务判据')
    ap.add_argument('--grader-file', default='',
                    help='使用预先冻结的 grader.py，不调用模型生成判分器')
    ap.add_argument('--slice-input', default='',
                    help='切片任务输入样例 JSON；用于验证冻结 grader 能运行且可证伪')
    ap.add_argument('--connect-retries', type=int, default=0,
                    help='连接类(OSError合并类)单次挂死的窄域重试次数（HTTP状态错误不重）')
    ap.add_argument('--fix-rounds', type=int, default=0,
                    help='生成后统一修复回路段数（46号文round-2口径；产品物化同款，五臂同深）')
    ap.add_argument('--grader-rounds', type=int, default=0,
                    help='判分器失败项回喂轮数（46号文round-2g新增；第二档：跑得起来但没做到验收）')
    ap.add_argument('--real-pkg', default='',
                    help='真实可运行的参照包目录（可执行门槛用）：判分器必须在这里'
                         '真的执行过至少一条 check，否则拒绝冻结——「会拒」不等于「会测」')
    ap.add_argument('--ceiling-probe', type=int, default=0,
                    help='46号文阶段0天花板探针：先只跑 model_only ×N 次，'
                         '任一次 score>0（中位>0）即判定任务被天花板污染，'
                         '退出且不写五臂留档——省下整轮无效消耗（V2-③教训）。')
    ap.add_argument('--arms', default='',
                    help='只跑指定臂（逗号分隔，如 fusion,model_only）；默认五臂全跑。'
                         '48号文 V1 切片扩量只跑双臂时用。')
    ap.add_argument('--resume', action='store_true',
                    help='在已冻结的 stage 0 工作区上续跑（校验判分器 sha256 一致后跳过生成）；'
                         '判分器中途变动则拒绝——变了就该五臂全部重跑，不是续写')
    args = ap.parse_args()

    pair = tuple(x.strip() for x in args.pair.split(','))
    if len(pair) != 2:
        raise SystemExit('--pair 需要两个包名')
    slug = '--'.join(pair) + (('-' + args.tag) if args.tag else '')
    workroot = EVAL / slug
    if args.resume:
        # 续跑路径（46 号文冻结纪律）：复用 stage 0 冻结的判分器，不重新生成。
        frozen = workroot / 'grader.py'
        if not (frozen.is_file() and (workroot / 'grader.sha256').is_file()
                and (workroot / 'task.json').is_file()):
            raise SystemExit('拒绝：%s 不是可续跑的冻结工作区（缺 grader/sha/task）' % workroot)
        grader_src = frozen.read_text(encoding='utf-8')
        recorded = (workroot / 'grader.sha256').read_text(encoding='ascii').strip()
        if sha256_text(grader_src) != recorded:
            raise SystemExit('拒绝：冻结的判分器与 sha256 不符——判分器变了，五臂必须全部重跑')
        frozen_task = json.loads((workroot / 'task.json').read_text(encoding='utf-8'))
        if frozen_task.get('endpoint') != ENDPOINT or frozen_task.get('model') != MODEL:
            raise SystemExit('拒绝：续跑端点/模型与冻结配置不一致')
        frozen_grader_sha = frozen_task.get('grader_sha256')
        if frozen_grader_sha and frozen_grader_sha != recorded:
            raise SystemExit('拒绝：任务记录的判分器 SHA 与 grader.sha256 不一致')
        task = frozen_task['task']
        task_sha = hashlib.sha256(json.dumps(task, ensure_ascii=False, sort_keys=True).encode('utf-8')).hexdigest()
        recorded_task_sha = (workroot / 'task.sha256').read_text(encoding='ascii').strip() \
            if (workroot / 'task.sha256').is_file() else ''
        if recorded_task_sha and task_sha != recorded_task_sha:
            raise SystemExit('拒绝：冻结任务与 task.sha256 不符')
        if task.get('slice') and not recorded_task_sha:
            raise SystemExit('拒绝：切片冻结任务缺少 task.sha256')
        allowed = set(task['artifact_paths'])
        if not allowed:
            raise SystemExit('冻结任务没有产物清单，无法续跑')
        result = json.loads(Path(args.result).read_text(encoding='utf-8'))
        a_root, b_root = locate(pair[0]), locate(pair[1])
        a_text, _, _ = lean_text(a_root, args.budget)
        b_text, _, _ = lean_text(b_root, args.budget)
        key = load_key()
        print('续跑：复用冻结判分器（sha256 %s…），跳过生成与门槛。' % recorded[:12], flush=True)
        run_arms(workroot, task, result, args, allowed, a_text, b_text, pair, key, grader_sha=recorded)
        return 0
    if workroot.exists():
        raise SystemExit('拒绝：%s 已存在。换 --tag、--resume 续跑、或删掉旧工作区。' % workroot)
    workroot.mkdir(parents=True)

    result = json.loads(Path(args.result).read_text(encoding='utf-8'))
    cand = next((c for c in result['result']['candidates']
                 if c['orientation'] == args.orientation), None)
    if cand is None:
        raise SystemExit('该结果里没有 %s 向候选' % args.orientation)
    slice_spec = load_slice_spec(args.slice_spec) if args.slice_spec else None
    task = task_statement(cand, slice_spec=slice_spec)
    if args.sample_k > 0 and not slice_spec:
        focus = sample_focus(cand, k=args.sample_k,
                             seed=args.sample_seed or 0)
        task['focus'] = focus
        print('随机组合采样（k=%d, seed=%d）：%s' % (args.sample_k, args.sample_seed or 0, focus[:120]),
              flush=True)
    allowed = set(task['artifact_paths'])
    if not allowed:
        raise SystemExit('候选没有产物清单（artifacts），五臂无从对齐')

    a_root, b_root = locate(pair[0]), locate(pair[1])
    a_text, _, _ = lean_text(a_root, args.budget)
    b_text, _, _ = lean_text(b_root, args.budget)

    key = load_key()
    if args.grader_file:
        grader_src = Path(args.grader_file).read_text(encoding='utf-8')
        print('加载冻结判分器：%s' % args.grader_file, flush=True)
    else:
        print('判分器生成（任务语句 %d 字，产物 %d 个）…' % (len(json.dumps(task)), len(allowed)), flush=True)
        grader_src = author_grader(task, endpoint=ENDPOINT, model=MODEL, api_key=key)
    issues = check_file('grader.py', grader_src, {'grader.py'})
    if issues:
        raise SystemExit('判分器本地校验失败：%s' % issues[:3])
    gate = falsifiable(grader_src, allowed, workroot)
    if not gate['ok']:
        print('判分器对空骨架包未 FAIL（exit=%r）——不可证伪，换包对或重跑。'
              % gate['verdict']['exit_code'])
        return 1
    print('判分器过可证伪性门槛（对 stub exit=%s）。' % gate['verdict']['exit_code'], flush=True)
    # 可执行门槛：判分器必须在**真实可运行的包**上真的执行过 check。
    # 「会拒」不等于「会测」——round-1 的判分器只会崩，可证伪性检查却放行了它。
    real_pkg = Path(args.real_pkg).resolve() if args.real_pkg else None
    slice_input = Path(args.slice_input).resolve() if args.slice_input else None
    if slice_input and slice_input.is_file():
        fixture_dir = workroot / '_slice_fixture'
        fixture_dir.mkdir(parents=True, exist_ok=True)
        (fixture_dir / slice_input.name).write_bytes(slice_input.read_bytes())
        if real_pkg:
            for fixture in real_pkg.glob('*.py'):
                (fixture_dir / fixture.name).write_bytes(fixture.read_bytes())
        slice_input = fixture_dir / slice_input.name
    exe = executable_on_real_package(grader_src, workroot,
                                     real_pkg if not slice_input else None, slice_input)
    if not exe['ok']:
        print('判分器未过可执行门槛：%s' % exe['reason'])
        return 1
    print('判分器过可执行门槛（在真实可运行包上 %d/%d 条 check 真的执行过）。'
          % (exe.get('passed') or 0, exe.get('total') or 0), flush=True)
    (workroot / 'grader.py').write_text(grader_src, encoding='utf-8')
    grader_sha = sha256_text(grader_src)
    (workroot / 'grader.sha256').write_text(grader_sha + '\n', encoding='ascii')
    task_blob = json.dumps(task, ensure_ascii=False, sort_keys=True)
    task_sha = hashlib.sha256(task_blob.encode('utf-8')).hexdigest()
    (workroot / 'task.sha256').write_text(task_sha + '\n', encoding='ascii')
    (workroot / 'task.json').write_text(
        json.dumps({'pair': list(pair), 'orientation': args.orientation, 'task': task,
                    'task_sha256': task_sha, 'grader_sha256': grader_sha,
                    'endpoint': ENDPOINT, 'model': MODEL,
                    'grader_source': str(Path(args.grader_file).resolve()) if args.grader_file else 'model',
                    'stage': args.stage,
                    'falsifiable_stub_exit': gate['verdict']['exit_code']},
                   ensure_ascii=False, indent=2), encoding='utf-8')
    if args.stage == 0:
        print('stage 0 完成：%s' % workroot)
        return 0

    a_root, b_root = locate(pair[0]), locate(pair[1])
    # 46号文阶段0天花板探针（V2-③教训：75 次消耗浪费在可被裸模型常识猜中的任务上）
    if getattr(args, 'ceiling_probe', 0) > 0:
        cand = next(c for c in result['result']['candidates']
                    if c['orientation'] == args.orientation)
        probe_plan = arm_plan('model_only', task, result, args.orientation, a_text, b_text)
        probe_scores = []
        for k in range(1, args.ceiling_probe + 1):
            rec = run_once('model_only', probe_plan, allowed, workroot, key=key)
            rec['round'] = k
            probe_scores.append(rec.get('score') or 0.0)
            print('  [天花板探针] 第%02d 次：%-9s score=%s %.0fs'
                  % (k, rec['outcome'], rec.get('score'), rec.get('elapsed') or 0), flush=True)
        (workroot / 'ceiling_probe.json').write_text(json.dumps(
            {'n': args.ceiling_probe, 'scores': probe_scores,
             'polluted': sorted(probe_scores)[len(probe_scores) // 2] > 0,
             'rule': '46号文阶段0：model_only 中位 > 0 即任务被天花板污染，整轮作废重选任务'},
            ensure_ascii=False, indent=2), encoding='utf-8')
        if sorted(probe_scores)[len(probe_scores) // 2] > 0:
            print('拒绝：model_only 中位 score > 0 —— 任务被天花板污染，'
                  '按 46 号文阶段 0 作废；换任务或收紧判分期望，五臂未消耗。', flush=True)
            return 1
    run_arms(workroot, task, result, args, allowed, a_text, b_text, pair, key,
             grader_sha=hashlib.sha256(grader_src.encode('utf-8')).hexdigest(),
             a_root=a_root, b_root=b_root)
    return 0


def run_arms(workroot, task, result, args, allowed, a_text, b_text, pair, key, grader_sha,
             a_root=None, b_root=None):
    """stage 1 主循环：五臂 × n，逐次留档；fresh 与 --resume 共用（判分器已冻结）。"""
    run_once.slice_input = Path(args.slice_input).resolve() if getattr(args, 'slice_input', '') else None
    chosen = [a.strip() for a in args.arms.split(',') if a.strip()] if getattr(args, 'arms', '') else list(ARMS)
    for arm in chosen:
        if arm not in ARMS:
            raise SystemExit('未知臂：%r（合法：%s）' % (arm, ','.join(ARMS)))
    # 2026-10-31：候选的来源关系只看 frozen result，不重猜——
    # independent C 的五臂记录与回喂都按此门控（白名单不注入）。
    cand = next(c for c in result['result']['candidates']
                if c['orientation'] == args.orientation)
    relationship = cand.get('relationship') or ''
    for arm in chosen:
        if (workroot / ('%s.json' % arm)).is_file():
            print('  %-14s 已有留档，跳过（--resume 断点续跑）' % arm, flush=True)
            continue
        plan = arm_plan(arm, task, result, args.orientation, a_text, b_text)
        records = []
        for n in range(1, args.n + 1):
            rec = run_once(arm, plan, allowed, workroot, key=key,
                           fix_rounds=args.fix_rounds,
                           grader_rounds=getattr(args, 'grader_rounds', 0),
                           a_root=a_root, b_root=b_root, relationship=relationship)
            rec['round'] = n
            records.append(rec)
            print('  %-14s 第%02d 次：%-9s score=%s %.0fs%s'
                  % (arm, n, rec['outcome'], rec.get('score'), rec.get('elapsed') or 0,
                     (' | ' + str(rec.get('detail'))[:120]) if rec.get('outcome') == 'error' else ''),
                  flush=True)
        reason = write_guard(records)
        if reason:
            print('留档不写（%s）：%s' % (arm, reason))
            raise SystemExit(1)
        (workroot / ('%s.json' % arm)).write_text(json.dumps(
            {'when': time.strftime('%Y-%m-%d %H:%M'), 'arm': arm, 'pair': list(pair),
             'orientation': args.orientation, 'n': args.n,
             'grader_sha256': grader_sha,
             'records': records}, ensure_ascii=False, indent=2), encoding='utf-8')
    print('stage 1 完成：%s' % workroot)


if __name__ == '__main__':
    raise SystemExit(main())
