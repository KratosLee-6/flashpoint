"""变异验证：故意破坏 `carrier='tool'` 的实现，确认测试**会变红**。

    python tools/mutate-tool-carrier.py

「全过」不是证据，「在坏代码上变红」才是。
本脚本改坏实现 → 跑 `test_tool_carrier.py` → 要求指定测试变红 →
还原并复跑 → 要求全绿。任何一步不符就报 MISSED / BROKEN。

**变异没生效必须硬失败**：把源码字符串替换上去之后若原文还在，
说明这次什么都没测——记成 MISSED 是记账错误，真实情况是「根本没测」。

## 第一版就踩了这个坑，值得写下来

「偷偷加兜底」那条变异最初写成只把 `raw_json = args[0]` 改成
`raw_json = args[0] if args else reply['text']`。脚本报 MISSED，
看上去是「那条门禁是瞎的」。

**真相是那条变异是死代码**——它的上一行就是
`if not args: raise FusionError(...)`，没有 arguments 时早就抛了，
`args[0] if args` 里的 else 分支永远到不了。
门禁是好的，变异没生效。**如果照 MISSED 的字面结论走，
就会白白废掉一条好门禁**——这正是本项目栽过多次的记账错误。

所以真正的「偷偷加兜底」必须**同时拆掉守卫**：
把守卫和赋值整段换成一个带兜底的单行。
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')
ROOT = Path(__file__).resolve().parents[1]
ENGINE = ROOT / 'app' / 'fusion' / 'engine.py'
TESTS = 'app/fusion/test_tool_carrier.py'

#: (名字, 原样, 换成, 必须变红的测试 nodeid 后缀)
MUTATIONS = [
    ('结果改回读正文',
     "        raw_json = args[0]",
     "        raw_json = reply['text']",
     'test_payload_comes_from_arguments_not_body'),

    ('偷偷加兜底：拆掉守卫 + 拿不到 arguments 就读正文',
     "        if not args:\n"
     "            raise FusionError('function-call 承载下没有拿到 arguments——'\n"
     "                              '模型没有按 tool_choice 调用工具，不接受正文兜底')\n"
     "        raw_json = args[0]",
     "        raw_json = args[0] if args else reply['text']",
     'test_missing_arguments_is_rejected_and_never_falls_back_to_body'),

    ('tool_choice 退回 auto（不强制）',
     "        extra['tool_choice'] = {'type': 'function', 'function': {'name': RESULT_TOOL_NAME}}",
     "        extra['tool_choice'] = 'auto'",
     'test_request_carries_tools_and_forced_tool_choice'),

    ('截断也照收',
     "        if reply.get('truncated'):\n            raise FusionError('function-call 承载下输出被截断，无完整 arguments 可用')",
     "        if False:\n            raise FusionError('never')",
     'test_truncated_tool_call_is_rejected'),

    ('tool schema 不投影了，直接发原 schema',
     "        'parameters': strict_schema(),",
     "        'parameters': RESULT_SCHEMA,",
     'test_tool_schema_is_the_strict_projection'),
]


def run_tests() -> tuple:
    r = subprocess.run([sys.executable, '-m', 'pytest', TESTS, '-q',
                        '--no-header', '-x', '--tb=no'],
                       cwd=ROOT, capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr


def node_failed(output: str, node: str) -> bool:
    """只看这一条测试本身有没有红——不看别的。"""
    for line in output.splitlines():
        if node in line and ('FAILED' in line or 'AssertionError' in line):
            return True
    return False


def main() -> int:
    original = ENGINE.read_text(encoding='utf-8')
    rc, out = run_tests()
    print('基线（未变异）：rc=%d  %s' % (rc, out.strip().splitlines()[-1]))
    if rc != 0:
        print('**基线就不是绿的，变异验证无从谈起。**')
        return 1

    missed, broken, ok = [], [], []
    for name, before, after, node in MUTATIONS:
        if before not in original:
            print('  !! 变异未生效：找不到原串 %r（%s）' % (before[:50], name))
            missed.append(name + '（变异未生效）')
            continue
        ENGINE.write_text(original.replace(before, after, 1), encoding='utf-8')
        try:
            vrc, vout = run_tests()
        finally:
            ENGINE.write_text(original, encoding='utf-8')
        if node_failed(vout, node):
            ok.append(name)
            print('  CAUGHT  %-32s %s 变红' % (name, node))
        elif vrc == 0:
            missed.append(name)
            print('  MISSED  %-32s **全部仍然全绿——这条门禁是瞎的**' % name)
        else:
            broken.append(name)
            print('  红了但不是它  %-28s %s 变红，但 %s 没红' % (name, node, node))

    rc, out = run_tests()
    print('\n还原后复跑：rc=%d  %s' % (rc, out.strip().splitlines()[-1]))
    if rc != 0:
        print('**还原后不绿——脚本破坏了源码，必须查。**')
        return 1
    print('抓回 %d / %d' % (len(ok), len(MUTATIONS)))
    if missed:
        print('MISSED：%s' % '、'.join(missed))
    if broken:
        print('红错地方：%s' % '、'.join(broken))
    return 1 if (missed or broken) else 0


if __name__ == '__main__':
    raise SystemExit(main())
