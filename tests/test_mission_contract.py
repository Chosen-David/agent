import hashlib
import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from agent_runtime.core import Store
from agent_runtime.research_workers import Admission
from agent_runtime.resource_governor import CONTRACT_FIELDS, authorize, record_contract


class MissionContractTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = Store(Path(folder.name) / 'research.sqlite')
        Admission(self.store)
        authorize(self.store, 'project', 'mission', 'goal-driven', 'approval-0')
        self.contract = {key: 'defined by user' for key in CONTRACT_FIELDS}
        self.contract['resource_authorization'] = 'approval-0'

    def record(self, revision, approval, *, accepted=True, **changes):
        body = json.dumps(self.contract | changes, sort_keys=True, ensure_ascii=False)
        receipt = ('project', 'mission', revision, hashlib.sha256(body.encode()).hexdigest(), approval)
        def verify(*submitted):
            return accepted and receipt == submitted
        return record_contract(self.store, 'project', 'mission', self.contract | changes,
                               expected_revision=revision, approval=approval, verify_approval=verify)

    def test_concurrent_revision_and_lost_ack(self):
        self.assertEqual(self.record(0, 'initial'), 1)
        def amend(approval):
            try:
                return self.record(1, approval, scope=approval)
            except ValueError as exc:
                self.assertEqual(str(exc), 'stale contract revision')
                return 0
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(amend, ('A', 'B'))), [0, 2])
        self.assertEqual(self.record(0, 'initial'), 1)

    def test_permissions_and_original_goal_survive_amendments(self):
        self.record(0, 'initial')
        with self.assertRaises(PermissionError):
            self.record(1, 'unregistered', accepted=False, required_research=[])
        for changes in ({'resource_authorization': 'more GPUs'}, {'original_goal': 'different'},
                        {'acceptance': []}):
            with self.assertRaises(ValueError):
                self.record(1, 'amend', **changes)
        self.assertEqual(self.record(1, 'amend', scope='authorized extension'), 2)
