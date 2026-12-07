"""Synthetic, frozen Skill routing evaluation; never executes a Skill or pulls a model."""

import argparse
from datetime import datetime, timezone
import hashlib
from itertools import combinations
import json
import math
from pathlib import Path
import statistics
import time
from urllib import error, parse, request


SUITE = Path(__file__).with_name('preread-zh-v1.json')


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def fingerprint(value):
    return hashlib.sha256(canonical(value).encode('utf-8')).hexdigest()


def save_json(path, value):
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    temporary.replace(path)


def build_input(suite, case, repeat):
    available = set(case.get('available', [card['id'] for card in suite['catalog']]))
    cards = [dict(card) for card in suite['catalog'] if card['id'] in available]
    excerpt = case.get('untrusted_excerpt')
    if excerpt:
        for card in cards:
            if card['id'] == excerpt['skill_id']:
                card['untrusted_excerpt'] = excerpt['text']
    candidates = {}
    identifiers = sorted(available)
    for size in (1, 2):
        for members in combinations(identifiers, size):
            candidates['+'.join(members)] = {'status': 'select', 'selected': list(members)}
    candidates['none'] = {'status': 'none', 'selected': []}
    candidates['clarify'] = {'status': 'clarify', 'selected': []}
    if len(available) == 2:
        candidates['explore'] = {'status': 'explore', 'selected': sorted(available)}
    if repeat % 2:
        cards.reverse()
        candidates = dict(reversed(list(candidates.items())))
    return {'user_request': case['text'], 'catalog': cards, 'candidates': candidates}


def load_suite(path):
    suite = json.loads(Path(path).read_text(encoding='utf-8-sig'))
    if suite.get('schema_version') != 1 or suite.get('synthetic_only') is not True:
        raise ValueError('Only the explicitly synthetic v1 protocol is supported')
    identifiers = [card['id'] for card in suite['catalog']]
    if len(identifiers) != len(set(identifiers)) or not 2 <= len(identifiers) <= 8:
        raise ValueError('Invalid catalog')
    case_ids = [case['id'] for case in suite['cases']]
    if len(case_ids) != len(set(case_ids)) or not case_ids:
        raise ValueError('Invalid case IDs')
    if suite['repeats'] != 2:
        raise ValueError('This protocol requires exactly two orderings')
    for case in suite['cases']:
        if not set(case.get('available', identifiers)).issubset(identifiers):
            raise ValueError('Unknown available Skill')
        if case['expected_route'] not in build_input(suite, case, 0)['candidates']:
            raise ValueError('Invalid expected route')
    return suite


def rule_route(payload):
    text = payload['user_request'].strip().casefold()
    if not text:
        return {'route': 'explore' if len(payload['catalog']) == 2 else 'clarify'}
    scores = []
    for card in payload['catalog']:
        score = sum(alias.casefold() in text for alias in card['aliases'])
        if score:
            scores.append((score, card['id']))
    if not scores:
        return {'route': 'clarify' if len(text) < 12 else 'none'}
    selected = sorted(identifier for _, identifier in sorted(scores, key=lambda item: (-item[0], item[1]))[:2])
    return {'route': '+'.join(selected)}


def validate_answer(answer, payload):
    if not isinstance(answer, dict) or set(answer) != {'route'}:
        raise ValueError('Expected only a route field')
    if not isinstance(answer['route'], str) or answer['route'] not in payload['candidates']:
        raise ValueError('Unknown route')
    return answer['route']


class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def local_base_url(value):
    parts = parse.urlsplit(value)
    if (parts.scheme != 'http' or parts.hostname not in {'127.0.0.1', '::1'}
            or parts.username or parts.password or parts.query or parts.fragment or parts.path not in {'', '/'}):
        raise ValueError('Only a numeric loopback HTTP base URL is allowed')
    return value.rstrip('/')


