"""Six graph-backed algorithms. No task may read validation/test relationships."""
import argparse
import json
import sys
import time
import hashlib
from pathlib import Path
from collections import Counter

import numpy as np
from scipy import sparse
from sklearn.cluster import KMeans
from sklearn.preprocessing import normalize

from graph import open_graph, OUTPUT


def projection(db):
    movies = {int(key.split(':')[1]): json.loads(attrs) for key, attrs in
              db.execute("SELECT id,attributes FROM entity WHERE kind='movie' ORDER BY id")}
    mids = sorted(movies)
    pos = {mid: i for i, mid in enumerate(mids)}
    rows = list(db.execute("SELECT subject,object,attributes FROM relation WHERE predicate='RATED'"))
    uids = sorted({int(s.split(':')[1]) for s, _, _ in rows})
    upos = {uid: i for i, uid in enumerate(uids)}
    r, c, v = [], [], []
    for s, o, attrs in rows:
        r.append(upos[int(s.split(':')[1])]); c.append(pos[int(o.split(':')[1])])
        v.append(json.loads(attrs)['rating'])
    ratings = sparse.csr_matrix((v, (r, c)), shape=(len(uids), len(mids)), dtype=float)
    liked = ratings.copy(); liked.data = (liked.data >= 4).astype(float); liked.eliminate_zeros()
    norm = normalize(liked, axis=0)
    similarity = (norm.T @ norm).tocsr(); similarity.setdiag(0); similarity.eliminate_zeros()
    # Deterministic top-20 positive neighbors, symmetrized by maximum.
    edges = sparse.lil_matrix(similarity.shape)
    for i in range(len(mids)):
        row = similarity.getrow(i)
        order = sorted(zip(row.indices, row.data), key=lambda x: (-x[1], x[0]))[:20]
        for j, score in order:
            edges[i, j] = score
    edges = edges.tocsr(); edges = edges.maximum(edges.T)
    return movies, mids, uids, ratings, similarity, edges


def pagerank(edges, teleport, alpha=.85, tolerance=1e-10, limit=200):
    degree = np.asarray(edges.sum(axis=1)).ravel()
    transition = sparse.diags(np.divide(1., degree, out=np.zeros_like(degree), where=degree > 0)) @ edges
    rank = teleport.copy()
    for iteration in range(limit):
        updated = alpha * (transition.T @ rank + rank[degree == 0].sum() * teleport) + (1-alpha)*teleport
        residual = float(np.abs(updated-rank).sum()); rank = updated
        if residual < tolerance:
            return rank, {'iterations': iteration+1, 'residualL1': residual, 'converged': True}
    raise ValueError('PageRank did not converge')


