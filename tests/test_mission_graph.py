import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from agent_runtime.core import Store
from agent_runtime.mission_state import MissionGraph
from agent_runtime.research_workers import Admission
from agent_runtime.resource_governor import CONTRACT_FIELDS, authorize, record_contract


class MissionGraphTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)/'ledger'
        store = Store(self.path)
        Admission(store)
        authorize(store, 'p', 'm', 'goal-driven', 'receipt')
        record_contract(store, 'p', 'm', dict.fromkeys(CONTRACT_FIELDS, 'receipt'),
                        expected_revision=0, approval='first', verify_approval=lambda *args: True)
        self.graph = MissionGraph(store, 'p', 'm')

    def test_counterevidence_survives_prune_restart_and_retry(self):
        g = self.graph
        g.append('q', 'question', 'Does X help?', links={}, basis=(1, 0))
        for i, h in enumerate(['h1', 'h2']):
            g.append(h, 'hypothesis', h, links={'addresses': ['q']}, basis=(1, i+1))
        g.append('e', 'experiment', 'paired test', links={'tests': ['h2', 'h1']}, basis=(1, 3))
        g.append('r', 'evidence', 'failed prediction', links={'observed_in': ['e'], 'contradicts': ['h1']},
                 source='registry:run/trial-1', basis=(1, 4))
        args = dict(links={'about': ['h1'], 'based_on': ['r']}, action='prune', basis=(1, 5))
        g.append('d', 'decision', 'reject h1', **args)
        restored = MissionGraph(Store(self.path), 'p', 'm')
        self.assertEqual(restored.append('d', 'decision', 'reject h1', **args), 6)
        state = restored.snapshot()
        self.assertEqual(state['frontier'], ['q', 'h2'])
        self.assertEqual(state['nodes'][4]['links']['contradicts'], ['h1'])
        self.assertEqual(state['basis'], (1, 6))
        revised = dict(state['contract'], scope='recheck with changed experimental protocol')
        record_contract(g.store, 'p', 'm', revised, expected_revision=1, approval='second',
                        verify_approval=lambda *args: True)
        after = restored.snapshot()
        self.assertIn('h1', after['frontier'])
        self.assertEqual(after['prior_contract_decisions'], ['d'])
        self.assertEqual(after['nodes'][4]['links']['contradicts'], ['h1'])
        self.assertEqual(restored.append('d', 'decision', 'reject h1', **args), 6)

    def test_concurrent_writers_and_invalid_reference_roll_back(self):
        def submit(node):
            g = MissionGraph(Store(self.path), 'p', 'm')
            try:
                return g.append(node, 'question', node, links={}, basis=(1, 0))
            except ValueError as exc:
                self.assertEqual(str(exc), 'stale mission basis')
                return 0
        with ThreadPoolExecutor(max_workers=2) as workers:
            self.assertEqual(sorted(workers.map(submit, ['q1', 'q2'])), [0, 1])
        with self.assertRaisesRegex(ValueError, 'target'):
            self.graph.append('e', 'experiment', 'broken', links={'tests': ['unbound']}, basis=(1, 1))
        self.assertEqual(self.graph.snapshot()['basis'], (1, 1))

    def test_views_preserve_counterevidence_and_share_one_revision(self):
        from agent_runtime.mission_views import compile_views
        g = self.graph
        g.append('q', 'question', 'question', links={}, basis=(1, 0))
        g.append('h', 'hypothesis', '<script>old</script>', links={'addresses': ['q']}, basis=(1, 1))
        g.append('e', 'experiment', 'test', links={'tests': ['h']}, basis=(1, 2))
        g.append('negative', 'evidence', 'failed', links={'observed_in': ['e'], 'contradicts': ['h']},
                 source='registry:test', basis=(1, 3))
        g.append('other', 'question', 'unrelated', links={}, basis=(1, 4))
        packet, document = compile_views(g.snapshot(), focus=['h'], role='critic')
        self.assertEqual([n['id'] for n in packet['nodes']], ['q', 'h', 'e', 'negative'])
        self.assertIn(packet['state_sha256'], document)
        self.assertNotIn('<script>old', document)
        self.assertIn('unrelated', document)
        g.append('inconclusive', 'evidence', 'outcome pending', links={'observed_in': ['e']},
                 source='registry:ungraded', basis=(1, 5))
        by_experiment, _ = compile_views(g.snapshot(), focus=['e'], role='executor')
        self.assertIn('inconclusive', [n['id'] for n in by_experiment['nodes']])
