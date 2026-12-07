"""`app.fusion.jail` 的强制测试——受限执行边界的确定性判据，零模型调用。

    python -m unittest app.fusion.test_jail

## 守什么

- 退出码/输出如实带回；超时 `exit_code=None` + `timed_out=True`，不编造；
- 输出超过 64KB 只留尾部并标 `truncated`；
- 拒绝 reparse point（符号链接/junction）执行目录——能建符号链接的平台实测；
- `policy` 必须如实记录 `network_enforced=False`——不许伪装强沙箱。
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

from .jail import MAX_OUTPUT_BYTES, check_no_reparse, run_checked


class RunCheckedTests(unittest.TestCase):
    def test_exit_code_and_output_are_honest(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = run_checked([sys.executable, '-c', 'print("hello"); raise SystemExit(3)'],
                              cwd=tmp, timeout=30)
        self.assertEqual(run['exit_code'], 3)
        self.assertFalse(run['timed_out'])
        self.assertIn('hello', run['stdout'])
        self.assertEqual(run['policy']['network_enforced'], False,
                         '必须如实记录网络未被强制禁止')

    def test_timeout_is_reported_not_fabricated(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = run_checked([sys.executable, '-c', 'import time; time.sleep(30)'],
                              cwd=tmp, timeout=2)
        self.assertIsNone(run['exit_code'])
        self.assertTrue(run['timed_out'])

    def test_output_tail_is_capped_and_marked(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = run_checked([sys.executable, '-c',
                               'print("x" * %d)' % (MAX_OUTPUT_BYTES * 2)],
                              cwd=tmp, timeout=30)
        self.assertTrue(run['truncated'])
        self.assertLessEqual(len(run['stdout']), MAX_OUTPUT_BYTES)

    def test_rejects_missing_directory(self):
        with self.assertRaises(Exception):
            check_no_reparse(Path(tempfile.gettempdir()) / 'no-such-jail-dir-xyz')

    @unittest.skipUnless(sys.platform == 'win32', 'reparse point 试验仅 Windows')
    def test_rejects_reparse_point_directory(self):
        base = Path(tempfile.mkdtemp(prefix='jail-reparse-'))
        target = base / 'real'
        target.mkdir()
        link = base / 'link'
        try:
            os.symlink(target, link, target_is_directory=True)
        except OSError:
            self.skipTest('创建符号链接需要开发者模式/特权')
        try:
            with self.assertRaises(Exception):
                check_no_reparse(link)
        finally:
            import shutil
            shutil.rmtree(base, ignore_errors=True)


if __name__ == '__main__':
    unittest.main()
