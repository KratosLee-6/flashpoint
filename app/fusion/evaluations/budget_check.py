"""max_tokens 够不够：量一份「最小合规结果」有多大（2026-09-30）。

起因：真实本机模型跑 `run` 时 `finish_reason` 不是 stop，即输出被长度上限截断。
如果一份**最小**的合规结果就已经接近/超过上限，那不是模型弱，是产品给的空间不够——
用任何本机模型的人都会被截断。`max_tokens` 也是「补足」第二轮的上限，同样要够。

    python app/fusion/evaluations/budget_check.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from app.fusion.contract import RESULT_SCHEMA  # noqa: E402,F401  (确保 schema 可导入)
from app.fusion.test_fusion import proposed      # noqa: E402
from app.fusion.test_capability import LAW, REPAIR  # noqa: E402

# 经验换算：中英混排 JSON 对 OpenAI 兼容端点大约 1 token ≈ 2.2 个字符。
# 取两个极端系数，宁可高估所需 token，也不要低估。
CHARS_PER_TOKEN = {'保守(最少 token)': 3.0, '中性': 2.2, '激进(最多 token)': 1.5}


def main() -> int:
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        a, b = root / 'a', root / 'b'
        a.mkdir()
        b.mkdir()
        (a / 'SKILL.md').write_text(LAW, encoding='utf-8', newline='')
        (b / 'SKILL.md').write_text(REPAIR, encoding='utf-8', newline='')
        from app.fusion.engine import prepare

        packet = prepare(a, b, '把合同审查的收敛方法用到汽车维修上')
        minimal = json.dumps(proposed(packet), ensure_ascii=False, separators=(',', ':'))

    print(f'最小合规结果（3 个候选 + 双方画像 + 全部必填字段）：{len(minimal):,} 字符\n')

    # 补足轮返回的是另一个形状，体积小得多，必须单独量——拿 run 的结果去比补足的
    # 上限是错的口径，两者不能互相比。
    gaps = ['引用规则未定义', '缺少目标域的样例数据']
    fill_payload = json.dumps({
        'target_title': '风险清单生成器',
        'addressed': [{'gap': g, 'resolution': '沿用贡献方已验证的做法',
                       'evidence': [{'parent': 'A', 'path': 'SKILL.md', 'sha256': 'a' * 64,
                                     'start_line': 1, 'end_line': 1, 'quote': '必须逐条标注依据条款'}]}
                      for g in gaps],
        'still_missing': [],
        'disposition': 'usable',
        'revised': {'new_mechanism': '为每条结论生成可回查的引用指针，并记录复检结果',
                    'workflow': ['收集证据', '生成引用指针', '复检'],
                    'artifacts': [{'path': 'scripts/ref.py', 'purpose': '生成引用指针'}],
                    'retention': {'keep': ['逐条标注依据的做法'], 'discard': ['原域题库'],
                                  'reason': '全量合并会稀释双方'}},
    }, ensure_ascii=False, separators=(',', ':'))

    print('换算成 token（不同端点分词不同，给三个口径）：')
    for label, ratio in CHARS_PER_TOKEN.items():
        print(f'  {label:<16} run {len(minimal) / ratio:>7,.0f} · 补足 {len(fill_payload) / ratio:>7,.0f}')
    print(f'\nrun 的 max_tokens   = 8192')
    print(f'补足的 max_tokens  = 4096')
    print(f'\n补足返回体（2 个缺口）  = {len(fill_payload):,} 字符')
    print('\n结论（run 结果 vs 8192 / 补足结果 vs 4096，最激进口径 1.5 字符/token）：')
    worst = 1.5
    for label, text, cap in (('run ', minimal, 8192), ('补足', fill_payload, 4096)):
        need = len(text) / worst
        headroom = cap - need
        print(f'  {label}: 最坏估算 {need:,.0f} token / 上限 {cap} → '
              f'{"够" if need <= cap else "不够"}（余量 {headroom:,.0f}）')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
