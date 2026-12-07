"""多维度对比：两臂 × 六个维度，一次铺开。

    python tools/compare-arms.py

## 为什么六个维度，不是一个通过率

本项目已经因为「只看一个数」栽过多次：
- 看 `json_syntax` 归零就说 P0-C 修好了 → 实际 `accepted` 一点没动；
- 看 n=4 的「语法失败 0/4」就说提示词有效 → n=8 重测是 4/8。

所以这里**不允许**只报通过率。六条轴：

| # | 维度 | 量什么 | 为什么单看它会骗人 |
|---|---|---|---|
| 1 | **语法** | 严格 `json.loads` 过不过 | P0-C 已证明它可以归零而 `accepted` 不动 |
| 2 | **完整性** | `completeness.classify` 的判据分布 | 唯一能区分「合法但没写完」的轴 |
| 3 | **规模** | 输出字数 / completion_tokens | 规模是本项目失败的总预测因子 |
| 4 | **形状** | 顶层数组数量（profiles/candidates/direction_reviews） | 「结构合法」与「结构正确」是两回事 |
| 5 | **成本** | 耗时中位数、超时次数 | 通过率没动而成本翻倍，不构成成功 |
| 6 | **可核验性** | 引文可归位率、重锚定修正/未修正 | 通了但引文全是编的，等于没通 |

## 数据来源

- json 臂：`fulltext-n16.json` + `fulltext-n16-r*.full.txt`（16 份严格失败全文）
- tool 臂：`toolarm-n8.json` + `toolarm-n8-r*.txt`（arguments，语法必合法）

**缺哪一臂就明说**，不拿手头有的凑一个「对比」。
"""
from __future__ import annotations

import json
import re
import statistics
import sys
from collections import Counter
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.fusion.completeness import classify                      # noqa: E402
from app.fusion.engine import inspect_packages, skeleton, unfence  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
EVAL = ROOT / 'app' / 'fusion' / 'evaluations'
PAIR = ('ast-static-scan-arch', 'device-key-attestation')
GOAL = '把静态分析里的证据链方法用到设备密钥证明上'
SECTIONS = ('profiles', 'candidates', 'direction_reviews')

#: (标题, stem, **文件后缀**) —— 后缀必须写死。
#: ⚠️ 这里踩过一次和 2026-10-05 同一个坑：`fulltext-n16` 同时存在
#:    `rNN.txt`（断点±260 字的**切片**）和 `rNN.full.txt`（**全文**）。
#:    拿错后缀，16 条样本全变成 385～23030 字的切片，
#:    于是 classify 一律判 `incomplete_at_tail`——**结论看着像模像样，全是假的**。
#:    所以后缀进配置，且下面有守卫会验它。
ARMS = [
    ('A 裸 JSON', 'fulltext-n16', '.full.txt'),
    ('B function-call', 'toolarm-n8', '.txt'),
]

#: 切片最长 CTX*2+MARK 长度量级；比它还短的一定不是全文
MAX_EXCERPT = 600


def locate(name):
    for folder in ('skillhub-skill', 'app/examples'):
        p = ROOT / folder / name
        if (p / 'SKILL.md').exists():
            return p
    raise SystemExit('missing package: ' + name)


def load_arm(stem, suffix):
    """把一臂的全文 + 元数据读进来。返回 None 表示这臂没有留档。"""
    index = EVAL / (stem + '.json')
    if not index.is_file():
        return None
    meta = {r['round']: r for r in (meta_all(index))}
    pat = re.compile(r'%s-r(\d+)%s$' % (re.escape(stem), re.escape(suffix)))
    items = []
    for f in sorted(EVAL.glob(stem + '-r*')):
        m = pat.match(f.name)
        if not m:
            continue
        text = f.read_text(encoding='utf-8')
        n = int(m.group(1))
        r = meta.get(n, {})
        items.append({'file': f.name, 'text': text, 'chars': len(text),
                      'finish': r.get('finish'), 'elapsed': r.get('elapsed')})

    # **守卫：拿到的必须是全文，不是 ±CTX 的切片。**
    # 切片最长约 CTX*2+标记长度（capture-defects 的 CTX=260），比它还短的
    # 一定是切片或空壳。上一版没这道守卫，A 臂 16 条全是切片，
    # 而 classify 给出的分布「看起来完全正常」——是这份留档自己骗了自己。
    if items:
        shortest = min(i['chars'] for i in items)
        if shortest < MAX_EXCERPT:
            raise SystemExit(
                '守卫触发：%s 最短的一份只有 %d 字符（阈值 %d）。'
                '这多半是**切片**不是全文——后缀写错了吧？本次不出结论。'
                % (stem, shortest, MAX_EXCERPT))
    return {'index': index, 'items': items, 'meta': meta, 'suffix': suffix}


def meta_all(index):
    data = json.loads(index.read_text(encoding='utf-8'))
    out = list(data.get('failures') or [])
    out += list(data.get('records') or [])
    return out


def maybe_json(text):
    try:
        return json.loads(unfence(text))
    except ValueError:
        return None


