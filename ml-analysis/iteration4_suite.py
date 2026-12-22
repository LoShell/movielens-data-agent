"""Run the four controlled experiment pairs and audit their saved evidence."""
import argparse
import csv
import hashlib
import json
import math
import os
from pathlib import Path
import sys

from iteration4 import GENRES, ROOT, save_json
from iteration4_harness import Runner, prompt


CASES = [(f'E{i}', kind, batch, mode)
         for i, (kind, batch, mode) in enumerate(
             ((kind, batch, mode) for kind in ('pca', 'kmeans')
              for batch in (False, True) for mode in ('standard', 'ptc')), 1)]


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8'))


def equal(left, right):
    if type(left) in (int, float) and type(right) in (int, float):
        if isinstance(left, float) or isinstance(right, float):
            return math.isclose(left, right, rel_tol=1e-10, abs_tol=1e-12)
        return left == right
    if type(left) is not type(right):
        return False
    if isinstance(left, dict):
        return left.keys() == right.keys() and all(equal(left[k], right[k]) for k in left)
    if isinstance(left, list):
        return len(left) == len(right) and all(equal(a, b) for a, b in zip(left, right))
    return left == right


def require(condition, message):
    if not condition:
        raise ValueError(message)


def check_fields(row, expected, label):
    for name, value in expected.items():
        require(name in row and equal(row[name], value), f'{label}: missing or incorrect {name}')


def check_ptc_row(row, report):
    label = report['genre']
    fields = ('genre', 'kind', 'status', 'counts')
    check_fields(row, {key: report[key] for key in fields}, label)
    if report['status'] != 'succeeded':
        check_fields(row, {'reason': report['reason']}, label)
        return
    pca = report['kind'] == 'pca'
    fields = (('dimension', 'compressionRatio', 'testRetention', 'testRMSE', 'acceptance',
               'fallbackCandidateCount', 'allTestFallbackCandidateCount') if pca else
              ('k', 'validationSilhouette', 'testSilhouette', 'meanSquaredCenterDistance',
               'needsReviewCount', 'allTestNeedsReviewCount'))
    check_fields(row, {key: report[key] for key in (*fields, 'sampleCount')}, label)
    check_fields(row.get('worstSample', {}),
                 {key: report['worstSample'][key] for key in
                  ('userId', 'retainedCount' if pca else 'silhouette')}, label)
    if pca:
        if report['dimension'] == 18:
            validation = {'variance': None, 'validationRetention': 1, 'validationRMSE': 0}
        else:
            selected = next(c for c in report['candidates'] if c['dimension'] == report['dimension'])
            validation = {key: selected[key] for key in ('variance', 'validationRetention', 'validationRMSE')}
        check_fields(row.get('validation', {}), validation, label)


def summary_rows(value, batch, expected):
    # Adapt only the outer container. Never infer metrics from the reference report.
    if isinstance(value, dict) and len(value) == 1:
        key, inner = next(iter(value.items()))
        if key in ('rows', 'summary', 'results', 'data', 'Action'):
            value = inner
    if not batch and isinstance(value, dict) and 'genre' in value:
        value = [value]
    if not isinstance(value, list) or len(value) != expected or not all(isinstance(r, dict) for r in value):
        shape = type(value).__name__
        if isinstance(value, dict):
            shape += f' keys={list(value)[:12]}'
        elif isinstance(value, list):
            shape += f' length={len(value)}, types={[type(v).__name__ for v in value[:10]]}'
        raise ValueError(f'Unexpected PTC summary shape: expected {expected} row(s), got {shape}')
    return value


def detail_paths(value, path='$'):
    forbidden = {'checks', 'originalNeighbors', 'reducedNeighbors', 'candidates', 'center'}
    if isinstance(value, list):
        for i, item in enumerate(value):
            yield from detail_paths(item, f'{path}[{i}]')
    elif isinstance(value, dict):
        for key, item in value.items():
            if key in forbidden:
                yield f'{path}.{key}'
            else:
                yield from detail_paths(item, f'{path}.{key}')


def check_outputs(returned, case):
    for index, output in enumerate(returned, 1):
        raw = output['stdout']
        try:
            paths = list(detail_paths(json.loads(raw)))
        except json.JSONDecodeError:
            raise ValueError(f'{case} tool #{index}: expected JSON stdout') from None
        if paths:
            raise ValueError(f'{case} tool #{index}: PTC returned detailed records '
                             f'({len(paths)} paths): {", ".join(paths[:6])}')


