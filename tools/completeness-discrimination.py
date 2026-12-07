"""P0-A 的分辨力证明：在**真实样本**上，把 `classify` 和「只看 `finish_reason`」并排比。

    python tools/completeness-discrimination.py

## 要证明的那一句话

> `finish_reason` 在 MiniMax-M3 上**分辨力为零**——6 份失败样本全是 `stop`，
> 而成功的样本也必然是 `stop`（成功没人会写 `length`）。
> 所以「只看 finish_reason」这个基线**给不出任何信息**。
> `classify` 必须至少在「成功 vs 失败」这条轴上给出信息。

## 为什么必须拿**成功样本**当对照

只拿失败样本验，任何「一律判不完整」的判据看起来都很有用。
**没有阴性对照，就无法证伪一个判据的分辨力**——
这正是本项目栽过多次的坑（自己的工具给出的负面结论总是看起来成立）。

所以本脚本读两份留档：
- `fulltext-n16-ok*.full.txt`   —— 成功样本（阴性对照）
- `fulltext-n16-r*.full.txt`    —— 失败样本（阳性）

## 判据（写死，不许事后改）

1. **成功样本必须全部判 `complete`**。任何一条被判成不完整，判据就是有缺陷的。
2. **失败样本必须至少被分成两类**。全部判成同一种 = 没有分辨力。
3. **与 `finish_reason` 对比**：若成功样本的 `finish_reason` 也是 `stop`，
   那么 `finish_reason` 这一位在正负样本上完全相同 → 分辨力 = 0。

## 缺样本就明说

没抓到成功样本、或只有一个 stem，脚本会**直接报「无法判定」**，
不会拿手头有的那几份凑一个结论。
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.fusion.completeness import classify   # noqa: E402
from app.fusion.engine import inspect_packages, skeleton   # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
EVAL = ROOT / 'app' / 'fusion' / 'evaluations'
STEM = 'fulltext-n16'
INDEX = EVAL / (STEM + '.json')
PAIR = ('ast-static-scan-arch', 'device-key-attestation')
GOAL = '把静态分析里的证据链方法用到设备密钥证明上'


def locate(name):
    for folder in ('skillhub-skill', 'app/examples'):
        p = ROOT / folder / name
        if (p / 'SKILL.md').exists():
            return p
    raise SystemExit('missing package: ' + name)


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument('--stem', default=STEM,
                    help='capture-defects 的 --prefix，脚本据此找索引与全文')
    stem = ap.parse_args().stem
    index_path = EVAL / (stem + '.json')
    if not index_path.is_file():
        print('找不到索引 %s —— 先跑 capture-defects.py --prefix %s'
              % (index_path.name, stem))
        return 1
    index = json.loads(index_path.read_text(encoding='utf-8'))
    pre = skeleton(inspect_packages(locate(PAIR[0]), locate(PAIR[1]), goal=GOAL))

    rows = []
    for rec in index.get('failures', []) + [
            r for r in index.get('rounds', []) if r.get('outcome') == 'parsed']:
        name = rec.get('full_file')
        if not name:
            continue
        path = EVAL / name
        if not path.is_file():
            continue
        text = path.read_text(encoding='utf-8')
        v = classify(text, pre)
        rows.append({'file': name, 'outcome': rec['outcome'],
                     'finish': rec.get('finish'), 'chars': len(text),
                     'verdict': v.verdict, 'reason': v.reason,
                     'from_end': v.from_end})

    ok = [r for r in rows if r['outcome'] == 'parsed']
    bad = [r for r in rows if r['outcome'] == 'syntax']

    lines = ['=' * 96,
             'P0-A 分辨力证明（真实样本）',
             '数据源：evaluations/%s*.full.txt（成功 + 失败各若干）' % stem,
             '=' * 96, '']

    if not ok:
        lines += ['**没有成功样本，无法判定。**',
                  '只拿失败样本验，任何「一律判不完整」的判据看起来都很有用。',
                  '需要阴性对照——请重跑 capture-defects.py 抓到成功样本。']
        print('\n'.join(lines))
        return 1

    lines.append('样本：成功 %d 份，失败 %d 份' % (len(ok), len(bad)))
    lines.append('')
    lines.append('%-34s %-9s %-9s %-8s %-26s %s'
                 % ('文件', '真实结果', 'finish', '字数', 'classify 判据', 'from_end'))
    lines.append('-' * 96)
    for r in sorted(rows, key=lambda x: (x['outcome'], x['file'])):
        lines.append('%-34s %-9s %-9s %-8d %-26s %s'
                     % (r['file'][:34], r['outcome'], r['finish'],
                        r['chars'], r['verdict'], r['from_end']))

    ok_verdicts = Counter(r['verdict'] for r in ok)
    bad_verdicts = Counter(r['verdict'] for r in bad)
    ok_finish = Counter(str(r['finish']) for r in ok)
    bad_finish = Counter(str(r['finish']) for r in bad)

    lines += ['', '-' * 96,
              '成功样本的 classify 分布：%s' % dict(ok_verdicts),
              '失败样本的 classify 分布：%s' % dict(bad_verdicts),
              '',
              '成功样本的 finish_reason 分布：%s' % dict(ok_finish),
              '失败样本的 finish_reason 分布：%s' % dict(bad_finish),
              '', '=' * 96, '判定', '=' * 96]

    all_ok_complete = set(ok_verdicts) == {'complete'}
    lines.append('1. 成功样本是否全部判 `complete`：%s'
                 % ('是' if all_ok_complete else '**否 —— %s**' % dict(ok_verdicts)))
    if not all_ok_complete:
        lines.append('   → 判据有缺陷：它把真的写完整的结果说成不完整。这条门禁自己先红。')

    lines.append('2. 失败样本被判成了 %d 类。' % len(bad_verdicts))
    if len(bad_verdicts) >= 2:
        lines.append('   → 有分辨力：一律判同一种的判据不会给出这个分布。')
    elif bad:
        lines.append('   → **只有一类，分辨力存疑**（样本量 %d 也不大）。' % len(bad))
    if not bad:
        lines.append('   → 没有失败样本可比。')

    same_finish = set(ok_finish) == set(bad_finish)
    lines.append('3. `finish_reason` 在正负样本上%s：成功 %s / 失败 %s'
                 % ('**完全相同**' if same_finish else '有差别',
                    dict(ok_finish), dict(bad_finish)))
    if same_finish:
        lines.append('   → 它的分辨力是 **0**：只看这一个字段，什么也区分不出来。')
        lines.append('   → 这就是必须自建完整性判据的直接理由。')

    lines += ['']
    good = all_ok_complete and (len(bad_verdicts) >= 2 or not bad) and same_finish
    lines.append('**总结论：%s**' % ('判据在真实样本上成立' if good
                              else '**证据不足或有缺陷，见上面逐条**'))
    lines.append('')
    lines.append('注意：本文件只判**分辨力**，不判「它能不能提高通过率」。')
    lines.append('后者要靠 P1/P2/P3 的 A/B，与本文件无关。')

    out = '\n'.join(lines)
    dest = EVAL / 'completeness-discrimination.txt'
    dest.write_text(out, encoding='utf-8')
    print(out)
    print('\n留档 → %s' % dest.name)
    return 0 if good else 1


if __name__ == '__main__':
    raise SystemExit(main())