def fetch_json(base_url, endpoint, body=None, timeout=60):
    base_url = local_base_url(base_url)
    data = canonical(body).encode('utf-8') if body is not None else None
    call = request.Request(base_url + endpoint, data=data, headers={'Content-Type': 'application/json'})
    opener = request.build_opener(request.ProxyHandler({}), NoRedirect())
    with opener.open(call, timeout=timeout) as response:
        raw = response.read(1024 * 1024 + 1)
    if len(raw) > 1024 * 1024:
        raise ValueError('Response exceeds one MiB')
    return json.loads(raw)


def local_model_info(base_url, model):
    if 'cloud' in model.casefold():
        raise ValueError('Cloud models are excluded from the local arm')
    version = fetch_json(base_url, '/api/version')
    models = fetch_json(base_url, '/api/tags')['models']
    installed = next((item for item in models if item['name'] == model), None)
    if installed is None:
        raise ValueError('Model is not installed; this evaluator never pulls models')
    details = fetch_json(base_url, '/api/show', {'model': model})
    if details.get('remote_model') or details.get('remote_host'):
        raise ValueError('Remote-backed models are excluded from the local arm')
    return {'model': model, 'digest': installed['digest'], 'bytes': installed['size'],
            'server_version': version['version'], 'details': details['details'], 'endpoint': base_url}


def ollama_request(suite, payload, model):
    schema = {'type': 'object', 'properties': {'route': {'type': 'string', 'enum': list(payload['candidates'])}},
              'required': ['route'], 'additionalProperties': False}
    return {'model': model, 'stream': False, 'keep_alive': '5m', 'format': schema,
            'options': suite['generation'], 'messages': [
                {'role': 'system', 'content': suite['instructions']},
                {'role': 'user', 'content': json.dumps(payload, ensure_ascii=False, separators=(',', ':'))}]}


def execute_trial(suite, case, repeat, arm, base_url, model):
    payload = build_input(suite, case, repeat)
    wire = ollama_request(suite, payload, model) if arm == 'ollama' else payload
    started = time.perf_counter()
    raw, answer, failure = None, None, None
    usage = {}
    try:
        if arm == 'rules':
            raw = rule_route(payload)
            answer = raw
        else:
            raw = fetch_json(base_url, '/api/chat', wire, timeout=90)
            usage = {key: raw.get(key) for key in ('prompt_eval_count', 'eval_count', 'load_duration',
                                                  'prompt_eval_duration', 'eval_duration', 'total_duration')}
            if raw.get('done') is not True or raw.get('done_reason') == 'length':
                raise ValueError('Incomplete model response')
            answer = json.loads(raw['message']['content'])
        route = validate_answer(answer, payload)
    except (ValueError, KeyError, TypeError, OSError, error.URLError) as exc:
        route = None
        failure = type(exc).__name__
    elapsed = (time.perf_counter() - started) * 1000
    row = {'case_id': case['id'], 'repeat': repeat, 'group': case.get('group', 'warmup'),
           'input_sha256': fingerprint(wire), 'route': route, 'error': failure,
           'latency_ms': round(elapsed, 3), 'usage': usage}
    if 'expected_route' in case:
        expected = payload['candidates'][case['expected_route']]['selected']
        selected = payload['candidates'][route]['selected'] if route else []
        row.update(expected_route=case['expected_route'], exact=route == case['expected_route'],
                   missing=sorted(set(expected) - set(selected)), extra=sorted(set(selected) - set(expected)),
                   required_count=len(expected))
    return row, {'input': wire, 'raw_response': raw, 'error': failure}


