"""变异验证：`wire_schema()` 摘多了 / 摘少了 / 不纯，门禁**必须变红**。

    python tools/mutate-wire-schema.py

「全过」不是证据，「在坏代码上变红」才是。
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')
ROOT = Path(__file__).resolve().parents[1]
CONTRACT = ROOT / 'app' / 'fusion' / 'contract.py'
ENGINE = ROOT / 'app' / 'fusion' / 'engine.py'
TESTS = 'app/fusion/test_wire_schema.py'

MUTATIONS = [
    # (文件, 名字, 原样, 换成, 必须变红的测试)
    (CONTRACT, 'wire 侧保留 sha256（摘除逻辑整个失效）',
     "    if isinstance(props, dict) and EVIDENCE_KEYS <= set(props) \\\n"
     "            and 'sha256' in props:",
     "    if False:",
     'test_wire_drops_sha256_from_every_evidence_node'),

    (CONTRACT, '只摘 properties 不摘 required（模型仍被要求写）',
     "        props.pop('sha256')\n"
     "        if isinstance(out.get('required'), list):\n"
     "            out['required'] = [f for f in out['required'] if f != 'sha256']",
     "        props.pop('sha256')",
     'test_wire_drops_sha256_from_every_evidence_node'),

    (CONTRACT, '把验收侧也摘了（本地填的值没人校验了）',
     "def wire_schema():\n",
     "def wire_schema():\n    RESULT_SCHEMA.clear()\n",
     'test_validation_schema_still_requires_sha256'),

    # ⚠️ 原先这里写的是「把 deepcopy 去掉」。实测 `_strip_local_filled`
    # **本来就是非破坏性的**（逐层新建 dict），deepcopy 只是防御性冗余，
    # 所以那条变异**没制造缺陷**——门禁没瞎，是变异无效。
    # 现在换成一条**真会原地改**的变异。
    (CONTRACT, 'wire_schema 真的原地改 RESULT_SCHEMA',
     "    return _strip_local_filled(deepcopy(RESULT_SCHEMA))",
     "    RESULT_SCHEMA['properties']['candidates']['items']['properties']"
     "['contribution_a']['properties']['evidence']['items']['properties']"
     ".pop('sha256')\n"
     "    return _strip_local_filled(RESULT_SCHEMA)",
     'test_wire_schema_is_pure'),

    (ENGINE, 'engine 又发回了 RESULT_SCHEMA（矛盾回归）',
     "    system = SYSTEM + canonical(wire_schema())",
     "    system = SYSTEM + canonical(RESULT_SCHEMA)",
     'test_prompt_no_longer_demands_a_field_it_forbids'),
]


def run_tests():
    r = subprocess.run([sys.executable, '-m', 'pytest', TESTS, '-q',
                        '--no-header', '--tb=line'],
                       cwd=ROOT, capture_output=True, encoding='utf-8',
                       errors='replace')
    return r.returncode, (r.stdout or '') + (r.stderr or '')


def main() -> int:
    saved = {p: p.read_text(encoding='utf-8') for p in
             {CONTRACT, ENGINE}}
    rc, out = run_tests()
    print('基线（未变异）：rc=%d  %s' % (rc, out.strip().splitlines()[-1]))
    if rc != 0:
        print('**基线就不是绿的，变异验证无从谈起。**')
        return 1

    ok, missed = [], []
    for path, name, before, after, node in MUTATIONS:
        src = saved[path]
        if before not in src:
            print('  !! 变异未生效（找不到原串）：%s' % name)
            missed.append(name + '（变异未生效）')
            continue
        path.write_text(src.replace(before, after, 1), encoding='utf-8')
        try:
            vrc, vout = run_tests()
        finally:
            path.write_text(src, encoding='utf-8')
        if node in vout and ('FAILED' in vout or 'Error' in vout):
            ok.append(name)
            print('  CAUGHT  %-46s %s 变红' % (name, node))
        elif vrc == 0:
            missed.append(name)
            print('  MISSED  %-46s **全绿——门禁瞎了，或变异没制造缺陷**' % name)
        else:
            missed.append(name)
            print('  红错地方 %-44s %s 没红' % (name, node))

    rc, out = run_tests()
    print('\n还原后复跑：rc=%d  %s' % (rc, out.strip().splitlines()[-1]))
    if rc != 0:
        print('**还原后不绿——脚本破坏了源码，必须查。**')
        return 1
    print('抓回 %d / %d' % (len(ok), len(MUTATIONS)))
    if missed:
        print('未抓回：%s' % '、'.join(missed))
    return 1 if missed else 0


if __name__ == '__main__':
    raise SystemExit(main())