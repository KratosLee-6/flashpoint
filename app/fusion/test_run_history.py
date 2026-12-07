import json, os, tempfile, unittest
from pathlib import Path

HISTORY_DIR = None


class RunHistoryTests(unittest.TestCase):
    """碰撞历史留档（2026-11-15）：每次真实模型 run 落一行统计 jsonl。

    用途：深层供应商漂移监测（installed-070-accept 结论——浅层探针测不出
    碰撞形状漂移，重试触发率/成功率时间序列从这份留档事后统计）。
    隐私纪律：只记模型/终态/耗时/契约失败标记，不记 goal/材料/包指纹。
    """

    def _run_failing_job(self):
        """用不存在的模型端点触发一次 run 失败（零真实网络）。"""
        from app.fusion.server import Workspace
        ws = Workspace()
        ws.packet = {'sha256': 'a' * 64}
        ws.running = True
        job = {'id': 'test-job', 'status': 'running', 'result': None, 'error': None}
        ws._run(ws.packet, job, 'http://127.0.0.1:1/v1/chat/completions',
                'drift-probe-model', 'key', None)
        return job

    def test_failed_run_appends_history_row(self):
        import os as _os
        tmp = tempfile.mkdtemp(prefix='run-history-')
        old = _os.environ.get('FLASHPOINT_HISTORY_DIR')
        _os.environ['FLASHPOINT_HISTORY_DIR'] = tmp
        try:
            job = self._run_failing_job()
            self.assertEqual(job['status'], 'failed')
            hist = Path(tmp) / 'collision-history.jsonl'
            self.assertTrue(hist.is_file(), '碰撞历史文件未落盘')
            rows = [json.loads(l) for l in hist.read_text(encoding='utf-8').splitlines() if l.strip()]
            self.assertEqual(len(rows), 1)
            row = rows[0]
            self.assertEqual(row['model'], 'drift-probe-model')
            self.assertEqual(row['status'], 'failed')
            self.assertIn('elapsed_seconds', row)
            self.assertIn('when', row)
            self.assertIn('contract_failed', row)
            # 隐私纪律：统计面之外的字段不得出现
            blob = json.dumps(row)
            for banned in ('goal', 'packet', 'sha256', 'endpoint'):
                self.assertNotIn(banned, blob, f'历史行不得携带 {banned}')
        finally:
            if old is None:
                _os.environ.pop('FLASHPOINT_HISTORY_DIR', None)
            else:
                _os.environ['FLASHPOINT_HISTORY_DIR'] = old

    def test_history_failure_is_silent(self):
        """留档写不下去（目录不可写等）不得影响碰撞主流程。"""
        import os as _os
        from app.fusion.server import Workspace, _append_run_history
        _os.environ['FLASHPOINT_HISTORY_DIR'] = 'X:\\\\definitely\\\\not\\\\writable\\\\path'
        try:
            # 不抛异常即通过
            _append_run_history('m', 'completed', 1.0, False)
        finally:
            _os.environ.pop('FLASHPOINT_HISTORY_DIR', None)


if __name__ == '__main__':
    unittest.main()
