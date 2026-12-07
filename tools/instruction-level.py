"""优先级 0：双口径测量——`accepted`（合取）之外，补一个**逐项**可靠性。

    python tools/instruction-level.py [--stem deep-cb]

## 要回答的唯一问题

方案 `28-合取结构改造方案.md` 的全部前提是「每项可靠性约 98%」——
**而那个 98% 是我从 0/16 反推的估值，不是实测。**

按 65 项合取公式：
    每项 99% → 52%     每项 98% → 26.9%     每项 95% → 3.6%
如果实测每项其实在 99%+，那么 65 项合取是 **52%～72%**，
**整套编排改造的前提就不成立**——问题不在合取结构，而在别处。
这是一个能推翻方案前提的测量。

## 测法：复用产品自己的判据，不另写检查器

每一轮：
  1. 调产品自己的 `validate_result`
  2. 它报错并点名一条路径 → 记为「不合格项」，**把那一项从副本里删掉**
  3. 重跑，直到通过

于是「点名的路径数」= 这一份输出**被产品自己的判据认定不合格的项数**。

⚠️ **口径说明（必须一起读）**：
- 这是**上界**。有些项因为更早的项失败而**没被点名到**——
  删掉前面的失败项后，后面的才暴露出来。所以真实不合格项数 ≥ 我们数到的。
- 我们数到的是**产品判据点名的路径**，不是「模型写错的字段」——
  两者不完全等价（例如「缺 reason」既可能是模型没写，也可能是形状不对）。
- 逐项**通过率 = (65 − 被点名项数) / 65**，是**乐观下界**。

所以真实每项可靠性落在 [这个下界, 反推值] 之间。这个区间够不够窄，
直接决定方案 §三～§五 该不该做。
"""
from __future__ import annotations

import argparse
import copy
import json
import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tools'))

from _key import load_key                                    # noqa: E402
from app.fusion.completeness import classify                # noqa: E402
from app.fusion.contract import validate_result             # noqa: E402
from app.fusion.engine import (inspect_packages, skeleton, _reanchor,   # noqa: E402
                               _text_files)
from app.fusion.json_repair import parse_lenient             # noqa: E402
from app.fusion.packages import FusionError                 # noqa: E402
from app.fusion.skeleton import assemble, fill_evidence_hashes   # noqa: E402

EVAL = ROOT / 'app' / 'fusion' / 'evaluations'
PAIR = ('ast-static-scan-arch', 'device-key-attestation')
GOAL = '把静态分析里的证据链方法用到设备密钥证明上'
TOTAL = 65          # requirement-arithmetic.py 数出来的合取项数

#: 从报错里抠出被判不合格的路径。**容错**——文案有多种形态，
#: 抠不出来就退回「(路径未知)」，不猜。
PATH_PAT = re.compile(
    r'(?:at |（)?(result\.)?'
    r'([A-Za-z_][\w]*)(?:\[\d+\])?(?:\.[A-Za-z_][\w]*|\[\d+\])*'
    r'(?:\[[A-Za-z_][\w]*\])*'
    r'(?:\s+is not an array)?')


def parse_path(message: str) -> str:
    m = re.search(r'result((?:\.[A-Za-z_][\w]*|\[\d+\])*)', message)
    if m:
        return m.group(1) or '(顶层)'
    m = re.search(r'([A-Za-z_][\w]*(?:\[\d+\])?(?:\.[A-Za-z_][\w]*)*)'
                 r'\s+is not an array', message)
    if m:
        return m.group(1)
    m = re.search(r'返回 (\d+) (\w+) 但', message)
    if m:
        return m.group(2)
    return '(路径未知)'


