"""独立 C 小切片单臂 smoke（2026-10-31 首跑；2026-11-01 起参数化，任意独立切片共用）。

    FLASHPOINT_ENDPOINT=https://api.deepseek.com/v1/chat/completions \
    FLASHPOINT_MODEL=deepseek-v4-pro FLASHPOINT_KEY_FILE=%LOCALAPPDATA%\\flashpoint\\api-key-deepseek \
    FLASHPOINT_JSON_MODE=1 FLASHPOINT_MAX_TOKENS=32768 \
    python app/fusion/evaluations/five-arm/independent-c-smoke.py --tag v4pro-20261031
    python app/fusion/evaluations/five-arm/independent-c-smoke.py --tag v4pro-gate-20261101 \
        --spec slice-version-gate-spec.json --input slice-version-gate-input.json \
        --grader slice-version-gate-grader.py --reference version-gate-reference \
        --allowed version_gate.py

与 signal-route 切片 smoke 的区别：

- 切片是完全独立域任务（booking-merge-window-v1 / version-gate-v1 …），与
  libai/anti-cheat-scoring 两父包零关联——独立 C 不借用 A/B，manifest 不带
  parent_evidence、symbol_whitelist 为空、plan 不含任何父包材料；
- 仍然故意把两父包根目录传给 `run_once`（a_root/b_root）——验证
  2026-10-31 的 relationship 门控：独立 C 即便父包根存在，修复回喂也
  不注入父包符号白名单；
- 判分器本地冻结，先过两道离线门槛（空骨架包必须 FAIL；参考实现必须
  全 PASS）再花模型调用。

零密钥打印、零父包正文进 prompt、留档不含 key。
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tools'))

import five_arm                                        # noqa: E402
from app.fusion.slices import run_slice_grader, slice_manifest, validate_slice_spec  # noqa: E402

SPEC = HERE / 'slice-independent-c-spec.json'
INPUT = HERE / 'slice-independent-c-input.json'
GRADER = HERE / 'slice-independent-c-grader.py'
REFERENCE = HERE / 'independent-c-reference'
ARM = 'independent_C'
ALLOWED = {'booking_merge.py'}


def build_plan(spec: dict, manifest: dict, *, arm: str) -> dict:
    """model_only 式最小 plan（无父包正文）+ 冻结切片契约。泄漏守卫照用。

    derived_NE 臂额外注入 manifest 里的父包证据引文与静态符号白名单——
    这是派生切片与 model_only 的**唯一材料差异**（区分度来源）。
    """
    plan = {'title': '切片 %s（%s 臂）' % (spec['id'], arm),
            'problem': spec['problem'],
            'success_criterion': spec['success_criterion'],
            'artifact_paths': sorted(spec['artifact_paths']),
            'slice': spec,
            'interface_contract': spec.get('interface_contract', {}),
            'slice_manifest_sha256': manifest['manifest_sha256']}
    if arm == 'derived_NE':
        plan['relationship'] = 'novel_extension'
        plan['parent_evidence'] = manifest['parent_evidence']
        plan['symbol_whitelist'] = manifest['symbol_whitelist']
    for key in five_arm.MECHANISM_KEYS:
        assert key not in plan, '泄漏守卫：%s plan 不允许出现 %s' % (arm, key)
    return plan


def main() -> int:
    sys.stdout.reconfigure(encoding='utf-8')
    ap = argparse.ArgumentParser(description='独立 C 小切片单臂 smoke（参数化切片资产）')
    ap.add_argument('--tag', required=True, help='留档后缀，如 v4pro-20261031')
    ap.add_argument('--spec', default=str(SPEC), help='冻结切片契约 JSON')
    ap.add_argument('--input', default=str(INPUT), help='固定输入夹具 JSON')
    ap.add_argument('--grader', default=str(GRADER), help='本地冻结判分器 .py')
    ap.add_argument('--reference', default=str(REFERENCE), help='真实可运行参考实现目录')
    ap.add_argument('--allowed', default='booking_merge.py',
                    help='产物文件名（逗号分隔；与 spec.artifact_paths 一致）')
    ap.add_argument('--arm', default='independent_C',
                    choices=['independent_C', 'model_only', 'derived_NE'],
                    help='留档臂名：independent_C=独立切片（无父包材料）；'
                         'model_only=同一任务无证据引文（legacy 口径）；'
                         'derived_NE=novel_extension 派生切片（plan 注入父包证据引文与符号白名单）')
    ap.add_argument('--evidence', default='',
                    help='派生臂专用：父包证据 JSON（含 parent_evidence）；'
                         '符号白名单由 runner 对父包根静态 AST 现算')
    ap.add_argument('--parent-a', default='libai', help='父包 A 名（locate 可达）')
    ap.add_argument('--parent-b', default='anti-cheat-scoring', help='父包 B 名（规则/证据来源包）')
    args = ap.parse_args()

    def _asset(value):
        path = Path(value)
        return path if path.is_absolute() else HERE / path

    spec_path, input_path = _asset(args.spec), _asset(args.input)
    grader_path, reference = _asset(args.grader), _asset(args.reference)
    allowed = {x.strip() for x in args.allowed.split(',') if x.strip()}
    if not os_env_ready():
        return 1
    workroot = HERE / ('slice-smoke-%s' % args.tag)
    arm = args.arm
    relationship = {'independent_C': 'independent_new_skill',
                    'model_only': '',
                    'derived_NE': 'novel_extension'}[arm]
    if workroot.exists():
        print('拒绝：%s 已存在。换 --tag。' % workroot)
        return 1

    spec = validate_slice_spec(json.loads(spec_path.read_text(encoding='utf-8')))
    if set(spec['artifact_paths']) != allowed:
        print('拒绝：--allowed %s 与 spec.artifact_paths %s 不一致'
              % (sorted(allowed), sorted(spec['artifact_paths'])))
        return 1
    parent_evidence, symbols = [], []
    if arm == 'derived_NE':
        if not args.evidence:
            print('拒绝：derived_NE 臂需要 --evidence（父包证据 JSON）')
            return 1
        evidence_path = _asset(args.evidence)
        parent_evidence = json.loads(evidence_path.read_text(encoding='utf-8'))['parent_evidence']
        if not parent_evidence:
            print('拒绝：派生证据为空——宁可拒绝，不把派生伪装成独立')
            return 1
        b_root_probe = five_arm.locate(args.parent_b)
        symbols = five_arm.slice_symbols(b_root_probe)
    manifest = slice_manifest(spec, parent_evidence=parent_evidence or None,
                              symbols=symbols or None,
                              fixture_names=[input_path.name])
    if arm == 'independent_C':
        assert manifest['parent_evidence'] == [] and manifest['symbol_whitelist'] == [], \
            '独立 C manifest 不得携带父包证据或符号白名单'
    if arm == 'derived_NE':
        assert manifest['parent_evidence'], '派生臂 manifest 必须携带父包证据'
    grader_src = grader_path.read_text(encoding='utf-8')

    # ── 离线门槛 1：可证伪性（空骨架包必须 FAIL）────────────────────────
    gate = five_arm.falsifiable(grader_src, allowed, workroot)
    if not gate['ok']:
        print('判分器对空骨架包未 FAIL（exit=%r）——不可证伪，终止。'
              % gate['verdict']['exit_code'])
        return 1
    print('判分器过可证伪性门槛（对 stub exit=%s）。' % gate['verdict']['exit_code'], flush=True)
    # ── 离线门槛 2：可执行性（参考实现必须全 PASS）──────────────────────
    ref = run_slice_grader(reference, grader_src, manifest)
    if ref['status'] != 'behavior_passed':
        print('参考实现未过判分器：%s %s' % (ref['status'], ref.get('detail', '')[:200]))
        return 1
    print('判分器过可执行门槛（参考实现 %s/%s 条 check 全过）。'
          % (len(ref['checks']), len(ref['checks'])), flush=True)

    workroot.mkdir(parents=True)
    (workroot / 'grader.py').write_text(grader_src, encoding='utf-8')
    (workroot / 'grader.sha256').write_text(
        five_arm.sha256_text(grader_src) + '\n', encoding='ascii')
    (workroot / 'manifest.json').write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    (workroot / 'task.json').write_text(json.dumps({
        'when': time.strftime('%Y-%m-%d %H:%M:%S'),
        'arm': arm, 'relationship': relationship or 'legacy_unclassified',
        'slice_id': spec['id'], 'endpoint': five_arm.ENDPOINT, 'model': five_arm.MODEL,
        'max_tokens': five_arm.MAX_TOKENS, 'json_mode': True,
        'grader_sha256': five_arm.sha256_text(grader_src),
        'manifest_sha256': manifest['manifest_sha256'],
        'parent_evidence_count': len(manifest['parent_evidence']),
        'parent_pair': [args.parent_a, args.parent_b],
        'parent_roots_passed': True,
        'note': 'a_root/b_root 传入真实父包根；derived_NE 的唯一材料差异是 plan 内证据引文',
    }, ensure_ascii=False, indent=2), encoding='utf-8')

    plan = build_plan(spec, manifest, arm=arm)
    five_arm.run_once.slice_input = input_path.resolve()
    a_root, b_root = five_arm.locate(args.parent_a), five_arm.locate(args.parent_b)
    key = five_arm.load_key()
    if not key:
        print('缺少密钥：检查 FLASHPOINT_API_KEY / FLASHPOINT_KEY_FILE')
        return 1

    print('%s 单臂开始：%s @ %s（evidence=%d symbols=%d）…'
          % (arm, five_arm.MODEL, five_arm.ENDPOINT,
             len(manifest['parent_evidence']), len(manifest['symbol_whitelist'])), flush=True)
    t0 = time.time()
    rec = five_arm.run_once(arm, plan, allowed, workroot, key=key,
                            fix_rounds=1, grader_rounds=1,
                            a_root=a_root, b_root=b_root,
                            relationship=relationship)
    rec['wall_elapsed'] = round(time.time() - t0, 1)
    (workroot / ('%s.json' % arm)).write_text(
        json.dumps(rec, ensure_ascii=False, indent=2), encoding='utf-8')
    print('结果：outcome=%s score=%s elapsed=%ss calls=%s relationship=%s '
          'grader_rounds=%s fix_rounds=%s'
          % (rec.get('outcome'), rec.get('score'), rec.get('wall_elapsed'),
             rec.get('calls'), rec.get('relationship'),
             rec.get('grader_rounds_used'), rec.get('fix_rounds_used')), flush=True)
    return 0 if rec.get('outcome') == 'graded' else 1


def os_env_ready() -> bool:
    if not five_arm.MODEL or five_arm.MODEL == 'glm-4.5-air':
        print('拒绝：FLASHPOINT_MODEL 未设置（默认 glm-4.5-air 不是本实验对象）')
        return False
    import os
    if os.environ.get('FLASHPOINT_JSON_MODE', '').lower() not in {'1', 'true', 'on'}:
        print('提示：建议 FLASHPOINT_JSON_MODE=1（DeepSeek json_object 承载已实测）')
    return True


if __name__ == '__main__':
    raise SystemExit(main())
