"""Synthetic frozen evidence and user-entered review-note regressions."""
from http.client import HTTPConnection
import io
import json
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib import error, request
import zipfile

from .deliverables import Deliverables
from .engine import inspect_documents
from .evaluations import session_experiment, session_review
from .packages import FusionError, digest
from .reviews import EvidenceReviews, read_file
from .server import MAX_BODY, Workspace, make_server
from .test_collision import selected_documents
from .test_deliverables import write_synthetic_deliverable

ARTIFACT = 'synthetic-skill-v0-1-0'
HOSTILE = '<img src=x onerror="window.reviewXss=1">'


def write_synthetic_review(root, deliverables_root):
    root, deliverables_root = Path(root), Path(deliverables_root)
    root.mkdir(parents=True, exist_ok=True)
    manifest_path = deliverables_root / (ARTIFACT + '.json')
    if not manifest_path.exists():
        write_synthetic_deliverable(deliverables_root)
    save_json = session_experiment.save_json
    tasks_path, packet_path = root / 'tasks.json', root / 'packet.json'
    save_json(tasks_path, {'scoring': {'synthetic': 'Five dimensions; frozen before fixture responses.'}, 'tasks': [
        {'id': f'A{index:02d}', 'name': f'Synthetic task {index}', 'input': 'Synthetic learner task ' + str(index),
         'required_observations': ['Identify observed evidence'], 'failure_conditions': ['Synthetic prohibited claim']}
        for index in range(1, 7)]})
    save_json(packet_path, inspect_documents(selected_documents('# Synthetic A\n' + HOSTILE + '\n'), ''))
    skill, variants, experiment = root / 'skill', root / 'variants', root / 'experiment'
    with zipfile.ZipFile(deliverables_root / (ARTIFACT + '.zip')) as archive:
        for name in archive.namelist():
            if name.endswith('/'):
                continue
            destination = skill / name.removeprefix('synthetic-skill/')
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(archive.read(name))
    for variant in ('without-a', 'without-b'):
        folder = variants / variant
        folder.mkdir(parents=True)
        (folder / 'SKILL.md').write_text('# Synthetic ablation ' + variant, encoding='utf-8')
    protocol = session_experiment.prepare(packet_path, tasks_path, skill, variants, experiment)
    for trial in protocol['trials']:
        folder = experiment / 'trials' / trial['id']
        response = f'Synthetic original {trial["id"]} for {trial["task"]}.\n{HOSTILE}\nObserved evidence only.\n'
        (folder / 'response.md').write_bytes(response.encode('utf-8'))
        save_json(folder / 'run.json', {'status': 'completed', 'material_code_executed': False,
                                      'read_files': ['input.md'] + [entry['path'] for entry in trial['materials']]})
    raw = session_experiment.collect(experiment)
    rows = {row['id']: row for row in raw['runs']}
    session_review.prepare(experiment, tasks_path)
    mapping = json.loads((experiment / 'review/mapping-private.json').read_text(encoding='utf-8'))
    source = next(trial for trial in protocol['trials'] if trial['arm'] == 'A_only')['materials'][0]
    for task_id, labels in mapping.items():
        folder = experiment / 'review' / task_id
        payload = json.loads((folder / 'input.json').read_text(encoding='utf-8'))
        payload['source_excerpt'] = 'Synthetic fixture only; no real customer material.'
        payload['source_windows'] = [{'path': source['path'], 'material_sha256': source['sha256'],
                                      'numbered_excerpt': '1: # Synthetic A\n2: ' + HOSTILE}]
        save_json(folder / 'input.json', payload)
        judgments = []
        for label, identity in labels.items():
            row = rows[identity]
            failed = row['arm'] == 'fusion' and task_id in {'A01', 'A05'}
            scores = [2] * 5 if task_id in {'A01', 'A02', 'A04'} else []
            if failed and scores:
                scores[0] = 0
            judgments.append({'label': label, 'scores': scores, 'dimension_reasons': ['Synthetic reason'] * len(scores),
                              'required': [{'index': 0, 'met': not failed, 'reason': 'Synthetic observation'}],
                              'failures': [], 'evidence_quotes': [row['response'].splitlines()[0]], 'uncertainties': []})
        save_json(folder / 'review.json', {'reviewer_type': 'independent_model_not_human', 'task_id': task_id, 'judgments': judgments})
    report = session_review.summarize(experiment, tasks_path)
    published_path = deliverables_root / (ARTIFACT + '-evidence.json')
    extras = json.loads(published_path.read_text(encoding='utf-8'))
    save_json(published_path, {**extras, **report, 'limitations': report['limitations'] + ['Synthetic published addendum.']})
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    manifest['evidence'].update({'task_count': 6, 'arm_count': 7, 'run_count': 42,
                                 'comparison': [{'arm': arm, **report['summary_by_arm'][arm]} for arm in session_experiment.ARMS]})
    save_json(manifest_path, manifest)
    return {ARTIFACT: (experiment, tasks_path)}


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.deliverables = Deliverables(self.root / 'deliverables')
        self.registry = write_synthetic_review(self.root / 'frozen', self.deliverables.root)
        self.experiment, self.tasks_path = self.registry[ARTIFACT]
        self.reviews = EvidenceReviews(self.deliverables, self.registry)

    def note_body(self):
        detail = self.reviews.load(ARTIFACT)
        rows = {row['arm']: row for row in detail['tasks']['A01']['runs']}
        return {'id': ARTIFACT, 'task': 'A01', 'evidence_sha256': detail['evidence_sha256'],
                'left': rows['fusion']['id'], 'right': rows['A_only']['id'], 'decision': 'needs_more_evidence',
                'reason': 'Synthetic reviewer needs additional source evidence.', 'confirmed': True,
                'quote_left': rows['fusion']['response'].splitlines()[0], 'quote_right': rows['A_only']['response'].splitlines()[0]}

    def test_original_answers_sources_and_downloadable_zip_are_bound(self):
        index = self.reviews.list()
        self.assertEqual(index['invalid_count'], 0)
        self.assertEqual(len(index['experiments'][0]['tasks']), 6)
        self.assertNotIn('Synthetic original', json.dumps(index))
        detail = self.reviews.load(ARTIFACT)
        self.assertEqual(sum(len(task['runs']) for task in detail['tasks'].values()), 42)
        self.assertFalse(detail['human_reviewed'])
        self.assertFalse(detail['value_verified'])
        self.assertEqual(detail['zip_sha256'], digest((self.deliverables.root / (ARTIFACT + '.zip')).read_bytes()))
        self.assertEqual(detail['evidence_sha256'], digest(self.deliverables.download(ARTIFACT, evidence=True).data))
        task = self.reviews.task(ARTIFACT, 'A01', detail['evidence_sha256'])
        self.assertEqual({row['arm'] for row in task['runs']}, set(session_experiment.ARMS))
        self.assertIn(HOSTILE, task['source_windows'][0]['numbered_excerpt'])
        self.assertTrue(all(HOSTILE in row['response'] for row in task['runs']))
        self.assertFalse(next(row for row in task['runs'] if row['arm'] == 'fusion')['passed_by_model_reviewer'])
        self.assertNotIn(str(self.root), json.dumps(task))

    def test_reading_and_notes_never_write_execute_call_model_or_promote_acceptance(self):
        body = self.note_body()
        before = {path: digest(path.read_bytes()) for path in self.root.rglob('*') if path.is_file()}
        with patch.object(Path, 'write_bytes') as write_bytes, patch.object(Path, 'write_text') as write_text, \
                patch('subprocess.Popen') as execute, patch('app.fusion.engine.request_model') as model:
            self.reviews.list()
            note = self.reviews.note(body)
        for operation in (write_bytes, write_text, execute, model):
            operation.assert_not_called()
        self.assertEqual(note['scope'], 'one_task_two_answers')
        self.assertEqual(note['reviewer_type'], 'user_entered_not_identity_verified')
        self.assertFalse(note['human_acceptance'])
        self.assertFalse(note['value_verified'])
        self.assertEqual(len(note['quotes']), 2)
        self.assertEqual(before, {path: digest(path.read_bytes()) for path in self.root.rglob('*') if path.is_file()})

    def test_tampered_or_missing_frozen_files_are_rejected_without_path_leaks(self):
        paths = [self.tasks_path, self.experiment / 'protocol.json', self.experiment / 'raw-results.json',
                 self.experiment / 'evidence-report.json', self.experiment / 'review/mapping-private.json',
                 self.experiment / 'review/A01/input.json', self.experiment / 'review/A01/review.json',
                 self.experiment / 'review/A01/instruction.md', self.experiment / 'trials/T01/input.md',
                 self.experiment / 'trials/T01/response.md', self.experiment / 'trials/T01/run.json',
                 self.experiment / 'trials/T01/manifest.json', next(self.experiment.glob('trials/*/materials/**/SKILL.md')),
                 self.deliverables.root / (ARTIFACT + '.zip'), self.deliverables.root / (ARTIFACT + '-evidence.json')]
        for path in paths:
            content = path.read_bytes()
            with self.subTest(file=path.name):
                try:
                    path.write_bytes(b'TAMPERED_SYNTHETIC')
                    with self.assertRaises(FusionError) as raised:
                        self.reviews.load(ARTIFACT)
                    self.assertNotIn(str(self.root), str(raised.exception))
                    self.assertEqual(self.reviews.list(), {'experiments': [], 'invalid_count': 1})
                finally:
                    path.write_bytes(content)
        missing = self.experiment / 'trials/T01/response.md'
        missing.unlink()
        with self.assertRaises(FusionError):
            self.reviews.load(ARTIFACT)

    def test_stale_report_rejects_both_task_and_note(self):
        body = self.note_body()
        published = self.deliverables.root / (ARTIFACT + '-evidence.json')
        report = json.loads(published.read_text(encoding='utf-8'))
        report['additional_limitation'] = 'Synthetic evidence has changed.'
        session_experiment.save_json(published, report)
        with self.assertRaisesRegex(FusionError, '报告已变化'):
            self.reviews.task(ARTIFACT, 'A01', body['evidence_sha256'])
        with self.assertRaisesRegex(FusionError, '报告已变化'):
            self.reviews.note(body)

    def test_note_requires_explicit_confirmation_distinct_answers_and_exact_quotes(self):
        body = self.note_body()
        for change, message in [({'confirmed': False}, '勾选确认'), ({'confirmed': 1}, '勾选确认'),
                                ({'decision': 'verified'}, '请选择'), ({'reason': ' '}, '人工理由'),
                                ({'reason': '文' * 6001}, '人工理由'), ({'left': body['right']}, '不同'),
                                ({'right': '../secret'}, '不同'), ({'quote_left': 'Invented'}, '左侧引文'),
                                ({'quote_right': ''}, '右侧引文'), ({'quote_left': 'x' * 2001}, '左侧引文'),
                                ({'human_acceptance': True}, '字段')]:
            with self.subTest(change=next(iter(change))), self.assertRaisesRegex(FusionError, message):
                self.reviews.note({**body, **change})
        for decision in ('agree_with_model', 'disagree_with_model', 'needs_more_evidence'):
            self.assertFalse(self.reviews.note({**body, 'decision': decision})['value_verified'])

    def test_registration_traversal_and_reparse_points_fail_closed(self):
        for identity in ('../secret', 'not-registered', [], None):
            with self.subTest(identity=identity), self.assertRaises(FusionError):
                self.reviews.load(identity)
        for name in ('../secret', '/secret', 'trials/../../secret', '.env'):
            with self.subTest(name=name), self.assertRaises(FusionError):
                read_file(self.experiment, name)
        original = Path.lstat
        for target in (self.experiment, self.experiment / 'trials/T01/response.md', self.experiment / 'review'):
            def marked(path):
                info = original(path)
                if path == target:
                    return SimpleNamespace(**{key: getattr(info, key) for key in ('st_mode', 'st_size', 'st_nlink',
                                           'st_dev', 'st_ino', 'st_mtime_ns', 'st_ctime_ns')}, st_file_attributes=0x400)
                return info
            with self.subTest(target=target.name), patch.object(Path, 'lstat', marked), self.assertRaises(FusionError):
                self.reviews.load(ARTIFACT)

    def test_fabricated_source_window_rejected_even_with_consistent_review_hashes(self):
        path = self.experiment / 'review/A01/input.json'
        payload = json.loads(path.read_text(encoding='utf-8'))
        payload['source_windows'][0]['numbered_excerpt'] = '2: Fabricated source quote'
        session_experiment.save_json(path, payload)
        report = session_review.summarize(self.experiment, self.tasks_path)
        session_experiment.save_json(self.deliverables.root / (ARTIFACT + '-evidence.json'), report)
        with self.assertRaises(FusionError):
            self.reviews.load(ARTIFACT)

    def test_download_pack_cannot_be_substituted_even_with_valid_zip_manifest(self):
        manifest, archive, _report = self.deliverables._load(ARTIFACT)
        with zipfile.ZipFile(io.BytesIO(archive)) as source:
            files = {entry.filename: source.read(entry) for entry in source.infolist() if not entry.is_dir()}
        files['synthetic-skill/SKILL.md'] = b'# Another valid synthetic skill, not the tested package.\n'
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as output:
            for name, content in files.items():
                output.writestr(name, content)
        data = buffer.getvalue()
        manifest.update({'sha256': digest(data), 'size_bytes': len(data),
                         'files': [{'path': name, 'sha256': digest(content)} for name, content in files.items()]})
        (self.deliverables.root / (ARTIFACT + '.zip')).write_bytes(data)
        session_experiment.save_json(self.deliverables.root / (ARTIFACT + '.json'), manifest)
        self.assertEqual(self.deliverables.list()['invalid_count'], 0)
        with self.assertRaises(FusionError):
            self.reviews.load(ARTIFACT)

    def test_authenticated_api_accepts_no_caller_paths(self):
        workspace = Workspace(deliverables_root=self.deliverables.root, review_experiments=self.registry)
        host = make_server(0, workspace)
        worker = threading.Thread(target=host.serve_forever, kwargs={'poll_interval': .01}, daemon=True)
        worker.start()
        origin = f'http://127.0.0.1:{host.server_port}'
        def post(route, body, token=True):
            headers = {'Content-Type': 'application/json', 'Origin': origin}
            if token:
                headers['X-Spark-Token'] = workspace.token
            return request.urlopen(request.Request(origin + '/api/' + route, json.dumps(body).encode(), headers), timeout=10)
        try:
            for route in ('reviews', 'reviews/task', 'reviews/note'):
                with self.subTest(route=route), self.assertRaises(error.HTTPError) as raised:
                    post(route, {}, token=False)
                self.assertEqual(raised.exception.code, 403)
            with post('reviews', {}) as response:
                self.assertIn('no-store', response.headers['Cache-Control'])
                self.assertEqual(len(json.load(response)['experiments']), 1)
            body = self.note_body()
            with post('reviews/task', {key: body[key] for key in ('id', 'task', 'evidence_sha256')}) as response:
                self.assertEqual(len(json.load(response)['runs']), 7)
            with post('reviews/note', body) as response:
                self.assertFalse(json.load(response)['human_acceptance'])
            for route, invalid in [('reviews', {'path': str(self.root)}), ('reviews/task', {**body, 'path': str(self.root)}),
                                   ('reviews/note', {**body, 'reason': 'x' * 6001})]:
                with self.subTest(route=route), self.assertRaises(error.HTTPError) as raised:
                    post(route, invalid)
                self.assertIn(raised.exception.code, (400, 413))
            connection = HTTPConnection('127.0.0.1', host.server_port, timeout=10)
            try:
                connection.putrequest('POST', '/api/reviews/note')
                for key, value in {'Content-Type': 'application/json', 'Content-Length': str(MAX_BODY + 1),
                                   'Origin': origin, 'X-Spark-Token': workspace.token}.items():
                    connection.putheader(key, value)
                connection.endheaders()
                self.assertEqual(connection.getresponse().status, 413)
            finally:
                connection.close()
        finally:
            host.shutdown()
            host.server_close()
            worker.join(timeout=2)


if __name__ == '__main__':
    unittest.main()