def strict_ok(text):
    return maybe_json(text) is not None


def main() -> int:
    pre = skeleton(inspect_packages(locate(PAIR[0]), locate(PAIR[1]), goal=GOAL))
    need = {s: len(pre.get(s) or []) for s in SECTIONS}

    arms = {}
    for title, stem, suffix in ARMS:
        arm = load_arm(stem, suffix)
        if arm is None:
            print('缺留档：%s.json —— 那一臂不参与对比，本次不出结论。' % stem)
            return 1
        arms[title] = arm

    lines = ['=' * 104,
             '多维度对比：%s' % ' vs '.join(arms),
             '必需数量（来自骨架）：%s' % need,
             '各臂文件后缀：%s'
             % '，'.join('%s=%s' % (t, a['suffix']) for t, a in arms.items()),
             '=' * 104, '']

    # ---- 逐样本 ----------------------------------------------------------
    lines.append('%-24s %-6s %-8s %-9s %-9s %-26s %s'
                 % ('样本', '臂', '字数', '严格JSON', 'finish', '完整性判据', '顶层数量'))
    lines.append('-' * 104)
    for title, arm in arms.items():
        for it in arm['items']:
            v = classify(it['text'], pre)
            legal = '过' if strict_ok(it['text']) else '不过'
            counts = []
            for s in SECTIONS:
                obj = maybe_json(it['text'])
                got = len(obj.get(s) or []) if isinstance(obj, dict) else '—'
                counts.append('%s=%s' % (s[:4], got))
            lines.append('%-24s %-6s %-8d %-9s %-9s %-26s %s'
                         % (it['file'][-24:], title[0], it['chars'], legal,
                            it['finish'], v.verdict, ' '.join(counts)))
    lines.append('')

    # ---- 六条轴 ----------------------------------------------------------
    lines.append('=' * 104)
    lines.append('六条轴并排')
    lines.append('=' * 104)
    head = '%-4s %-34s' % ('#', '维度')
    for title in arms:
        head += ' %18s' % title
    lines.append(head)
    lines.append('-' * 104)

    def axis(no, name, fn):
        row = '%-4s %-34s' % (no, name)
        for title in arms:
            row += ' %18s' % fn(arms[title])
        lines.append(row)

    def counts(a):
        v = Counter(classify(i['text'], pre).verdict for i in a['items'])
        return ','.join('%s=%d' % kv for kv in sorted(v.items(), key=lambda x: -x[1]))

    def legal_share(a):
        return '%d/%d' % (sum(1 for i in a['items'] if strict_ok(i['text'])),
                          len(a['items']))

    def complete_share(a):
        n = sum(1 for i in a['items']
                if classify(i['text'], pre).verdict == 'complete')
        return '%d/%d' % (n, len(a['items']))

    def sizes(a):
        cs = [i['chars'] for i in a['items']]
        return '中位%d 范围%d-%d' % (statistics.median(cs), min(cs), max(cs))

    def shape_ok(a):
        n = 0
        for i in a['items']:
            obj = maybe_json(i['text'])
            if isinstance(obj, dict) and all(
                    isinstance(obj.get(s), list) and len(obj[s]) >= need[s]
                    for s in SECTIONS):
                n += 1
        return '%d/%d' % (n, len(a['items']))

    def cost(a):
        ts = [i['elapsed'] for i in a['items'] if i.get('elapsed')]
        if not ts:
            return '无耗时数据'
        return '中位%.0fs 最长%.0fs' % (statistics.median(ts), max(ts))

    def finish_hist(a):
        return ','.join('%s=%d' % kv for kv in sorted(
            Counter(str(i['finish']) for i in a['items']).items()))

    def verifiable(a):
        # 引文可归位率需要跑重锚定，**本文件不代劳**——没数据就说没数据
        return '未测（需重锚定）'

    axis('1', '语法：严格 json.loads 通过', legal_share)
    axis('2', '完整性：classify 判据分布', counts)
    axis('2b', '完整性：判为 complete 的比例', complete_share)
    axis('3', '规模：输出字数', sizes)
    axis('4', '形状：三个顶层数组数量够不够', shape_ok)
    axis('5', '成本：耗时', cost)
    axis('5b', 'finish_reason 分布', finish_hist)
    axis('6', '可核验性：引文可归位率', verifiable)

    lines += ['', '-' * 104,
              '**轴 6 没有数据。** 引文可归位率必须真的跑一遍重锚定才知道，',
              '本文件不拿别处的数字代填——没测就是没测。',
              '',
              '**轴 1 与轴 2b 必须一起看。** P0-C 已经实测过：轴 1 可以从',
              '13/16 掉到 0/16 而 `accepted` 一点不动。只报轴 1 会得出',
              '「结构问题解决了」的错误结论。']

    out = '\n'.join(lines)
    dest = EVAL / 'compare-arms.txt'
    dest.write_text(out, encoding='utf-8')
    print(out)
    print('\n留档 → %s' % dest.name)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
