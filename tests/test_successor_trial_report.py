import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest

from scripts.refresh_harness_report import ROOT, successor_trials


class SuccessorTrialReportTests(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        source = ROOT/'agent_doc/results/mission-context-v5-pilot/successor-contract-ablation'
        self.archive = self.root/source.name
        shutil.copytree(source, self.archive)
        self.records = sorted(self.archive.glob('trial-*/answer.json'))

    def test_archived_native_receipts_render(self):
        section = successor_trials(self.root)
        self.assertIn('5.66%', section)
        self.assertEqual(section.count('/answer.json'), 6)

    def test_changed_answer_and_partial_grading_are_rejected(self):
        record = self.records[0]
        original = record.read_text()
        for field, reason in [('reply', 'native receipt'), ('tests', 'grading')]:
            sample = json.loads(original)
            sample[field].pop('gain')
            record.write_text(json.dumps(sample))
            with self.assertRaisesRegex(ValueError, reason):
                successor_trials(self.root)

    def test_missing_receipt_rejects_partial_estimate(self):
        self.records[-1].unlink()
        with self.assertRaisesRegex(ValueError, 'inventory'):
            successor_trials(self.root)

    def test_duplicate_native_identity_rejects_replayed_observation(self):
        first = json.loads(self.records[0].read_text())
        last = self.records[-1]
        original = last.read_text()
        for field in ('context_id', 'invocation_id'):
            with self.subTest(field=field):
                duplicate = json.loads(original)
                duplicate['receipt']['identity'][field] = first['receipt']['identity'][field]
                last.write_text(json.dumps(duplicate))
                with self.assertRaisesRegex(ValueError, 'independent native'):
                    successor_trials(self.root)