def run(algorithm, user_id=None, movie_id=None, topic=None, count=10, clusters=8, exclude=None):
    started = time.perf_counter()
    if not 1 <= count <= 100 or not 2 <= clusters <= 30:
        raise ValueError('count must be 1..100 and clusters 2..30')
    db, report = open_graph()
    try:
        movies, mids, uids, ratings, similarity, edges = projection(db)
    finally:
        db.close()
    if movie_id is not None and movie_id not in movies:
        raise ValueError('Unknown target movie')
    if user_id is not None and user_id not in uids:
        raise ValueError('Unknown user or no training history')
    result = {'status': 'SUCCEEDED', 'algorithm': algorithm, 'algorithmVersion': 'graph-tasks-v1',
              'graphVersion': report['graphVersion'], 'dataVersion': report['dataVersion'],
              'parameters': {'count': count, 'clusters': clusters, 'userId': user_id,
                             'movieId': movie_id, 'topic': topic, 'exclude': exclude or []},
              'projection': {'definition': 'training ratings >=4, movie cosine similarity, symmetric top20',
                             'nodes': len(mids), 'edges': edges.nnz//2}, 'metrics': {}}
    def movie(i, score):
        return {'movieId': mids[i], **movies[mids[i]], 'score': float(score)}
    if algorithm in ('content', 'item_cf'):
        result['kind'] = 'recommendation'
        if user_id not in uids:
            raise ValueError('Unknown user or no training history')
        history = ratings.getrow(uids.index(user_id))
        liked = history.copy(); liked.data = np.maximum(liked.data-3, 0); liked.eliminate_zeros()
        if not liked.nnz:
            raise ValueError('Insufficient positive training history')
        genres = sorted({g for m in movies.values() for g in m['genres']})
        features = normalize(np.array([[int(g in movies[mid]['genres']) for g in genres] for mid in mids], dtype=float))
        scores = (features @ np.asarray(liked @ features).ravel() if algorithm == 'content'
                  else (liked @ similarity).toarray().ravel())
        excluded = set(history.indices) | {i for i, mid in enumerate(mids) if mid in (exclude or [])}
        order = sorted((i for i in range(len(mids)) if i not in excluded and scores[i] > 0), key=lambda i: (-scores[i], mids[i]))[:count]
        if not order:
            raise ValueError('No eligible candidates')
        result['results'] = []
        for i in order:
            evidence = []
            for j, rating in zip(history.indices, history.data):
                strength = float(features[i] @ features[j]) if algorithm == 'content' else float(similarity[j, i])
                if rating >= 4 and strength > 0:
                    evidence.append({'historyMovieId': mids[j], 'rating': float(rating), 'relationshipStrength': strength,
                                     'sharedGenres': sorted(set(movies[mids[i]]['genres']) & set(movies[mids[j]]['genres'])),
                                     'source': 'RATED + HAS_GENRE' if algorithm == 'content' else 'RATED training cosine projection'})
            evidence.sort(key=lambda e: (-e['relationshipStrength'], e['historyMovieId']))
            result['results'].append({**movie(i, scores[i]), 'evidence': evidence[:3]})
        result['metrics'] = {'candidateCount': int(sum(i not in excluded and scores[i] > 0 for i in range(len(mids)))),
                             'returnedCount': len(order), 'evaluationStatus': 'OFFLINE_RANKING_EVALUATION_PENDING'}
        evaluation_path = OUTPUT / 'ranking-evaluation.json'
        if evaluation_path.exists():
            evaluation = json.loads(evaluation_path.read_text(encoding='utf-8'))
            if evaluation['graphVersion'] == report['graphVersion']:
                result['metrics']['offlineRanking'] = evaluation['algorithms'][algorithm]
                result['metrics']['evaluationStatus'] = 'SUCCEEDED'
                result['evaluationProtocol'] = evaluation['protocol']
    elif algorithm in ('pagerank', 'topic_pagerank'):
        result['kind'] = 'link_analysis'
        teleport = np.ones(len(mids), dtype=float)
        if algorithm == 'topic_pagerank':
            if topic:
                teleport = np.array([topic in movies[mid]['genres'] for mid in mids], dtype=float)
            elif movie_id is not None:
                teleport = np.zeros(len(mids)); teleport[mids.index(movie_id)] = 1
            elif user_id in uids:
                teleport = np.asarray(ratings.getrow(uids.index(user_id)).toarray()).ravel()
                teleport = np.maximum(teleport-3, 0)
            else:
                raise ValueError('Topic PageRank requires genre topic, movieId or userId')
        if teleport.sum() == 0 or not edges.nnz:
            raise ValueError('No effective topic connections')
        rank, metrics = pagerank(edges, teleport/teleport.sum())
        order = sorted(range(len(mids)), key=lambda i: (-rank[i], mids[i]))[:count]
        result['results'] = [movie(i, rank[i]) for i in order]
        result['metrics'] = metrics
        result['scoreMeaning'] = 'Stationary probability on the training graph; not movie quality or predicted user preference.'
    elif algorithm in ('modularity', 'similarity_kmeans'):
        result['kind'] = 'graph_mining'
        import networkx as nx
        graph = nx.from_scipy_sparse_array(edges)
        active = [i for i in graph if graph.degree(i) > 0]
        if len(active) < clusters:
            raise ValueError('Insufficient connected movies')
        if algorithm == 'modularity':
            groups = list(nx.community.louvain_communities(graph.subgraph(active), seed=42, weight='weight'))
        else:
            labels = KMeans(n_clusters=clusters, random_state=42, n_init=10).fit_predict(normalize(edges[active]))
            groups = [set(active[i] for i in np.flatnonzero(labels == k)) for k in sorted(set(labels))]
        groups.sort(key=lambda g: (-len(g), min(g)))
        result['communities'] = []
        chosen = None
        for k, members in enumerate(groups):
            representatives = sorted(members, key=lambda i: (-graph.degree(i, weight='weight'), mids[i]))[:5]
            summary = Counter(g for i in members for g in movies[mids[i]]['genres'])
            result['communities'].append({'communityId': k, 'size': len(members),
                'genres': summary.most_common(5), 'representatives': [movie(i, graph.degree(i, weight='weight')) for i in representatives]})
            if movie_id is not None and mids.index(movie_id) in members:
                chosen = k
        result['assignments'] = {str(mids[i]): k for k, members in enumerate(groups) for i in sorted(members)}
        result['isolatedMovieIds'] = [mids[i] for i in graph if graph.degree(i) == 0]
        result['targetCommunity'] = chosen
        if movie_id is not None and chosen is None:
            result['targetStatus'] = 'NO_EFFECTIVE_CONNECTIONS'
        subset = sorted(groups[chosen if chosen is not None else 0], key=lambda i: (-graph.degree(i, weight='weight'), mids[i]))[:30]
        sub = graph.subgraph(subset)
        result['subgraph'] = {'nodes': [movie(i, graph.degree(i, weight='weight')) for i in subset],
                              'edges': [{'source': mids[a], 'target': mids[b], 'weight': d['weight']} for a,b,d in sub.edges(data=True)]}
        result['metrics'] = {'modularity': nx.community.modularity(graph.subgraph(active), groups, weight='weight'),
                             'communityCount': len(groups), 'isolatedNodes': len(result['isolatedMovieIds']),
                             'density': nx.density(graph)}
    else:
        raise ValueError('Unknown algorithm')
    result['resources'] = {'wallSeconds': time.perf_counter()-started,
                           'projectionBytes': edges.data.nbytes+edges.indices.nbytes+edges.indptr.nbytes}
    query_version = hashlib.sha256(json.dumps({'graph':result['graphVersion'], 'algorithm':algorithm,
        'version':result['algorithmVersion'], 'parameters':result['parameters']},sort_keys=True).encode()).hexdigest()[:20]
    query_dir = OUTPUT / result['graphVersion'] / 'queries'
    query_dir.mkdir(parents=True,exist_ok=True)
    result['queryVersion'] = query_version
    result['queryReportPath'] = str(query_dir / (query_version+'.json'))
    Path(result['queryReportPath']).write_text(json.dumps(result,indent=2),encoding='utf-8')
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('algorithm', choices=['content','item_cf','modularity','similarity_kmeans','pagerank','topic_pagerank'])
    parser.add_argument('--input', default='{}')
    args = parser.parse_args()
    try:
        options = json.loads(args.input)
        from graph import VERSION
        if options.pop('dataVersion', VERSION) != VERSION:
            raise ValueError('Unregistered data version')
        names = {'userId':'user_id','movieId':'movie_id','count':'count','clusters':'clusters','topic':'topic','exclude':'exclude'}
        result = run(args.algorithm, **{names[k]:v for k,v in options.items()})
        print(json.dumps(result, ensure_ascii=True))
    except Exception as exc:
        print(json.dumps({'status':'DATA_UNAVAILABLE','message':str(exc)}))
        sys.exit(2)
