"""分段拼装的**完整验证**：5 次小调用 → 本地拼装 → 走产品自己的验收链。

    python tools/seg-assembly-run.py --rounds 3

## 它验的是哪一段

`size-break-curve.txt` 只量了「单次受限任务是否合法」，
**没有量「拼装后能否过契约」**。本脚本补的就是这一段，而且走的是
产品自己的链路：`assemble` → `fill_evidence_hashes` → `_reanchor`
→ `validate_result`。**不重写任何一步的逻辑**，所以跑出来的就是真实行为。

## 拼装方式

    candidates 逐条 3 次（orientation 分别钉 A / B / C）
    profiles   逐个 2 次（parent 分别钉 A / B）
    direction_reviews 按骨架要求数（这个 packet 是 0 条，故不发请求）
    → 本地按 orientation/parent 归位 → 交给 assemble()

**不编造、不填默认值**：哪一段没拿到就报「没拿到」。
`assemble` 自己会按老规矩报「少了一条，编不出来就别编」。

## 四个指标必须一起报

1. `accepted` —— 最终有没有过契约
2. 候选间重复率 —— 三条独立生成看不到彼此，可能产出重复候选，
   而**所有契约检查都会通过**（契约只查形状与可核验性，不查重复）
3. 每条候选的引文条数 —— 明显变少 = 模型在偷懒
4. 成本 —— 调用次数 × token

**只看第 1 项会得出错误结论。** 通过了但三条候选是同一句话换个说法，
对产品毫无价值。
"""
from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
import time
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
sys.path.insert(0, str(ROOT))

from _key import load_key                                    # noqa: E402
from app.fusion import providers                             # noqa: E402
from app.fusion.completeness import classify                # noqa: E402
from app.fusion.engine import (inspect_packages, messages, request_model,   # noqa: E402
                               unfence, skeleton, assemble, _reanchor,
                               _text_files)
from app.fusion.skeleton import fill_evidence_hashes         # noqa: E402
from app.fusion.contract import validate_result              # noqa: E402

EVAL = ROOT / 'app' / 'fusion' / 'evaluations'
ENDPOINT = 'https://api.minimax.cn/v1/chat/completions'
MODEL = 'MiniMax-M3'
PAIR = ('ast-static-scan-arch', 'device-key-attestation')
GOAL = '把静态分析里的证据链方法用到设备密钥证明上'
MAX_TOKENS, TIMEOUT = 32768, 400

DIRECTIVE = ('\n\n【本次只写一段】只输出 `{key}` 这一个顶层键，'
             '其余顶层键一律不要出现。仍必须输出一个完整的、合法的 JSON 对象。'
             '{extra}')


def locate(name):
    for folder in ('skillhub-skill', 'app/examples'):
        p = ROOT / folder / name
        if (p / 'SKILL.md').exists():
            return p
    raise SystemExit('missing package: ' + name)


def ask(packet, key, extra, key_secret):
    """一次只问一段。返回 (文本, 该次耗时, completion_tokens)。"""
    wire = messages(packet)
    wire[-1] = dict(wire[-1])
    wire[-1]['content'] += DIRECTIVE.format(key=key, extra=extra)
    extra_body = {'thinking': {'type': 'disabled'}}
    _h, body, _u = providers.build_request('openai', wire, MODEL, MAX_TOKENS,
                                          extra_body, endpoint=ENDPOINT)
    t0 = time.time()
    raw = request_model(ENDPOINT, key_secret, body, TIMEOUT)
    text = unfence(providers.parse_response('openai', raw)['text'])
    return (text, round(time.time() - t0, 1),
            (raw.get('usage') or {}).get('completion_tokens') or 0,
            raw['choices'][0].get('finish_reason'))


def shingles(obj, k=8):
    """把一个对象压成字符 shingle 集合，用于算两两重复。"""
    s = json.dumps(obj, ensure_ascii=False, sort_keys=True)
    return {s[i:i + k] for i in range(0, max(0, len(s) - k), 4)}


