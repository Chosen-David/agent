import json
from pathlib import Path
import tempfile
import time
import unittest

from agent_runtime.cpu_followup import CPUReproduction, canonical, digest


class CPUFollowupTests(unittest.TestCase):
    def test_restart_joins_original_or_reports_changed_producer(self):
        for changed in (False,True):
            with self.subTest(changed=changed), tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp)
                script = path/'calculation.py'
                script.write_text("from pathlib import Path\nPath('one-launch').touch(exist_ok=False)\nprint(42)")
                proposal = dict(task='key',instruction='calculate',evidence=['a'])
                args = (path,proposal,script,digest(script.read_bytes()),digest(canonical(42)),10)
                a = CPUReproduction(*args)
                self.assertIsNone(a.authorize_followup(dict(proposal,evidence=['b'])))
                binding = a.authorize_followup(proposal)
                if changed:
                    script.write_text("raise RuntimeError('must never execute')")
                self.assertIsNone(a.ensure_followup('key',proposal,binding))
                a = CPUReproduction(*args)
                for _ in range(100):
                    result = a.ensure_followup('key',proposal,binding)
                    if result is not None:
                        break
                    time.sleep(.05)
                self.assertIsNotNone(result)
                self.assertEqual(a.verify_followup('key',proposal,binding,result),not changed)
                if not changed:
                    self.assertEqual(json.loads(next(path.glob('*/result.json')).read_bytes()),42)
                self.assertEqual(a.ensure_followup('key',proposal,binding),result)
