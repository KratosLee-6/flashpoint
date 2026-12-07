import tempfile
import unittest
from pathlib import Path

from app.fusion.slices import (
    build_composition_graph,
    parent_symbol_whitelist,
    slice_manifest,
    run_slice_grader,
    validate_slice_spec,
    verify_manifest,
)


BASE = {
    'id': 'gate-v1',
    'kind': 'gate',
    'problem': '只验证一条证据门禁',
    'success_criterion': '正确事件通过，错误事件阻断',
    'artifact_paths': ['signal_audit.py'],
    'interface_contract': {'entrypoint': 'evaluate_events(events)'},
    'acceptance_checks': ['valid event', 'invalid hash', 'input unchanged'],
}


class SliceSpecTests(unittest.TestCase):
    def test_normalizes_and_rejects_unsafe_contracts(self):
        got = validate_slice_spec(dict(BASE, artifact_paths=['signal_audit.py', 'signal_audit.py']))
        self.assertEqual(got['artifact_paths'], ['signal_audit.py'])
        with self.assertRaises(ValueError):
            validate_slice_spec(dict(BASE, artifact_paths=['../escape.py']))
        with self.assertRaises(ValueError):
            validate_slice_spec(dict(BASE, kind='unknown'))
        with self.assertRaises(ValueError):
            validate_slice_spec(dict(BASE, acceptance_checks=[]))

    def test_manifest_hash_detects_tampering(self):
        manifest = slice_manifest(
            BASE,
            selected_files=[{'path': 'SKILL.md', 'sha256': 'a', 'role': 'entry'}],
            parent_evidence=[{'parent': 'A', 'path': 'SKILL.md', 'start_line': 1,
                              'end_line': 2, 'sha256': 'a', 'quote': 'step'}],
            symbols=['evaluate_events'], fixture_names=['input.json'])
        self.assertEqual(verify_manifest(manifest)['manifest_sha256'], manifest['manifest_sha256'])
        tampered = dict(manifest, symbol_whitelist=['invented'])
        with self.assertRaises(ValueError):
            verify_manifest(tampered)

    def test_symbol_whitelist_is_static_and_bounded(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'mod.py').write_text(
                'class Ledger: pass\n\ndef evaluate(events): return events\n\n'
                'raise RuntimeError("must not execute")\n', encoding='utf-8')
            names = parent_symbol_whitelist(root)
        self.assertEqual(names, ['Ledger', 'evaluate'])


class BindCandidateManifestTests(unittest.TestCase):
    """Phase 3 绑定助手：服务端/CLI 共用；绑定身份只由服务端计算。"""

    RESULT = {'result': {'candidates': [
        {'orientation': 'C', 'title': '独立候选', 'relationship': 'independent_new_skill'},
        {'orientation': 'A', 'title': '派生候选', 'relationship': 'derived_from_parents'},
    ]}}

    def test_binds_independent_candidate_with_computed_identity(self):
        from app.fusion.slices import bind_candidate_manifest
        manifest = bind_candidate_manifest('a' * 64, self.RESULT, 'C', BASE,
                                           ['input.json'])
        self.assertEqual(manifest['packet_sha256'], 'a' * 64)
        self.assertEqual(manifest['candidate_orientation'], 'C')
        self.assertEqual(manifest['candidate_title'], '独立候选')
        verify_manifest(manifest, require_binding=True)

    def test_rejects_derived_candidates_instead_of_faking_evidence(self):
        from app.fusion.slices import bind_candidate_manifest
        # 派生候选必须由服务端复制已核验证据——客户端不带证据/符号时拒绝。
        with self.assertRaises(ValueError):
            bind_candidate_manifest('a' * 64, self.RESULT, 'A', BASE)

    def test_binds_derived_candidate_with_server_computed_evidence(self):
        from app.fusion.slices import bind_candidate_manifest
        ref = lambda parent: {'parent': parent, 'path': 'SKILL.md', 'sha256': 'b' * 64,
                              'start_line': 1, 'end_line': 1, 'quote': '# Teaching instructions'}
        derived = {'result': {'candidates': [
            {'orientation': 'C', 'title': '派生候选', 'relationship': 'derived_from_parents',
             'contribution_a': {'kind': 'way_of_working', 'mechanism': 'm', 'evidence': [ref('A')]},
             'contribution_b': {'kind': 'way_of_working', 'mechanism': 'm', 'evidence': [ref('B')]}}]}}
        manifest = bind_candidate_manifest('a' * 64, derived, 'C', BASE,
                                           parent_evidence=[ref('A'), ref('B')],
                                           symbols=['evaluate_events'])
        self.assertEqual([e['parent'] for e in manifest['parent_evidence']], ['A', 'B'])
        self.assertEqual(manifest['symbol_whitelist'], ['evaluate_events'])
        verify_manifest(manifest, require_binding=True)
        # 双侧派生缺一侧证据 → 拒绝。
        with self.assertRaises(ValueError):
            bind_candidate_manifest('a' * 64, derived, 'C', BASE,
                                    parent_evidence=[ref('A')], symbols=['x'])
        # 客户端给独立切片塞父包证据 → 拒绝。
        with self.assertRaises(ValueError):
            bind_candidate_manifest('a' * 64, self.RESULT, 'C', BASE,
                                    parent_evidence=[ref('A')], symbols=['x'])

    def test_binds_novel_extension_with_subset_evidence(self):
        from app.fusion.slices import bind_candidate_manifest
        ref = lambda parent: {'parent': parent, 'path': 'SKILL.md', 'sha256': 'b' * 64,
                              'start_line': 1, 'end_line': 1, 'quote': 'q'}
        novel = {'result': {'candidates': [
            {'orientation': 'C', 'title': '延伸候选', 'relationship': 'novel_extension',
             'contribution_a': {'kind': 'way_of_working', 'mechanism': 'm', 'evidence': [ref('A')]},
             'contribution_b': {'kind': 'not_used', 'mechanism': 'm', 'evidence': []}}]}}
        manifest = bind_candidate_manifest('a' * 64, novel, 'C', BASE,
                                           parent_evidence=[ref('A')], symbols=['x'])
        self.assertEqual([e['parent'] for e in manifest['parent_evidence']], ['A'])
        # 证据侧超出声明借用侧 → 拒绝。
        with self.assertRaises(ValueError):
            bind_candidate_manifest('a' * 64, novel, 'C', BASE,
                                    parent_evidence=[ref('A'), ref('B')], symbols=['x'])

    def test_symbols_from_texts_is_static(self):
        from app.fusion.slices import symbols_from_texts
        self.assertEqual(symbols_from_texts(['def a(): pass\n\nX = 1\n',
                                             'class B: pass\n\nraise RuntimeError("no")']),
                         ['B', 'X', 'a'])

    def test_rejects_fixture_names_colliding_with_artifacts(self):
        from app.fusion.slices import bind_candidate_manifest
        with self.assertRaises(ValueError):
            bind_candidate_manifest('a' * 64, self.RESULT, 'C', BASE,
                                    ['signal_audit.py'])

    def test_cli_slice_bind_writes_bound_manifest(self):
        import json as _json
        from app.fusion.__main__ import main as cli_main
        from app.fusion.engine import prepare
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            a, b = root / 'a', root / 'b'
            for p in (a, b):
                p.mkdir()
                (p / 'SKILL.md').write_text('# Teaching instructions\n', encoding='utf-8')
            packet = prepare(a, b, 'synthetic slice bind')
            packet_path, result_path, spec_path, out_path = (
                root / name for name in ('packet.json', 'result.json', 'spec.json', 'out.json'))
            packet_path.write_text(_json.dumps(packet), encoding='utf-8')
            result_path.write_text(_json.dumps(self.RESULT), encoding='utf-8')
            spec_path.write_text(_json.dumps(BASE), encoding='utf-8')
            rc = cli_main(['slice-bind', '--packet', str(packet_path), '--result', str(result_path),
                           '--orientation', 'C', '--spec', str(spec_path),
                           '--fixture', 'input.json', '--out', str(out_path)])
            self.assertEqual(rc, 0)
            manifest = _json.loads(out_path.read_text(encoding='utf-8'))
            self.assertEqual(manifest['candidate_title'], '独立候选')
            self.assertEqual(manifest['packet_sha256'], packet['sha256'])
            verify_manifest(manifest, require_binding=True)
            # 已存在即拒绝（x 模式纪律）。
            rc = cli_main(['slice-bind', '--packet', str(packet_path), '--result', str(result_path),
                           '--orientation', 'C', '--spec', str(spec_path), '--out', str(out_path)])
            self.assertEqual(rc, 2)


