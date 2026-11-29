import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from agent_runtime.core import Store
from agent_runtime.regression_intake import ingest


class ReplayIntake(unittest.TestCase):
    def test_restart_duplicate_and_changed_fixture(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            path = folder/'replay.json'
            db = folder/'ledger'
            replay = dict(signature='test-failure', test='test_scope',fixture_sha256='a'*64,
                          baseline=dict(commit='1'*40, returncode=1,reproduced=True),
                          candidate=dict(commit='2'*40,returncode=1))
            path.write_text(json.dumps(replay))
            self.assertTrue(ingest(Store(db),'p',path)['new_replay'])
            self.assertFalse(ingest(Store(db),'p',path)['new_replay'])
            replay['candidate'].update(commit='3'*40,returncode=0)
            path.write_text(json.dumps(replay))
            self.assertTrue(ingest(Store(db),'p',path)['new_replay'])
            fixture = folder/'packet.json'
            fixture.write_text('{}')
            replay.update(fixture_path='packet.json',fixture_sha256=hashlib.sha256(fixture.read_bytes()).hexdigest())
            path.write_text(json.dumps(replay))
            fixture.write_text('changed')
            with self.assertRaisesRegex(ValueError,'pinned fixture'):
                ingest(Store(db),'p',path)
            del replay['fixture_path']
            replay['fixture_sha256']='f'*64
            path.write_text(json.dumps(replay))
            with self.assertRaisesRegex(ValueError,'fixture changed'):
                ingest(Store(db),'p',path)
            with Store(db).transaction() as conn:
                self.assertEqual(conn.execute('SELECT count(*) FROM harness_regressions').fetchone()[0],1)
                self.assertEqual(conn.execute('SELECT count(*) FROM harness_regression_replays').fetchone()[0],2)
