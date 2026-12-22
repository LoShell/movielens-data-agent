"""Iteration-4 single-genre tools. No batch business endpoint is provided."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import joblib
import numpy as np
from sklearn.cluster import KMeans
from sklearn.decomposition import PCA
from sklearn.metrics import silhouette_samples
from sklearn.metrics.pairwise import euclidean_distances

from experiment import EXPECTED_VERSION, T1, load_clean

ROOT = Path(__file__).resolve().parents[1]
GENRES = ['Action', 'Adventure', 'Animation', 'Comedy', 'Crime', 'Drama',
          'Horror', 'Romance', 'Sci-Fi', 'Thriller']


def save_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False), encoding='utf-8')


def prepare(output):
    _, movies, ratings, provenance = load_clean(
        ROOT / 'data/processed' / EXPECTED_VERSION,
        ROOT / 'reports/iteration1/agent-20260929-124232-bfc440f2-quality-report.json')
    genres = sorted({g for gs in movies.values() for g in gs})
    if len(genres) != 18:
        raise ValueError('Expected exactly 18 genres')
    counts, totals = {}, {}
    for timestamp, uid, mid, rating in ratings:
        if timestamp > T1:
            continue
        totals[uid] = totals.get(uid, 0) + 1
        if rating >= 4:
            row = counts.setdefault(uid, np.zeros(18, dtype=np.int64))
            for genre in movies[mid]:
                row[genres.index(genre)] += 1
    ids = np.array(sorted(uid for uid in counts if totals[uid] >= 20))
    high = np.array([counts[int(uid)] for uid in ids])
    profiles = high / high.sum(axis=1, keepdims=True)
    permutation = np.random.RandomState(42).permutation(len(ids))
    split = np.empty(len(ids), dtype=np.int8)
    a, b = int(.64 * len(ids)), int(.80 * len(ids))
    for label, positions in enumerate((permutation[:a], permutation[a:b], permutation[b:])):
        split[positions] = label
    output.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(output / 'profiles.npz', ids=ids, high=high, profiles=profiles,
                        split=split, genres=np.array(genres))
    manifest = {'provenance': provenance, 'genres': genres,
                'profileDefinition': 'genre high-rating count / sum of all genre high-rating counts',
                'seed': 42, 'rng': 'numpy.random.RandomState',
                'numpyVersion': np.__version__,
                'splits': {name: ids[split == i].tolist()
                           for i, name in enumerate(('fit', 'validation', 'test'))}}
    save_json(output / 'split-manifest.json', manifest)
    return {name: len(values) for name, values in manifest['splits'].items()}


def sample_indices(n):
    m = min(32, n)
    if m <= 1:
        return np.arange(m, dtype=int)
    return np.array([i * (n - 1) // (m - 1) for i in range(m)])


def nearest(query, library, ids):
    if len(library) < 10:
        raise ValueError('Fewer than 10 fit users for Top-10 retrieval')
    distances = euclidean_distances(query, library)
    return np.array([ids[np.lexsort((ids, row))[:10]] for row in distances])


def retention(original, reduced):
    return np.array([len(set(a) & set(b)) / 10 for a, b in zip(original, reduced)])


def pca_analysis(xs, ids, output):
    fit, validation, test = xs
    originals = [nearest(x, fit, ids[0]) for x in (validation, test)]
    candidates, models = [], {}
    for dimension in (2, 4, 6, 8, 10, 12):
        if dimension > min(fit.shape):
            candidates.append({'dimension': dimension, 'status': 'invalid', 'reason': 'insufficient fit samples'})
            continue
        model = PCA(n_components=dimension, svd_solver='full').fit(fit)
        models[dimension] = model
        projected = model.transform(validation)
        kept = retention(originals[0], nearest(projected, model.transform(fit), ids[0]))
        candidates.append({'dimension': dimension, 'status': 'valid',
                           'variance': float(model.explained_variance_ratio_.sum()),
                           'validationRetention': float(kept.mean()),
                           'validationRMSE': float(np.sqrt(np.mean((validation - model.inverse_transform(projected)) ** 2)))})
    selected = next((r['dimension'] for r in candidates if r['status'] == 'valid'
                     and r['variance'] >= .8 and r['validationRetention'] >= .8), 18)
    if selected == 18:
        reduced_neighbors, reconstructed = originals[1], test
    else:
        model = models[selected]
        joblib.dump(model, output / 'model.joblib')
        projected = model.transform(test)
        reduced_neighbors = nearest(projected, model.transform(fit), ids[0])
        reconstructed = model.inverse_transform(projected)
    kept = retention(originals[1], reduced_neighbors)
    records = [{'userId': int(uid), 'retainedCount': int(round(k * 10)),
                'originalNeighbors': a.tolist(), 'reducedNeighbors': b.tolist(),
                'fallbackCandidate': bool(k < .8)}
               for uid, k, a, b in zip(ids[2], kept, originals[1], reduced_neighbors)]
    save_json(output / 'test-neighbors.json', records)
    sampled = [records[i] for i in sample_indices(len(records))]
    worst = min(sampled, key=lambda r: (r['retainedCount'], r['userId']))
    return {'candidates': candidates, 'dimension': selected, 'compressionRatio': 1-selected/18,
            'testRetention': float(kept.mean()),
            'testRMSE': float(np.sqrt(np.mean((test-reconstructed)**2))),
            'acceptance': '通过' if kept.mean() >= .8 else '需复核',
            'fallbackCandidateCount': sum(r['fallbackCandidate'] for r in sampled),
            'allTestFallbackCandidateCount': sum(r['fallbackCandidate'] for r in records),
            'sampleCount': len(sampled), 'worstSample': worst, 'checks': sampled}


def silhouette(x, labels):
    if not 2 <= len(np.unique(labels)) < len(x):
        raise ValueError('Silhouette requires 2..n-1 represented clusters')
    return silhouette_samples(x, labels, metric='euclidean')


def cluster_analysis(xs, ids, genres, output):
    fit, validation, test = xs
    candidates, models = [], {}
    for k in range(2, 7):
        try:
            if len(fit) < k:
                raise ValueError('Insufficient fit samples')
            model = KMeans(n_clusters=k, init='k-means++', random_state=42,
                           n_init=20, max_iter=300, tol=1e-4, algorithm='lloyd').fit(fit)
            score = float(silhouette(validation, model.predict(validation)).mean())
            candidates.append({'k': k, 'status': 'valid', 'validationSilhouette': score})
            models[k] = model
        except ValueError as error:
            candidates.append({'k': k, 'status': 'invalid', 'reason': str(error)})
    valid = [c for c in candidates if c['status'] == 'valid']
    if not valid:
        raise ValueError('No valid K candidate')
    maximum = max(c['validationSilhouette'] for c in valid)
    selected = next(c for c in valid if maximum - c['validationSilhouette'] <= 1e-12)
    best, best_score = models[selected['k']], selected['validationSilhouette']
    labels = best.predict(test)
    scores = silhouette(test, labels)
    distances = np.linalg.norm(test-best.cluster_centers_[labels], axis=1)
    records = [{'userId': int(uid), 'cluster': int(label), 'distance': float(distance),
                'silhouette': float(score), 'needsReview': bool(score < 0)}
               for uid, label, distance, score in zip(ids[2], labels, distances, scores)]
    save_json(output / 'test-assignments.json', records)
    save_json(output / 'all-assignments.json', {name: [{'userId': int(uid), 'cluster': int(c)}
              for uid, c in zip(group_ids, best.predict(x))]
              for name, group_ids, x in zip(('fit', 'validation', 'test'), ids, xs)})
    joblib.dump(best, output / 'model.joblib')
    sampled = [records[i] for i in sample_indices(len(records))]
    clusters = []
    for k, center in enumerate(best.cluster_centers_):
        top = sorted(range(18), key=lambda i: (-center[i], genres[i]))[:3]
        count = int(np.sum(labels == k))
        clusters.append({'cluster': k, 'testCount': count, 'testShare': count/len(test),
                         'center': center.tolist(), 'preferences': [
                             {'genre': genres[i], 'weight': float(center[i])} for i in top]})
    return {'candidates': candidates, 'k': best.n_clusters, 'validationSilhouette': best_score,
            'testSilhouette': float(scores.mean()), 'meanSquaredCenterDistance': float(np.mean(distances**2)),
            'clusters': clusters, 'needsReviewCount': sum(r['needsReview'] for r in sampled),
            'allTestNeedsReviewCount': sum(r['needsReview'] for r in records),
            'sampleCount': len(sampled), 'checks': sampled,
            'worstSample': min(sampled, key=lambda r: (r['silhouette'], r['userId']))}


def evaluate(kind, genre, prepared, output):
    if genre not in GENRES or kind not in ('pca', 'kmeans'):
        raise ValueError('Unsupported task or genre')
    data = np.load(prepared / 'profiles.npz')
    genres = data['genres'].tolist()
    selected = data['high'][:, genres.index(genre)] >= 5
    masks = [selected & (data['split'] == i) for i in range(3)]
    xs = [data['profiles'][mask] for mask in masks]
    ids = [data['ids'][mask] for mask in masks]
    output.mkdir(parents=True, exist_ok=True)
    report = {'kind': kind, 'genre': genre,
              'counts': dict(zip(('fit', 'validation', 'test'), map(len, ids)))}
    try:
        if any(len(x) == 0 for x in xs):
            raise ValueError('Empty fit, validation or test group')
        report.update(pca_analysis(xs, ids, output) if kind == 'pca'
                      else cluster_analysis(xs, ids, genres, output))
        report['status'] = 'succeeded'
    except ValueError as error:
        report.update(status='failed', reason=str(error))
    save_json(output / 'report.json', report)
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('operation', choices=('prepare', 'pca', 'kmeans'))
    parser.add_argument('--genre', choices=GENRES)
    parser.add_argument('--prepared', type=Path, default=ROOT / 'artifacts/iteration4/prepared')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    if args.operation == 'prepare':
        result = prepare(args.prepared)
    else:
        if args.genre is None or args.output is None:
            parser.error('--genre and --output required for single-genre analysis')
        result = evaluate(args.operation, args.genre, args.prepared, args.output)
    print(json.dumps(result, ensure_ascii=False, allow_nan=False))
