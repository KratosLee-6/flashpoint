"""round-2g 冒烟：单次跑一遍「生成 → selftest → 判分 → 失败项回喂 → 再判分」。

    python tools/smoke_grader_rounds.py

**为什么先冒烟**：round-2g 要花 25 次生成 + 最多 50 次修复调用。链路如果有问题
（提示词写错、失败项没解析出来、哨兵传不过去），全量跑批就是 25 次打水漂。
这个脚本只跑一次，把每一环的读数打出来，人工确认后再开全量。

不写留档（不碰 evaluations/five-arm/ 下的任何文件）。
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tools'))

from app.fusion.materialize import failed_check_lines  # noqa: E402
import tools.five_arm as FA  # noqa: E402


def main() -> int:
    workroot = Path(ROOT / 'app/fusion/evaluations/five-arm'
                    / 'libai--anti-cheat-scoring-v4prograd2')
    grader_src = (workroot / 'grader.py').read_text(encoding='utf-8')
    task = json.loads((workroot / 'task.json').read_text(encoding='utf-8'))['task']
    result = json.loads((ROOT / 'app/fusion/evaluations/five-arm-source-deepseek.json')
                        .read_text(encoding='utf-8'))
    allowed = set(task['artifact_paths'])
    key = FA.load_key()
    if not key:
        print('缺密钥——先设 FLASHPOINT_API_KEY 或写 %LOCALAPPDATA%/flashpoint/api-key'
              % FA.__file__)
        return 2

    os.environ.setdefault('FLASHPOINT_ENDPOINT',
                          'https://api.deepseek.com/v1/chat/completions')
    os.environ.setdefault('FLASHPOINT_MODEL', 'deepseek-v4-pro')
    os.environ.setdefault('FLASHPOINT_MAX_TOKENS', '32768')
    os.environ.setdefault('FLASHPOINT_TIMEOUT', '900')
    FA.ENDPOINT = os.environ['FLASHPOINT_ENDPOINT']
    FA.MODEL = os.environ['FLASHPOINT_MODEL']
    FA.MAX_TOKENS = int(os.environ['FLASHPOINT_MAX_TOKENS'])
    FA.TIMEOUT = int(os.environ['FLASHPOINT_TIMEOUT'])

    arm = sys.argv[1] if len(sys.argv) > 1 else 'A_only'
    a_root, b_root = FA.locate('libai'), FA.locate('anti-cheat-scoring')
    a_text, _, _ = FA.lean_text(a_root, 30000)
    b_text, _, _ = FA.lean_text(b_root, 30000)
    plan = FA.arm_plan(arm, task, result, 'B', a_text, b_text)

    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp) / 'smoke'
        work.mkdir(parents=True)
        (work / 'grader.py').write_text(grader_src, encoding='utf-8')
        print('── 单次冒烟：arm=%s model=%s endpoint=%s' % (arm, FA.MODEL, FA.ENDPOINT),
              flush=True)
        rec = FA.run_once(arm, plan, allowed, work, key=key,
                          fix_rounds=2, grader_rounds=2)
        print()
        print('── 读数 ──')
        for k in ('outcome', 'score', 'selftest_exit', 'grader_exit', 'grader_failed',
                  'fix_rounds_used', 'grader_rounds_used', 'calls', 'elapsed'):
            print('  %-18s %s' % (k, rec.get(k)))
        gp = rec.get('grader_patches') or []
        print('  grader_patches    %d 轮' % len(gp))
        for i, p in enumerate(gp, 1):
            print('    第%d轮: applied=%s paths=%s' % (i, p.get('applied'), p.get('paths')))
            for f in (p.get('failed_before') or [])[:3]:
                print('      回喂: %s' % f[:100])
        print('  detail             %s' % (rec.get('grader_detail') or '')[:200])
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