def jaccard(a, b):
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def ev_count(cand):
    n = 0
    for side in ('contribution_a', 'contribution_b'):
        n += len((cand.get(side) or {}).get('evidence') or [])
    return n


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--rounds', type=int, default=3)
    ap.add_argument('--stem', default='seg-assembly')
    args = ap.parse_args()

    dest = EVAL / (args.stem + '.json')
    if dest.exists():
        print('拒绝：%s 已存在。换 --stem。' % dest.name)
        return 1
    key = load_key()
    if not key:
        print('缺少密钥（只从环境变量或本地文件读）')
        return 1

    packet = inspect_packages(locate(PAIR[0]), locate(PAIR[1]), goal=GOAL)
    pre = skeleton(packet)
    want_c = len(pre.get('candidates') or [])
    want_p = len(pre.get('profiles') or [])
    want_r = len(pre.get('direction_reviews') or [])

    rounds = []
    for r in range(1, args.rounds + 1):
        rec = {'round': r, 'calls': [], 'stage': None}
        t_round = time.time()
        cands, profs, reviews = [], [], []
        try:
            # ① candidates 逐条
            for tpl in (pre.get('candidates') or []):
                orient = tpl.get('orientation')
                text, el, tok, fin = ask(
                    packet, 'candidates',
                    '其中 orientation 必须是 "%s"，direction_id 用 %r。'
                    % (orient, tpl.get('direction_id')), key)
                rec['calls'].append({'what': 'candidate:%s' % orient,
                                     'chars': len(text), 'elapsed': el,
                                     'tokens': tok, 'finish': fin})
                obj = json.loads(text)
                items = obj.get('candidates') or []
                if items:
                    cands.append(items[0])
            # ② profiles 逐个
            for tpl in (pre.get('profiles') or []):
                parent = tpl.get('parent')
                text, el, tok, fin = ask(
                    packet, 'profiles',
                    '其中 parent 必须是 "%s"。' % parent, key)
                rec['calls'].append({'what': 'profile:%s' % parent,
                                     'chars': len(text), 'elapsed': el,
                                     'tokens': tok, 'finish': fin})
                obj = json.loads(text)
                items = obj.get('profiles') or []
                if items:
                    profs.append(items[0])
            # ③ direction_reviews（骨架要求 0 条时**不发请求**，不是漏了）
            for i, tpl in enumerate(pre.get('direction_reviews') or []):
                text, el, tok, fin = ask(
                    packet, 'direction_reviews',
                    '第 %d 条针对 direction_id=%r。' % (i + 1, tpl.get('direction_id')),
                    key)
                rec['calls'].append({'what': 'review:%d' % i, 'chars': len(text),
                                     'elapsed': el, 'tokens': tok, 'finish': fin})
                obj = json.loads(text)
                items = obj.get('direction_reviews') or []
                if items:
                    reviews.append(items[0])
        except Exception as exc:
            rec['stage'] = 'fetch'
            rec['error'] = '%s: %s' % (type(exc).__name__, exc)[:200]
            rec['elapsed'] = round(time.time() - t_round, 1)
            rounds.append(rec)
            print('第%d轮：取段失败 %s' % (r, rec['error'][:80]), flush=True)
            continue

        rec['got'] = {'candidates': len(cands), 'profiles': len(profs),
                      'direction_reviews': len(reviews)}
        # 候选间重复率
        sh = [shingles(c) for c in cands]
        pairs = [jaccard(sh[i], sh[j])
                 for i in range(len(sh)) for j in range(i + 1, len(sh))]
        rec['candidate_jaccard'] = [round(x, 3) for x in pairs]
        rec['evidence_per_candidate'] = [ev_count(c) for c in cands]

        # ---- 走产品自己的验收链 ----
        parsed = {'profiles': profs, 'candidates': cands,
                  'direction_reviews': reviews}
        try:
            assembled, assembly = assemble(skeleton(packet), parsed)
            rec['stage'] = 'assemble'
            assembly['evidence_hashes_filled'] = fill_evidence_hashes(
                assembled, _text_files(packet))
            rec['stage'] = 'hashes'
            reanchor = _reanchor(assembled, packet)
            rec['reanchor_fixed'] = reanchor.get('fixed')
            rec['reanchor_unfixed'] = len(reanchor.get('rejected') or [])
            rec['stage'] = 'reanchor'
            result = validate_result(assembled, packet)
            rec['stage'] = 'accepted'
        except Exception as exc:
            rec['stage'] = 'rejected'
            rec['error'] = '%s: %s' % (type(exc).__name__, exc)[:300]

        rec['elapsed'] = round(time.time() - t_round, 1)
        rec['tokens'] = sum(c['tokens'] for c in rec['calls'])
        rounds.append(rec)
        print('第%d轮：拿到 %s  → %s  %.0fs  %d tokens'
              % (r, rec['got'], rec['stage'], rec['elapsed'], rec['tokens']),
              flush=True)
        if rec['stage'] == 'rejected':
            print('        %s' % rec['error'][:140], flush=True)

    dest.write_text(json.dumps(
        {'when': '2026-10-06', 'endpoint': ENDPOINT, 'model': MODEL,
         'rounds': args.rounds, 'required': {'candidates': want_c,
                                              'profiles': want_p,
                                              'direction_reviews': want_r},
         'note': '分段取数 + 本地拼装 + 产品自己的验收链（assemble/fill_'
                 'evidence_hashes/_reanchor/validate_result），未重写任何一步。',
         'records': rounds}, ensure_ascii=False, indent=2), encoding='utf-8')
    report(dest)
    return 0