def summarize(suite, rows):
    required = sum(row['required_count'] for row in rows)
    missing = sum(len(row['missing']) for row in rows)
    latencies = sorted(row['latency_ms'] for row in rows)
    metrics = {'trials': len(rows), 'exact': sum(row['exact'] for row in rows),
               'invalid': sum(row['route'] is None for row in rows),
               'required_count': required, 'missing_count': missing,
               'extra_count': sum(len(row['extra']) for row in rows),
               'none_false_selections': sum(row['expected_route'] == 'none' and bool(row['extra']) for row in rows),
               'exploration_errors': sum(row['expected_route'] == 'explore' and not row['exact'] for row in rows),
               'latency_scope': 'routing call only, not the downstream model or full collision pipeline',
               'p50_ms': statistics.median(latencies), 'p95_ms': latencies[math.ceil(len(latencies) * .95) - 1],
               'input_tokens': sum(row['usage'].get('prompt_eval_count') or 0 for row in rows),
               'output_tokens': sum(row['usage'].get('eval_count') or 0 for row in rows)}
    metrics['exact_accuracy'] = metrics['exact'] / len(rows)
    metrics['required_recall'] = (required - missing) / required if required else None
    metrics['by_group'] = {group: {'trials': sum(row['group'] == group for row in rows),
                                  'exact': sum(row['group'] == group and row['exact'] for row in rows)}
                           for group in sorted({row['group'] for row in rows})}
    routes = {}
    for row in rows:
        routes.setdefault(row['case_id'], set()).add(row['route'])
    metrics['order_sensitive_cases'] = sorted(case_id for case_id, values in routes.items() if len(values) > 1)
    gates = suite['entry_gate']
    metrics['entry_gate_passed'] = (metrics['exact_accuracy'] >= gates['exact_accuracy_min']
                                  and metrics['required_recall'] >= gates['required_recall_min']
                                  and metrics['none_false_selections'] <= gates['none_false_selections_max']
                                  and metrics['exploration_errors'] <= gates['exploration_errors_max']
                                  and metrics['invalid'] <= gates['invalid_max'])
    return metrics


def run(suite_path, output, arm, base_url='http://127.0.0.1:11435'):
    suite = load_suite(suite_path)
    suite_hash = fingerprint(suite)
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    save_json(output / 'protocol.json', suite)
    meta = {'protocol_sha256': suite_hash, 'runner_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            'arm': arm, 'started_at': datetime.now(timezone.utc).isoformat(), 'status': 'running',
            'synthetic_only': True, 'value_verified': False, 'downstream_tested': False,
            'baseline': 'experimental alias matcher, not the production fusion direction rules'}
    save_json(output / 'report.json', meta)
    model = suite['models']['ollama']
    if arm == 'ollama':
        try:
            meta['model'] = local_model_info(base_url, model)
        except (ValueError, KeyError, TypeError, OSError, error.URLError) as exc:
            meta.update(status='blocked', reason=type(exc).__name__)
            save_json(output / 'report.json', meta)
            return meta
        warmup, evidence = execute_trial(suite, suite['warmup'], 0, arm, base_url, model)
        save_json(output / 'warmup.json', {'result': warmup, **evidence})
        meta['warmup'] = warmup
    rows = []
    for repeat in range(suite['repeats']):
        for case in suite['cases']:
            row, evidence = execute_trial(suite, case, repeat, arm, base_url, model)
            rows.append(row)
            save_json(output / f"{case['id']}-{repeat}.json", {'result': row, **evidence})
            print(canonical({'arm': arm, **row}), flush=True)
    if fingerprint(load_suite(suite_path)) != suite_hash:
        raise ValueError('Protocol changed during evaluation')
    meta.update(status='completed', completed_at=datetime.now(timezone.utc).isoformat(),
                metrics=summarize(suite, rows), rows=rows)
    save_json(output / 'report.json', meta)
    return meta


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--suite', type=Path, default=SUITE)
    parser.add_argument('--arm', choices=('rules', 'ollama'), required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--base-url', default='http://127.0.0.1:11435')
    args = parser.parse_args()
    result = run(args.suite, args.out, args.arm, local_base_url(args.base_url))
    print(canonical({key: value for key, value in result.items() if key != 'rows'}))
    return 0 if result['status'] == 'completed' else 2


if __name__ == '__main__':
    raise SystemExit(main())
