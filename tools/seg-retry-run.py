"""分段拼装 + **按段重试**：只重试缺字段的那一个候选，不重来五轮。

    python tools/seg-retry-run.py --rounds 3 --retries 1

## 为什么加这一步

`seg-assembly.txt` 第 1 轮：5 段全部合法、拼装也过，
卡在 `result.candidates[2]` 缺 `problem`。
**那次失败的代价是 548 秒 / 19219 tokens**，而真正缺的只是**一个候选对象的一个字段**。

JitRL 那一半（检索 + 按失败指纹定点改）落到这里就是：
**失败要能定位到段，段才值得单独重试。**

## 三条纪律

1. **只重试「哪个段不合格」，不重跑整轮。** 全跑一遍等于没优化。
2. **不编造。** 重试仍然要模型把那一个候选写全；拿不到就如实报「重试也没拿到」。
3. **报四项**：`accepted` / 每轮调用次数 / 总耗时 / 总 tokens。
   上一轮 accepted 是 0/3、548 秒；**只有 accepted 上去且代价可接受才算成立**。

## 它量的是

    段级重试能不能把 accepted 从 0 推上去
而不是「重试次数越多越好」。
"""
from __future__ import annotations

import argparse
import json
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


class Budget:
    """一次会话里所有调用的账——成本必须跟着结论一起报。"""

    def __init__(self):
        self.calls = 0
        self.seconds = 0.0
        self.tokens = 0


def ask(packet, key_secret, key, extra, budget, tag, store):
    wire = messages(packet)
    wire[-1] = dict(wire[-1])
    wire[-1]['content'] += DIRECTIVE.format(key=key, extra=extra)
    eb = {'thinking': {'type': 'disabled'}}
    _h, body, _u = providers.build_request('openai', wire, MODEL, MAX_TOKENS,
                                          eb, endpoint=ENDPOINT)
    t0 = time.time()
    raw = request_model(ENDPOINT, key_secret, body, TIMEOUT)
    text = unfence(providers.parse_response('openai', raw)['text'])
    budget.calls += 1
    budget.seconds += time.time() - t0
    budget.tokens += (raw.get('usage') or {}).get('completion_tokens') or 0
    path = EVAL / ('%s-%s.txt' % (store, tag))
    path.write_text(text, encoding='utf-8')
    try:
        return json.loads(text)
    except ValueError:
        return None