def report(dest):
    d = json.loads(dest.read_text(encoding='utf-8'))
    rs = d['records']
    lines = ['=' * 96, '分段拼装 · 完整验证（走产品自己的验收链）', '=' * 96,
             '要求：%s' % d['required'],
             '对照：单次 full 调用 0/16 接受，中位 113s', '',
             '%-4s %-10s %-22s %-8s %-8s %-20s %s'
             % ('轮', '阶段', '拿到', '耗时', 'tokens', '候选间 Jaccard', '引文/条'),
             '-' * 96]
    for r in rs:
        lines.append('%-4s %-10s %-22s %-8s %-8s %-20s %s'
                     % (r['round'], r['stage'],
                        str(r.get('got') or '-'),
                        '%.0fs' % r.get('elapsed', 0),
                        r.get('tokens', '-'),
                        str(r.get('candidate_jaccard') or '-'),
                        str(r.get('evidence_per_candidate') or '-')))
    acc = sum(1 for r in rs if r['stage'] == 'accepted')
    lines += ['', '-' * 96,
              'accepted %d / %d' % (acc, len(rs)),
              '中位耗时 %s 秒' % (('%.0f' % statistics.median(
                  [r.get('elapsed', 0) for r in rs])) if rs else '-')]
    jv = [x for r in rs for x in (r.get('candidate_jaccard') or [])]
    if jv:
        lines.append('候选间 Jaccard：中位 %.3f，最大 %.3f'
                     % (statistics.median(jv), max(jv)))
        lines.append('**若中位 ≥ 0.3，三条候选基本是同一句话换说法——'
                     '通过了也等于没通过。**')
    for r in rs:
        if r['stage'] == 'rejected':
            lines.append('第%d轮卡在：%s' % (r['round'], r.get('error', '')[:200]))
    out = '\n'.join(lines)
    (EVAL / 'seg-assembly.txt').write_text(out, encoding='utf-8')
    print('\n' + out)
    print('\n留档 → seg-assembly.txt')


if __name__ == '__main__':
    raise SystemExit(main())