def drop(obj, path: str) -> bool:
    """按路径删掉一项。返回是否真的删了。"""
    parts = [p for p in re.split(r'\.|\[|\]', path) if p]
    if not parts or parts == ['root']:
        return False
    cur = obj
    for i, p in enumerate(parts):
        last = (i == len(parts) - 1)
        if isinstance(cur, list):
            if not p.isdigit() or int(p) >= len(cur):
                return False
            if last:
                cur.pop(int(p))
                return True
            cur = cur[int(p)]
        elif isinstance(cur, dict):
            if p not in cur:
                return False
            if last:
                del cur[p]
                return True
            cur = cur[p]
        else:
            return False
    return False


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--stem', default='deep-cb')
    args = ap.parse_args()

    files = sorted(EVAL.glob(args.stem + '-r*.full.txt'))
    if not files:
        print('找不到 %s-r*.full.txt' % args.stem)
        return 1

    packet = inspect_packages(ROOT / 'skillhub-skill' / PAIR[0],
                              ROOT / 'skillhub-skill' / PAIR[1], goal=GOAL)
    pre = skeleton(packet)

    rows = []
    for p in files:
        text = p.read_text(encoding='utf-8')
        if classify(text, pre).verdict != 'complete':
            continue                      # 这份连合同形状都不全，不参与逐项统计
        rec = {'file': p.name}
        try:
            parsed, _ch = parse_lenient(text)
            assembled, _asm = assemble(skeleton(packet), parsed)
            _reanchor(assembled, packet)
            fill_evidence_hashes(assembled, _text_files(packet))
        except Exception as exc:
            rec.update(outcome='assemble_failed', detail=str(exc)[:160])
            rows.append(rec)
            continue

        probe = copy.deepcopy(assembled)
        failed = []
        unknown = 0
        for _ in range(200):             # 最多剥 200 层，防死循环
            try:
                validate_result(probe, packet)
                break
            except FusionError as exc:
                path = parse_path(str(exc))
                if path == '(路径未知)':
                    # ⚠️ **抠不出路径 ≠ 没有不合格项。**
                    # 第一版在这里直接把 failed 留空，于是报出「65/65 全过」——
                    # 而实际上 validate_result 正抛着「Model omitted a
                    # user-audited source gap」。**这是一次假的全绿。**
                    # 抠不出路径本身就是一条不合格项，计入。
                    unknown += 1
                    failed.append('(报错未指名路径) %s' % str(exc)[:60])
                    break
                if not drop(probe, path):
                    unknown += 1
                    failed.append('(删不掉，路径解析可疑) %s → %s'
                                  % (path, str(exc)[:50]))
                    break
                failed.append(path)
        n_fail = len(failed)
        rec.update(outcome='measured',
                   failed_paths=n_fail,
                   passed=TOTAL - n_fail,
                   per_item=(TOTAL - n_fail) / TOTAL,
                   conjunction_ok=(n_fail == 0 and unknown == 0),
                   unknown=unknown, paths=failed[:12])
        rows.append(rec)
        print('%-28s 逐项 %2d/%d 通过（每项 %.3f）  合取=%s  被点名 %d 处'
              % (p.name[-28:], rec['passed'], TOTAL, rec['per_item'],
                 '过' if rec['conjunction_ok'] else '不过', n_fail), flush=True)
        for f in failed[:6]:
            print('        · %s' % f)

    ok = [r for r in rows if r['outcome'] == 'measured']
    lines = ['=' * 88,
             '双口径测量：逐项可靠性（instruction-level）vs 合取（prompt-level）',
             '口径照 IFEval（arXiv:2311.07911）：prompt-level = 全部要求全对；',
             '             instruction-level = 每条要求单独判。',
             '=' * 88, '',
             '逐项样本 %d 份（只取合同形状完整、能进入验收链的）' % len(ok),
             '逐项通过率（**下界**，见口径说明）：', '']
    for r in ok:
        lines.append('  %-30s %2d/%d = %.3f  合取=%s'
                     % (r['file'][-30:], r['passed'], TOTAL, r['per_item'],
                        '过' if r['conjunction_ok'] else '不过'))
    lines += ['', '-' * 88]
    if ok:
        avg = sum(r['per_item'] for r in ok) / len(ok)
        conj = sum(1 for r in ok if r['conjunction_ok']) / len(ok)
        lines += ['平均逐项通过率（**乐观下界**）：%.3f' % avg,
                  '平均合取通过率：%.0f%%' % (100 * conj),
                  '',
                  '**反推的合取公式给出的对照**（TOTAL=%d）：' % TOTAL]
        for p in (0.99, 0.98, 0.95):
            lines.append('  每项 %.0f%% → 合取 %.1f%%' % (100 * p, 100 * p ** TOTAL))
        lines += ['', '**怎么读**：',
                  '  · 若实测逐项 ≥ 0.99 → 65 项合取应为 52%% 以上，',
                  '    说明「合取结构」这个诊断方向站得住，编排改造该做；',
                  '  · 若实测逐项 明显低于 0.98 → 合取必然塌到个位数，',
                  '    问题不在编排而在「每项为什么会错」，要回去查生成侧；',
                  '  · 本数字是**下界**（只数被点名的路径，且顺序删除会掩盖后续项），',
                  '    真实值不高于它。']
    else:
        lines.append('**没有可测的样本。**')

    out = '\n'.join(lines)
    dest = EVAL / (args.stem + '-instruction-level.txt')
    dest.write_text(out, encoding='utf-8')
    print('\n' + out)
    print('\n留档 → %s' % dest.name)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())