def audit_run(directory):
    result = read_json(directory / 'result.json')
    require(result['status'] == 'succeeded', f'{directory.name}: {result.get("error")}')
    expected = GENRES if result['batch'] else ['Action']
    calls = result['businessCalls']
    require([c['genre'] for c in calls] == expected and result['actualToolCalls'] == len(expected),
            f'{directory.name}: incorrect business call count or order')
    require(len(result['usage']) == result['modelRequests'], 'Missing request usage')
    for field, api_field in (('inputTokens', 'prompt_tokens'), ('outputTokens', 'completion_tokens'),
                             ('totalTokens', 'total_tokens')):
        require(result[field] == sum(entry[api_field] for entry in result['usage']), f'Incorrect {field}')
    reports = [read_json(Path(c['report'])) for c in calls]
    require([r['genre'] for r in reports] == expected, 'Saved report order mismatch')
    for call, report in zip(calls, reports):
        if report['status'] == 'succeeded':
            report_dir = Path(call['report']).parent
            files = ('test-neighbors.json',) if result['kind'] == 'pca' else (
                'test-assignments.json', 'all-assignments.json', 'model.joblib')
            if result['kind'] == 'pca' and report['dimension'] != 18:
                files += ('model.joblib',)
            require(all((report_dir / name).is_file() for name in files), 'Missing saved business details')
    messages = read_json(directory / 'messages.json')
    require(messages[-1]['role'] == 'assistant' and bool(messages[-1].get('content')), 'Missing final model summary')
    returned = [json.loads(m['content']) for m in messages if m['role'] == 'tool']
    if result['mode'] == 'standard':
        accepted = [item for item in returned if not item.get('toolError')]
        require(equal(accepted, reports), 'Standard must return each full report')
    else:
        require(bool(returned), 'PTC did not return a program summary')
        rows = json.loads(returned[-1]['stdout'])
        rows = summary_rows(rows, result['batch'], len(reports))
        check_outputs(returned, directory.name)
        for row, report in zip(rows, reports):
            check_ptc_row(row, report)
            if report['kind'] == 'kmeans' and not result['batch'] and report['status'] == 'succeeded':
                clusters = [{k: c[k] for k in ('cluster', 'testCount', 'testShare', 'preferences')}
                            for c in report['clusters']]
                check_fields(row, {'clusters': clusters}, report['genre'])
    return result, reports


def audit_pair(root, standard_id, ptc_id):
    standard, full_standard = audit_run(root / standard_id)
    ptc, full_ptc = audit_run(root / ptc_id)
    for field in ('prompt', 'kind', 'batch', 'model', 'baseUrl', 'temperature', 'maxTokens',
                  'sourceHashes', 'splitManifestHash', 'profilesHash'):
        require(standard[field] == ptc[field], f'{standard_id}/{ptc_id}: different {field}')
    require(equal(full_standard, full_ptc), f'{standard_id}/{ptc_id}: business reports differ')
    for first, second in zip(standard['businessCalls'], ptc['businessCalls']):
        a, b = Path(first['report']).parent, Path(second['report']).parent
        for detail in ('test-neighbors.json', 'test-assignments.json', 'all-assignments.json'):
            require((a / detail).exists() == (b / detail).exists(), f'Missing paired detail {detail}')
            if (a / detail).exists():
                require(equal(read_json(a / detail), read_json(b / detail)), f'Detail mismatch: {detail}')
    return {'task': standard['kind'], 'batch': standard['batch'], 'standard': standard_id,
            'ptc': ptc_id, 'standardTokens': standard['totalTokens'], 'ptcTokens': ptc['totalTokens'],
            'savingsPercent': 100 * (standard['totalTokens'] - ptc['totalTokens']) / standard['totalTokens'],
            'reportsExactlyEqual': full_standard == full_ptc, 'verified': True}


def write_summary(root):
    rows = []
    for case, _, _, _ in CASES:
        path = root / case / 'result.json'
        if path.exists():
            result = read_json(path)
            keys = ('kind', 'mode', 'batch', 'status', 'inputTokens', 'outputTokens', 'totalTokens',
                    'modelRequests', 'actualToolCalls', 'durationSeconds', 'error')
            rows.append({'case': case, **{key: result[key] for key in keys}})
    if rows:
        with (root / 'token-summary.csv').open('w', encoding='utf-8-sig', newline='') as stream:
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    return rows