GRADER = '''import importlib.util, pathlib, sys
p = pathlib.Path(sys.argv[1]) / "slice.py"
s = importlib.util.spec_from_file_location("slice_impl", p)
m = importlib.util.module_from_spec(s)
sys.modules[s.name] = m
s.loader.exec_module(m)
out = m.evaluate([1, 2])
print("[CHECK] PASS output" if out == 3 else "[CHECK] FAIL output")
print("[CHECK] PASS contract" if callable(m.evaluate) else "[CHECK] FAIL contract")
sys.exit(0 if out == 3 and callable(m.evaluate) else 1)
'''


class SliceGraderTests(unittest.TestCase):
    def setUp(self):
        self.manifest = slice_manifest(BASE, fixture_names=['input.json'])

    def test_missing_package_is_not_a_behavior_zero(self):
        result = run_slice_grader(Path('missing-slice-dir'), GRADER, self.manifest)
        self.assertEqual(result['status'], 'generated_missing')

    def test_reference_and_bad_implementations_are_distinct(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'slice.py').write_text('def evaluate(values): return sum(values)\n', encoding='utf-8')
            good = run_slice_grader(root, GRADER, self.manifest)
            self.assertEqual(good['status'], 'behavior_passed')
            self.assertEqual(good['score'], 1.0)
            (root / 'slice.py').write_text('def evaluate(values): return 0\n', encoding='utf-8')
            bad = run_slice_grader(root, GRADER, self.manifest)
            self.assertEqual(bad['status'], 'behavior_failed')
            self.assertLess(bad['score'], 1.0)


class CompositionGraphTests(unittest.TestCase):
    def test_shared_axes_create_candidate_without_semantic_claim(self):
        a = {'source_sha256': 'a', 'profile': {'has': ['steps', 'checks']}}
        b = {'source_sha256': 'b', 'profile': {'has': ['checks', 'constraints']}}
        graph = build_composition_graph(a, b)
        self.assertEqual(graph['shared_axes'], ['checks'])
        self.assertEqual(graph['edges'], [])
        self.assertFalse(graph['semantic_verified'])

        b['profile']['has'].append('steps')
        graph = build_composition_graph(a, b)
        self.assertEqual(len(graph['edges']), 1)
        self.assertEqual(graph['edges'][0]['relation'], 'adapter_required')
        self.assertEqual(graph['edges'][0]['status'], 'candidate')
        self.assertFalse(graph['edges'][0]['semantic_verified'])


if __name__ == '__main__':
    unittest.main()