def take(obj, key_name, pred=None):
    items = (obj or {}).get(key_name) or []
    if pred:
        items = [i for i in items if pred(i)]
    return items[0] if items else None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--rounds', type=int, default=3)
    ap.add_argument('--retries', type=int, default=1)
    ap.add_argument('--stem', default='seg-retry')
    args = ap.parse_args()

    dest = EVAL / (args.stem + '.json')
    if dest.exists():
        print('拒绝：%s 已存在。换 --stem。' % dest.name)
        return 1
    key = load_key()
    if not key:
        print('缺少密钥')
        return 1

    packet = inspect_packages(locate(PAIR[0]), locate(PAIR[1]), goal=GOAL)
    cands, profs, reviews = [], [], []
    rounds = []
    for r in range(1, args.rounds + 1):
        store = '%s-r%02d' % (args.stem, r)
        budget = Budget()
        t_round = time.time()
        rec = {'round': r, 'stage': None, 'retried': [], 'calls0': 0}
        try:
            for tpl in (skeleton(packet).get('candidates') or []):
                o = tpl.get('orientation')
                obj = ask(packet, key, 'candidates',
                          '其中 orientation 必须是 "%s"，direction_id 用 %r。'
                          % (o, tpl.get('direction_id')), budget, 'cand-%s' % o, store)
                got = take(obj, 'candidates', lambda i, o=o: i.get('orientation') == o)
                cands.append({'orientation': o, 'item': got, 'src': 'first'})
            for tpl in (skeleton(packet).get('profiles') or []):
                p = tpl.get('parent')
                obj = ask(packet, key, 'profiles',
                          '其中 parent 必须是 "%s"。' % p, budget, 'prof-%s' % p, store)
                got = take(obj, 'profiles', lambda i, p=p: i.get('parent') == p)
                profs.append({'parent': p, 'item': got, 'src': 'first'})
            for i, tpl in enumerate(skeleton(packet).get('direction_reviews') or []):
                obj = ask(packet, key, 'direction_reviews',
                          '第 %d 条针对 direction_id=%r。' % (i + 1, tpl.get('direction_id')),
                          budget, 'rev-%d' % i, store)
                got = take(obj, 'direction_reviews')
                reviews.append({'item': got, 'src': 'first'})
            rec['calls0'] = budget.calls
        except Exception as exc:
            rec['stage'] = 'fetch'
            rec['error'] = '%s: %s' % (type(exc).__name__, exc)[:200]
            rec['elapsed'] = round(time.time() - t_round, 1)
            rec['tokens'] = budget.tokens
            rounds.append(rec)
            print('第%d轮：取段失败 %s' % (r, rec['error'][:70]), flush=True)
            continue

        # ---- 按段重试：只补那些「拿不到」的段 ----
        for attempt in range(1, args.retries + 1):
            holes = [c for c in cands if c['item'] is None]
            holes_p = [p for p in profs if p['item'] is None]
            if not holes and not holes_p:
                break
            for c in holes:
                obj = ask(packet, key, 'candidates',
                          '其中 orientation 必须是 "%s"，direction_id 用 %r。'
                          % (c['orientation'], '照上一次的锚点'),
                          budget, 'retry-cand-%s' % c['orientation'], store)
                got = take(obj, 'candidates',
                           lambda i, o=c['orientation']: i.get('orientation') == o)
                if got:
                    c['item'] = got
                    c['src'] = 'retry%d' % attempt
                    rec['retried'].append('candidate:%s' % c['orientation'])
            for p in holes_p:
                obj = ask(packet, key, 'profiles',
                          '其中 parent 必须是 "%s"。' % p['parent'],
                          budget, 'retry-prof-%s' % p['parent'], store)
                got = take(obj, 'profiles',
                           lambda i, q=p['parent']: i.get('parent') == q)
                if got:
                    p['item'] = got
                    p['src'] = 'retry%d' % attempt
                    rec['retried'].append('profile:%s' % p['parent'])

        parsed = {'profiles': [p['item'] for p in profs if p['item']],
                  'candidates': [c['item'] for c in cands if c['item']],
                  'direction_reviews': [x['item'] for x in reviews if x['item']]}
        rec['got'] = {k: len(v) for k, v in parsed.items()}
        try:
            assembled, _asm = assemble(skeleton(packet), parsed)
            fill_evidence_hashes(assembled, _text_files(packet))
            rec['stage'] = 'assemble'
            _reanchor(assembled, packet)
            rec['stage'] = 'reanchor'
            validate_result(assembled, packet)
            rec['stage'] = 'accepted'
        except Exception as exc:
            rec['stage'] = 'rejected'
            rec['error'] = '%s: %s' % (type(exc).__name__, exc)[:260]
        rec['elapsed'] = round(time.time() - t_round, 1)
        rec['calls'] = budget.calls
        rec['tokens'] = budget.tokens
        rounds.append(rec)
        print('第%d轮：%s  重试=%s  %d次调用 %.0fs %d tok'
              % (r, rec['stage'], rec['retried'] or '无', rec['calls'],
                 rec['elapsed'], rec['tokens']), flush=True)
        if rec['stage'] == 'rejected':
            print('        %s' % rec['error'][:130], flush=True)

    dest.write_text(json.dumps(
        {'when': '2026-10-06', 'endpoint': ENDPOINT, 'model': MODEL,
         'rounds': args.rounds, 'retries': args.retries,
         'baseline': 'seg-assembly.txt（无按段重试：accepted 0/3，中位 258s）',
         'records': rounds}, ensure_ascii=False, indent=2), encoding='utf-8')
    report(dest)
    return 0


def report(dest):
    d = json.loads(dest.read_text(encoding='utf-8'))
    rs = d['records']
    acc = sum(1 for r in rs if r['stage'] == 'accepted')
    lines = ['=' * 92, '分段拼装 + 按段重试', '=' * 92,
             '对照（无重试）：accepted 0/3，中位 258 秒', '',
             '%-4s %-10s %-16s %-8s %-8s %-10s'
             % ('轮', '阶段', '重试了什么', '调用', '耗时', 'tokens'),
             '-' * 92]
    for r in rs:
        lines.append('%-4s %-10s %-16s %-8s %-8s %-10s'
                     % (r['round'], r['stage'],
                        '、'.join(r.get('retried') or []) or '无',
                        r.get('calls', '-'),
                        '%.0fs' % r.get('elapsed', 0),
                        r.get('tokens', '-')))
    ok = [r for r in rs if r['stage'] != 'fetch']
    lines += ['-' * 92,
              'accepted %d / %d' % (acc, len(rs)),
              '中位耗时 %s 秒，中位调用 %s 次'
              % (('%.0f' % statistics.median([r['elapsed'] for r in rs])) if rs else '-',
                 statistics.median([r['calls'] for r in ok]) if ok else '-')]
    for r in rs:
        if r['stage'] == 'rejected':
            lines.append('第%d轮卡在：%s' % (r['round'], r.get('error', '')[:200]))
    lines += ['',
              '**判据：accepted 上去，且代价可接受。**',
              'n=%d 太小，别拿单点下结论——但 accepted 从 0 变非 0 是方向性事实。' % len(rs)]
    out = '\n'.join(lines)
    (EVAL / 'seg-retry.txt').write_text(out, encoding='utf-8')
    print('\n' + out)
    print('\n留档 → seg-retry.txt')


if __name__ == '__main__':
    raise SystemExit(main())
