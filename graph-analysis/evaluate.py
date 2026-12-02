"""Fixed, predeclared ranking protocol; held-out labels never enter graph edges."""
import json
import math
from collections import defaultdict
import numpy as np
from sklearn.preprocessing import normalize
from graph import ROOT, VERSION, OUTPUT, upstream, open_graph
from tasks import projection


def evaluate():
    db, report = open_graph()
    try:
        movies, mids, uids, ratings, similarity, edges = projection(db)
    finally:
        db.close()
    genres = sorted({g for m in movies.values() for g in m['genres']})
    features = normalize(np.array([[int(g in movies[mid]['genres']) for g in genres] for mid in mids], dtype=float))
    position = {mid:i for i,mid in enumerate(mids)}
    user_position = {uid:i for i,uid in enumerate(uids)}
    splits = {'validation': defaultdict(set), 'test': defaultdict(set)}
    for row in upstream._rows(ROOT/'data/processed'/VERSION/'ratings.dat',4):
        uid,mid,rating,timestamp = map(int,row)
        if timestamp <= upstream.T1 or rating < 4 or uid not in user_position:
            continue
        col = position[mid]
        if ratings[user_position[uid],col] != 0:
            continue
        splits['validation' if timestamp <= upstream.T2 else 'test'][uid].add(col)
    result = {'status':'SUCCEEDED','graphVersion':report['graphVersion'],
        'protocol':{'k':10,'userSample':'first 100 eligible user IDs in sorted order in each split',
                    'candidateSet':'all graph movies excluding training-rated movies',
                    'relevance':'held-out rating >=4; macro average across eligible users',
                    'selection':'fixed algorithms and parameters before test; no tuning',
                    'limitation':'deterministic user subset; offline implicit relevance; not causal or online performance'},
        'algorithms':{}}
    for algorithm in ['content','item_cf']:
        metrics={}
        for split, labels in splits.items():
            values=[]
            for uid in sorted(labels)[:100]:
                history=ratings.getrow(user_position[uid]); liked=history.copy()
                liked.data=np.maximum(liked.data-3,0);liked.eliminate_zeros()
                scores=(features@np.asarray(liked@features).ravel() if algorithm=='content' else (liked@similarity).toarray().ravel())
                excluded=set(history.indices)
                order=sorted((i for i in range(len(mids)) if i not in excluded and scores[i]>0),key=lambda i:(-scores[i],mids[i]))[:10]
                relevance=labels[uid]; hits=sum(i in relevance for i in order)
                dcg=sum(1/math.log2(rank+2) for rank,i in enumerate(order) if i in relevance)
                ideal=sum(1/math.log2(rank+2) for rank in range(min(10,len(relevance))))
                values.append((hits/10,hits/len(relevance),dcg/ideal))
            metrics[split]={'eligibleUsers':len(labels),'evaluatedUsers':len(values),
                **dict(zip(['precisionAt10','recallAt10','ndcgAt10'],np.mean(values,axis=0).tolist()))}
        result['algorithms'][algorithm]=metrics
    (OUTPUT/'ranking-evaluation.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    return result

if __name__=='__main__':
    print(json.dumps(evaluate()))
