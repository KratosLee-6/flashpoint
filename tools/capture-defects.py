"""抓失败样本并**保存原文**——这是上一版最大的缺陷。

    $env:FLASHPOINT_API_KEY = ...
    python tools/capture-defects.py --rounds 12 --want 6

## 上一版丢掉了什么

`capture-failures.py` 只存了错误位置前后 400 字符的**扁平窗口**，
**没存原文、也没在窗口里标出断点**。于是：
- 复核时要重新烧调用
- 而且从窗口里**看不出断点落在字符串内还是结构上**——
  而那正是「引号转义不配对」与「少了逗号」的唯一区别。

## 这一版存三样

1. **原文全文**（离线可反复分析，不再烧调用）
2. **断点标记**（`<<<HERE>>>` 插在精确位置）
3. **断点状态**：是否在字符串内、括号深度、未闭合栈

第 3 项是判定的关键：如果十处**都在字符串内**，
机制就是「长转义串里滑了」；如果**在结构上**，那是另一回事。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))  # 同目录的 _key
from _key import load_key

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _evidence_stamp import stamp            # noqa: E402

from app.fusion.engine import (inspect_packages, messages, request_model,  # noqa: E402
                               unfence)
from app.fusion import providers                                       # noqa: E402

ENDPOINT = os.environ.get('FLASHPOINT_ENDPOINT', 'https://api.minimax.cn/v1/chat/completions')
MODEL = os.environ.get('FLASHPOINT_MODEL', 'MiniMax-M3')
THINKING = os.environ.get('FLASHPOINT_THINKING', 'disabled')
MAX_TOKENS = int(os.environ.get('FLASHPOINT_MAX_TOKENS', '32768'))
TIMEOUT = int(os.environ.get('FLASHPOINT_TIMEOUT', '400'))
OUTDIR = ROOT / 'app' / 'fusion' / 'evaluations'
#: 默认 stem。**2026-10-05 那批 6 份失败留档就是这个名字，`
#: 跑新抓取务必用 --prefix 换 stem，否则直接覆盖掉旧证据。**
DEFAULT_STEM = 'defect-captures'
INDEX = OUTDIR / 'defect-captures.json'
TEXTS = OUTDIR / 'defect-captures'

GOAL = '把静态分析里的证据链方法用到设备密钥证明上'
PAIR = ('ast-static-scan-arch', 'device-key-attestation')
CTX = 260


def locate(name: str) -> Path:
    for folder in ('skillhub-skill', 'app/examples'):
        p = ROOT / folder / name
        if (p / 'SKILL.md').exists():
            return p
    raise SystemExit('missing package: ' + name)


def state_at(text: str, pos: int) -> dict:
    """逐字符重扫到 pos：断点是否在字符串内、括号深度、未闭合栈。"""
    depth = 0
    in_str = False
    esc = False
    stack = []
    for ch in text[:pos]:
        if in_str:
            if esc:
                esc = False
            elif ch == '\\':
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch in '{[':
            stack.append(ch)
            depth += 1
        elif ch in '}]':
            if stack:
                stack.pop()
            depth -= 1
    return {'in_string': in_str, 'depth': depth, 'unclosed': ''.join(stack)}


def escape_density(text: str, pos: int, window: int = 600) -> int:
    """断点前后的**转义密度**：`\\\\\"` 每 600 字符出现多少次。

    如果断点多集中在高密度处，机制就是「长转义串里滑了」；
    如果密度到处都一样，那就不是密度问题。
    """
    lo = max(0, pos - window)
    seg = text[lo:pos + window]
    return len(re.findall(r'\\"', seg))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--rounds', type=int, default=12)
    ap.add_argument('--want', type=int, default=6, help='抓够几个失败样本就停')
    ap.add_argument('--prefix', default=DEFAULT_STEM,
                    help='输出文件名前缀。**换 stem 才会新建文件；沿用默认值会'
                         '覆盖 2026-10-05 那批 6 份失败留档。**')
    args = ap.parse_args()
    global INDEX, TEXTS
    TEXTS = OUTDIR / args.prefix
    INDEX = OUTDIR / (args.prefix + '.json')
    if INDEX.exists():
        print('拒绝：%s 已存在。换 --prefix 另存，别覆盖既有证据。' % INDEX.name)
        return 1
    key = load_key()
    if not key:
        print('缺少 FLASHPOINT_API_KEY（只从环境变量读）')
        return 1

    packet = inspect_packages(locate(PAIR[0]), locate(PAIR[1]), goal=GOAL)
    wire = messages(packet)
    extra = {'response_format': {'type': 'json_object'}}
    if THINKING:
        extra['thinking'] = {'type': THINKING}
    _h, body, _u = providers.build_request('openai', wire, MODEL, MAX_TOKENS,
                                            extra, endpoint=ENDPOINT)

    index, saved, ok_sizes = [], 0, []
    for n in range(1, args.rounds + 1):
        t0 = time.time()
        try:
            raw = request_model(ENDPOINT, key, body, TIMEOUT)
        except Exception as exc:
            index.append({'round': n, 'outcome': 'transport', 'detail': str(exc)[:120]})
            print('第 %d 次：传输失败' % n, flush=True)
            continue
        text = unfence(providers.parse_response('openai', raw)['text'])
        rec = {'round': n, 'elapsed': round(time.time() - t0, 1), 'chars': len(text),
               'finish': raw['choices'][0].get('finish_reason'),
               'completion_tokens': (raw.get('usage') or {}).get('completion_tokens')}
        try:
            json.loads(text)
            rec['outcome'] = 'parsed'
            ok_sizes.append(len(text))
            #: **成功的全文同样必须留档。** 2026-10-05 补记：
            #: 判据有没有分辨力，只有拿**成功样本**当阴性对照才验得出来。
            #: 只存失败样本的话，任何「一律判不完整」的判据看起来都很有用——
            #: 而那正是本项目栽过的坑（工具的负面结论看起来总是成立）。
            good = TEXTS.with_name('%s-ok%02d.full.txt' % (TEXTS.name, n))
            good.write_text(text, encoding='utf-8')
            rec['full_file'] = good.name
            print('第 %2d 次：解析通过（%d 字）→ %s' % (n, len(text), good.name),
                  flush=True)
        except json.JSONDecodeError as exc:
            rec['outcome'] = 'syntax'
            rec['error_pos'] = exc.pos
            rec['message'] = exc.msg
            rec.update(state_at(text, exc.pos or 0))
            rec['escape_density'] = escape_density(text, exc.pos or 0)
            rec['from_end'] = len(text) - (exc.pos or 0)
            saved += 1
            path = TEXTS.with_name('%s-r%02d.txt' % (TEXTS.name, n))
            marked = (text[:max(0, (exc.pos or 0) - CTX)] + '<<<HERE>>>'
                      + text[(exc.pos or 0):(exc.pos or 0) + CTX])
            path.write_text(marked, encoding='utf-8')
            rec['raw_file'] = path.name
            #: **全文必须留档。** 上一轮只有 ±CTX 的切片，于是
            #: 「切片右边缘 = 文档末尾」被当成了事实，把三份断点真在文档中段的
            #: 样本误判成「写到一半」，形态 A/B 分类整个作废。
            #: 有了全文，`tools/seam-path.py` 的扫描器才能算真实字段路径。
            full = TEXTS.with_name('%s-r%02d.full.txt' % (TEXTS.name, n))
            full.write_text(text, encoding='utf-8')
            rec['full_file'] = full.name
            print('第 %2d 次：syntax @%-6s 字符串内=%-5s 深度=%-3d 转义密度=%-4d 全文 %d 字符 → %s'
                  % (n, exc.pos, rec['in_string'], rec['depth'],
                     rec['escape_density'], len(text), full.name),
                  flush=True)
        index.append(rec)
        if saved >= args.want:
            print('抓够 %d 个，停。' % args.want, flush=True)
            break

    INDEX.write_text(json.dumps(stamp(
        {'rounds_run': len(index), 'parsed_ok_sizes': ok_sizes,
         'failures': [r for r in index if r.get('outcome') == 'syntax']}),
        ensure_ascii=False, indent=2), encoding='utf-8')
    print('\n留档 → %s（索引）、%s-r*.txt（断点±%d 字，可读）'
          '、%s-r*.full.txt（**全文**，离线分析的依据）'
          % (INDEX.name, TEXTS.name, CTX, TEXTS.name))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
