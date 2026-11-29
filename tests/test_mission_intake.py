import tempfile
import unittest
from pathlib import Path

from agent_runtime.core import Store
from agent_runtime.mission_intake import receive, defer_after, status


class Intake(unittest.TestCase):
    def test_replay_and_cycle_rejection_preserve_original_requests(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'ledger'
            receipt=receive(Store(path),'p','one','验收并推送后推进下一轮','host')
            bind=('p','one',receipt['sha256'],'2.1','2.0',['acceptance','push'])
            self.assertEqual(defer_after(Store(path),*bind),defer_after(Store(path),*bind))
            self.assertEqual(receive(Store(path),'p','one','验收并推送后推进下一轮','host')['state'],'WAITING_DEPENDENCY')
            with self.assertRaisesRegex(ValueError,'another request'):
                receive(Store(path),'p','one','立即运行','host')
            second=receive(Store(path),'p','two','补充前置条件','host')
            with self.assertRaisesRegex(ValueError,'cyclic'):
                defer_after(Store(path),'p','two',second['sha256'],'2.0','2.1',['done'])
            self.assertEqual(receive(Store(path),'p','two','补充前置条件','host')['state'],'RECEIVED')
            summary=status(path,'p','one')
            self.assertNotIn('prompt',summary)
            self.assertEqual(summary['all_of'],['acceptance','push'])
            with self.assertRaises(KeyError):
                status(path,'unrelated','one')
            with self.assertRaises(FileNotFoundError):
                status(path.parent/'missing','p','one')
            self.assertFalse((path.parent/'missing').exists())
