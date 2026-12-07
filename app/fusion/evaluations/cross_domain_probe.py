"""验证一个结构性问题：当前方向算法在「跨域、零信号重叠」的一对上会输出什么。

机主的核心价值主张是「抽奖式碰撞」——两个 Skill 未必同域，甚至可能毫无共同词汇，
碰撞出新东西。本文件用真实函数跑这个场景，结论不靠推理，靠输出。

    python app/fusion/evaluations/cross_domain_probe.py
"""
from __future__ import annotations
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from app.fusion.directions import POLICY, directions  # noqa: E402
from app.fusion.capability import bridge, extract  # noqa: E402


def _source(text, name='SKILL.md'):
    import hashlib
    return {
        'label': name,
        'sha256': hashlib.sha256(text.encode()).hexdigest(),
        'files': [{'path': name, 'status': 'text', 'text': text,
                   'sha256': hashlib.sha256(text.encode()).hexdigest()}],
        'references': [],
    }


def probe(a_text, b_text, goal, label):
    packages = {'A': _source(a_text, 'SKILL.md'), 'B': _source(b_text, 'SKILL.md')}
    out = directions(packages, goal, {'A': [], 'B': []})
    signals = {p: sorted(out['observations'][p]['signals']) for p in 'AB'}
    print(f'--- {label}')
    print('  A 命中信号:', signals['A'] or '（无）')
    print('  B 命中信号:', signals['B'] or '（无）')
    print('  共同信号  :', sorted(set(signals['A']) & set(signals['B'])) or '（无）')
    print('  [旧层] 状态:', out['status'])
    print('  [旧层] 产出:', [f"{d['rule_id']}/{d['receiver']}" for d in out['suggestions']] or '（空）')
    print('  [旧层] 被滤掉:', len(out['filtered']), '条，原因：',
          out['filtered'][0]['reason'] if out['filtered'] else '-')

    cap_a, cap_b = extract('A', packages['A']), extract('B', packages['B'])
    result = bridge(cap_a, cap_b)
    print('  [新层] A 结构轴:', '、'.join(cap_a['profile']['has']) or '（无）')
    print('  [新层] B 结构轴:', '、'.join(cap_b['profile']['has']) or '（无）')
    print('  [新层] 共同轴  :', '、'.join(result['shared_axes']) or '（无）')
    print('  [新层] 状态    :', result['status'], f"（共同轴 {result['shared_axis_count']}，"
          f"落点 {result['surface_count']}，重叠度 {result['structural_overlap']}）")
    for line in result['surfaces']:
        print('     ·', line)
    return out, result


def probe_real(a_dir, b_dir, goal, label):
    """用仓库里真实的 Skill 包跑同一套对比——合成样例证明力不够。"""
    from app.fusion.engine import prepare
    from app.fusion.engine import selected_packages  # noqa: F401  (由 engine 导出)
    packet = prepare(Path(a_dir), Path(b_dir), goal)
    packages = selected_packages(packet)
    gaps = {'A': [], 'B': []}
    old = directions(packages, goal, gaps)
    new = bridge(extract('A', packages['A']), extract('B', packages['B']))
    print(f'--- 真实包：{label}')
    print('  A:', Path(a_dir).name, '| B:', Path(b_dir).name)
    print('  [旧层] 状态:', old['status'],
          '| 产出:', [f"{d['rule_id']}/{d['receiver']}" for d in old['suggestions']] or '（空）',
          f"| 被滤掉 {len(old['filtered'])} 条")
    print('  [新层] A 结构轴:', '、'.join(extract('A', packages['A'])['profile']['has']) or '（无）')
    print('  [新层] B 结构轴:', '、'.join(extract('B', packages['B'])['profile']['has']) or '（无）')
    print('  [新层] 共同轴  :', '、'.join(new['shared_axes']) or '（无）')
    print('  [新层] 状态    :', new['status'],
          f"（共同轴 {new['shared_axis_count']}，落点 {new['surface_count']}，重叠度 {new['structural_overlap']}）")
    for line in new['surfaces']:
        print('     ·', line)
    return old, new


def main() -> int:
    print('当前方向算法可见的信号词只有这些：')
    print(' ', ', '.join(sorted(POLICY['signals'])))
    print(' 规则只有：', ', '.join(r['id'] for r in POLICY['rules']))
    print()

    probe('# Domain knowledge\nPractice and retest exercises.\n',
          '# Teaching methods\nFeedback and diagram generation.\n',
          'Explain concepts using visual feedback',
          '同域/同信号重叠（算法设计时的预设场景）')

    probe('# 合同审查要点\n1. 识别关键条款并标注效力层级\n2. 评估风险等级\n3. 出具风险清单\n'
          '交付物：风险审查报告。\n必须逐条标注依据条款；不负责代写合同。\n',
          '# 汽车故障诊断\n1. 确认异响位置与工况\n2. 列出可能原因\n3. 按序验证并排除\n'
          '如果验证不通过，则回到第 2 步重新假设。\n校验：复检确认故障消失后交付维修建议。\n',
          '把合同审查的收敛方法用到汽车维修上',
          '跨域：合同审查 × 汽车维修（机主描述的「抽奖」场景）')

    probe('# 举证责任分配\n证据链完整性审查。\n',
          '# 课堂讲授设计\n1. 拆解知识点\n2. 设计分层练习\n如果学生卡住，改用讲解路径。\n'
          '必须给出可观察的达标标准；不支持一对一辅导。\n',
          '把举证审查的方法用到教学评价上',
          '跨域：举证审查 × 教学设计')

    root = Path(__file__).resolve().parents[3]
    real = [p for p in (root / 'skillhub-skill').iterdir() if p.is_dir() and (p / 'SKILL.md').exists()]
    if len(real) >= 2:
        # 挑两个子领域最不相干的：静态扫描 vs 设备密钥证明
        by_name = {p.name: p for p in real}
        a = by_name.get('ast-static-scan-arch') or real[0]
        b = by_name.get('device-key-attestation') or real[1]
        probe_real(a, b, '把静态分析里的证据链方法用到设备密钥证明上',
                   '仓库真实包，零共同领域')
    else:
        print('--- 真实包：跳过（skillhub-skill 下不足两个包）')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
