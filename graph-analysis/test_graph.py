import json
import unittest
import numpy as np
from scipy import sparse
from graph import open_graph, upstream
from tasks import pagerank, run

class GraphChecks(unittest.TestCase):
    def test_no_heldout_rating_relationships(self):
        db, report = open_graph()
        try:
            for (attrs,) in db.execute("SELECT attributes FROM relation WHERE predicate='RATED'"):
                self.assertLessEqual(json.loads(attrs)['timestamp'], upstream.T1)
            self.assertEqual(report['relations']['RATED'],870609)
        finally:
            db.close()

    def test_pagerank_with_dangling_node_preserves_probability(self):
        graph=sparse.csr_matrix([[0.,1.,0.],[1.,0.,0.],[0.,0.,0.]])
        rank, metrics=pagerank(graph,np.ones(3)/3)
        self.assertAlmostEqual(float(rank.sum()),1.)
        self.assertAlmostEqual(rank[0],rank[1])
        self.assertGreater(rank[0],rank[2])
        self.assertTrue(metrics['converged'])

    def test_unknown_recommendation_user_fails(self):
        with self.assertRaisesRegex(ValueError,'Unknown user'):
            run('content',user_id=-1)

if __name__=='__main__': unittest.main()