def verify(root):
    pairs = []
    baseline = read_json(root / 'E1' / 'result.json')
    for case, kind, batch, mode in CASES:
        result = read_json(root / case / 'result.json')
        require((result['kind'], result['batch'], result['mode']) == (kind, batch, mode),
                f'{case}: unexpected task or mode')
        for field in ('model', 'baseUrl', 'temperature', 'maxTokens', 'sourceHashes',
                      'splitManifestHash', 'profilesHash'):
            require(result[field] == baseline[field], f'{case}: inconsistent experiment {field}')
    for standard, ptc in (('E1', 'E2'), ('E3', 'E4'), ('E5', 'E6'), ('E7', 'E8')):
        pairs.append(audit_pair(root, standard, ptc))
    save_json(root / 'comparison.json', pairs)
    print(json.dumps(pairs, ensure_ascii=False, indent=2))


def check_resume(root, args):
    def digest(path):
        return hashlib.sha256(path.read_bytes()).hexdigest()

    files = ('iteration4.py', 'iteration4_harness.py', 'experiment.py')
    config = dict(model=args.model, baseUrl=args.base_url.rstrip('/'), temperature=.1, maxTokens=4096,
                  sourceHashes={name: digest(Path(__file__).with_name(name)) for name in files},
                  splitManifestHash=digest(args.prepared / 'split-manifest.json'),
                  profilesHash=digest(args.prepared / 'profiles.npz'))
    require((root / 'E1' / 'result.json').is_file(), f'No E1 result in {root}')
    for case, kind, batch, mode in CASES:
        directory = root / case
        if not directory.exists():
            continue
        print(f'[{case}] checking saved evidence', flush=True)
        result, _ = audit_run(directory)
        for key, value in dict(config, kind=kind, batch=batch, mode=mode, prompt=prompt(kind, batch)).items():
            require(result[key] == value, f'{case}: incompatible {key}, refusing to resume')
        if mode == 'ptc':
            audit_pair(root, f'E{int(case[1:])-1}', case)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('operation', choices=('run', 'verify', 'inspect'))
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--prepared', type=Path, default=ROOT/'artifacts/iteration4/prepared')
    parser.add_argument('--model', default=os.environ.get('LLM_MODEL'))
    parser.add_argument('--base-url', default=os.environ.get('LLM_BASE_URL', 'https://api.deepseek.com'))
    parser.add_argument('--resume', action='store_true', help='Audit and reuse saved runs without overwriting them')
    args = parser.parse_args()
    if args.resume and args.operation != 'run':
        parser.error('--resume requires run')
    root = args.output.resolve()
    if args.operation == 'inspect':
        require((root / 'E1').is_dir(), f'No E1 in {root}')
        for case, *_ in CASES:
            if (root / case).exists():
                audit_run(root / case)
                print(f'[{case}] audit passed')
        return
    if args.operation == 'run':
        if not args.model or not (os.environ.get('LLM_API_KEY') or os.environ.get('DEEPSEEK_API_KEY')):
            parser.error('Configure the model and API key in this shell first')
        if args.resume:
            check_resume(root, args)
        else:
            root.mkdir(parents=True, exist_ok=False)
        for case, kind, batch, mode in CASES:
            if args.resume and (root / case).exists():
                print(f'[{case}] reused audited result', flush=True)
                continue
            print(f'[{case}] {kind} {"batch" if batch else "specialized"} {mode}', flush=True)
            result = Runner(kind, mode, batch, root/case, args.prepared, args.model, args.base_url).run()
            write_summary(root)
            print(f'[{case}] {result["status"]}, tokens={result["totalTokens"]}, '
                  f'calls={result["actualToolCalls"]}, elapsed={result["durationSeconds"]:.1f}s', flush=True)
            audit_run(root / case)
            number = int(case[1:])
            if number % 2 == 0:
                pair = audit_pair(root, f'E{number-1}', case)
                print(f'[{case}] paired audit passed, savings={pair["savingsPercent"]:.2f}%', flush=True)
    write_summary(root)
    verify(root)


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, KeyError, TypeError) as error:
        print(f'Experiment audit failed: {error}', file=sys.stderr)
        sys.exit(1)
