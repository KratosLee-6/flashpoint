"""断点到底落在**哪个字段**上——用真扫描器走，不猜。

    python tools/seam-path.py

## 为什么不能靠肉眼看

肉眼把六份样本分成「形态 A（少一个界定符）」和「形态 B（写到一半）」，
结论**是错的**。原文一打开就能看见：六份全都是**内容缺失**，
没有一份是「字符齐全、只少一个引号」。

## 一个必须讲清的坑

`tools/capture-defects.py` 用 `CTX = 260` 只把断点**前后各 260 字**存成 .txt。
**在 .txt 上算「距文末」一定是错的**——切片的右边缘不是文档的末尾，
按它算会得出「三份停在文档中段」这种假象（实测三份的「跨度」都恰好 260）。

所以位置一律以 `defect-captures.json` 的全文字段为准：
`chars` / `error_pos` / `from_end` 都是在**全文**上算的（capture-defects.py 第 142～144 行）。
本脚本只从 .txt 里取断点**附近的原文**用于看形态，不从 .txt 里取任何位置数字。

## 扫描器自己得先证明自己是对的

`self_check()` 对一段**已知结构**的 JSON 断言四个断点的键路径。
算错就抛，不静默降级——本脚本踩过两次：键没入栈、数组元素闭合时误弹了数组自己的键。
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')

EVAL = Path(r'E:\工作\01_业务\【汐构科技】\客户跟进\AI闪光点\app\fusion\evaluations')
INDEX = EVAL / 'defect-captures.json'
MARK = '<<<HERE>>>'
TAIL_WINDOW = 40          # 断点距文末 <= 40 字符，算「停在尾部」

WS = ' \t\r\n'
KEY_SPOT = re.compile(r'"([A-Za-z_][A-Za-z0-9_]*)"\s*:')


def scan_to_seam(text: str, pos: int):
    """逐字符扫到 pos，返回 (路径栈, 状态)。

    栈里混着两类东西：键名（字符串）和容器标记（'{}' / '[]'）。
    `owned` 与容器一一对应，记这个容器**是不是某个键的值**——
    数组里的元素对象不是任何键的值，收尾时就绝不能把数组自己的键弹掉。
    这是本扫描器最容易写错的一处。
    """
    stack: list[str] = []
    owned: list[bool] = []
    i = 0
    state = 'broken'
    key = None
    from_colon = False       # 刚读完冒号，下一个容器归这个键所有
    expect = 'value'

    while i < pos and i < len(text):
        c = text[i]
        if c in WS:
            i += 1
            continue

        if expect == 'value':
            if c == '{' or c == '[':
                stack.append('{}' if c == '{' else '[]')
                owned.append(from_colon)      # 记住归属
                from_colon = False
                i += 1
                expect = 'after_open_obj' if c == '{' else 'after_open_arr'
                continue
            if c == '"' or c == "'":
                state = 'in_value'
                i = _skip_string(text, i, single=(c == "'"))
                expect = 'after_value'
                from_colon = False
                continue
            # 裸词：数值 / true / false / null
            state = 'in_value'
            while i < len(text) and text[i] not in ',}] \t\r\n':
                i += 1
            expect = 'after_value'
            from_colon = False
            continue

        if expect in ('after_open_obj', 'after_open_arr'):
            if c == '}' or c == ']':
                i += 1
                _close_container(stack, owned)
                expect = _parent_expect(stack)
                continue
            if c == '"':
                j = _skip_string(text, i)
                key = json.loads(text[i:j])     # 键必然是合法字符串，否则抛
                i = j
                expect = 'colon'
                continue
            if c == ',':
                i += 1                        # 容器内的分隔符，状态不变
                continue
            expect = 'value'                   # 数组里的元素
            continue

        if expect == 'colon':
            if c == ':':
                i += 1
                if key is not None:            # 键在这里入栈：值的归属就是它
                    stack.append(key)
                    key = None
                    from_colon = True
                expect = 'value'
                continue

        if expect == 'after_value':
            if c == ',':
                _pop_value_key(stack)
                i += 1
                expect = _parent_expect(stack)
                continue
            if c == '}' or c == ']':
                i += 1
                _pop_value_key(stack)          # 刚读完的是标量，先摘它的键
                _close_container(stack, owned)  # 再收掉外层容器
                expect = _parent_expect(stack)
                continue
            if c == ':':
                i += 1
                expect = 'value'
                continue

        return stack, state                      # 走到不认识的地方就停

    return stack, state


def _parent_expect(stack):
    if not stack:
        return 'value'
    return 'after_open_obj' if stack[-1] == '{}' else 'after_open_arr'


def _pop_value_key(stack) -> None:
    """一个标量值读完了：把它自己的键从栈上摘掉（容器标记不动）。"""
    if stack and stack[-1] not in ('{}', '[]'):
        stack.pop()


def _close_container(stack, owned) -> None:
    """收掉当前容器。

    注意栈顶**通常是键而不是容器标记**——容器标记被自己里面的键压在下面，
    所以先把这一层容器里的键全部弹掉，才轮得到容器标记本身。
    这是本扫描器第二个容易写错的地方（第一个是数组元素误弹数组的键）。
    """
    while stack and stack[-1] not in ('{}', '[]'):
        stack.pop()
    was_owned = owned.pop() if owned else False
    if stack:
        stack.pop()
    if was_owned:
        _pop_value_key(stack)      # 收掉拥有这个容器的键（如 candidates）


def _skip_string(text: str, i: int, single: bool = False) -> int:
    """返回字符串**结束引号之后**的下标。"""
    q = text[i]
    i += 1
    while i < len(text):
        c = text[i]
        if c == '\\' and not single:
            i += 2
            continue
        if c == q:
            return i + 1
        i += 1
    return len(text)


def enclosing_key(text: str, pos: int) -> str:
    """断点所在的值，最近的那个键是谁。"""
    stack, _state = scan_to_seam(text, pos)
    parts = [p for p in stack if p not in ('{}', '[]')]
    if not parts:
        return '(顶层之外)'
    return '.'.join(parts)


def self_check() -> None:
    """扫描器先证明自己算得对，否则下面的输出不可信。"""
    doc = ('{"fusion":{"candidates":[{"evidence":['
           '{"path":"SKILL.md","quote":"def sign(x): return x"}]}],'
           '"outcome_class":"independent_usable"},"n":1}')
    cases = [
        (doc.index('def sign'), 'fusion.candidates.evidence.quote'),
        (doc.index('SKILL.md'), 'fusion.candidates.evidence.path'),
        (doc.index('independent_usable'), 'fusion.outcome_class'),
        (len(doc) - 1, 'n'),            # 末尾那个 } 属于键 n
        (len(doc) + 5, '(顶层之外)'),   # 文档之后：栈已清空
    ]
    for pos, want in cases:
        got = enclosing_key(doc, pos)
        if got != want:
            raise AssertionError('扫描器自检失败：断点 %d 处应为 %r，实际 %r'
                                 % (pos, want, got))
    print('扫描器自检通过（%d 个已知断点，路径全对）' % len(cases))


def local_key(text: str, pos: int) -> str:
    """断点**前面最近的**一个 `"键":`，只报这个。

    为什么不报完整字段路径：.txt 是断点前后各 260 字的**切片**，
    起点落在某个字符串中间，扫描器一上来就处在错误状态里，
    它算出来的路径是假的（实测把 `sha256` 报成 `profiles.retention.keep`）。

    局部事实是可靠的：断点前若干个 token 确实是模型吐出来的原文。
    """
    head = text[:pos]
    hits = list(KEY_SPOT.finditer(head))
    if not hits:
        return '(前面 260 字内没有键)'
    last = hits[-1]
    ctx = head[max(0, last.start() - 24):last.end()].replace('\n', ' ')
    return '"%s"  ←  …%s…' % (last.group(1), ctx)


def main() -> int:
    self_check()
    index = json.loads(INDEX.read_text(encoding='utf-8'))
    by_round = {r['round']: r for r in index['failures']}

    rows = []
    for p in sorted(EVAL.glob('defect-captures-r*.txt')):
        m = re.search(r'-r(\d+)\.txt$', p.name)
        if not m:
            continue
        rec = by_round.get(int(m.group(1)))
        if not rec:
            rows.append((p.name, '索引里没有这一轮', '-', '-', '-', 0))
            continue
        raw = p.read_text(encoding='utf-8')
        if MARK not in raw:
            continue
        mpos = raw.find(MARK)
        text = raw.replace(MARK, '')
        total = rec['chars']
        where = ('尾部·后面还有 %d 字符' % rec['from_end']
                 if rec['from_end'] <= TAIL_WINDOW
                 else '中段·后面还有 %d 字符（%.0f%%）'
                      % (rec['from_end'], 100.0 * rec['from_end'] / total))
        rows.append((p.name, rec['message'], '@%d' % rec['error_pos'],
                     local_key(text, mpos), where, total))

    lines = ['=' * 100,
             '断点位置与正在写的字段（真扫描器 + 全文元数据）',
             '=' * 100,
             '位置数字取自 %s 的**全文**元数据；.txt 只用于看形态。' % INDEX.name,
             '-' * 100,
             '%-26s %-34s %-9s %-46s %s'
             % ('样本', 'json 报错（全文口径）', '断点', '断点前最近的键', '位置形态'),
             '-' * 100]
    for r in rows:
        lines.append('%-26s %-34s %-9s %-46s %s (全文 %d)'
                     % (r[0], r[1][:34], r[2], r[3][:46], r[4], r[5]))
    tail = sum(1 for r in rows if r[4].startswith('尾部'))
    mid = sum(1 for r in rows if r[4].startswith('中段'))
    lines += ['',
              '停在尾部 %d 份；文档中段失步 %d 份' % (tail, mid),
              '',
              '判据：TAIL_WINDOW=%d，即 from_end <= %d 算「停在尾部」。' % (TAIL_WINDOW, TAIL_WINDOW),
              '',
              '**这里不报完整字段路径。** .txt 是 ±260 字切片，起点落在字符串中间，',
              '扫描器从错误状态起步，算出的路径是假的（曾把 sha256 报成 profiles.retention.keep）。',
              '要拿真路径，下一轮抓取必须存**全文**。',
              '',
              'scan_to_seam 本身有 self_check()（5 个已知断点，路径全对），',
              '它对**完整文档**有效，可留给下一轮全文抓取用。']
    (EVAL / 'seam-path.txt').write_text('\n'.join(lines), encoding='utf-8')
    print('\n'.join(lines))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
