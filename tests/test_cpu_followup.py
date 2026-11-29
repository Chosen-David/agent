import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

from agent_runtime.cpu_followup import CPUReproduction, FollowupReconciliationRequired, canonical, digest


class CPUFollowupTests(unittest.TestCase):
    def test_damaged_receipt_requires_reconciliation_without_launch(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            script = root/'producer.py'
            script.write_text('print(42)')
            proposal = dict(task='key')
            adapter = CPUReproduction(root,proposal,script,digest(script.read_bytes()),digest(canonical(42)),10)
            target = root/adapter.proposal_digest
            target.mkdir()
            binding = adapter.authorize_followup(proposal)
            for data in (b'{', b'null', b'{"returncode":false}'):
                (target/'receipt.json').write_bytes(data)
                for operation in (adapter.ensure_followup, adapter.lookup_followup):
                    with self.assertRaises(FollowupReconciliationRequired):
                        operation('key',proposal,binding)
                self.assertEqual(list(target.iterdir()), [target/'receipt.json'])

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
                changed_proposal = dict(proposal,evidence=['b'])
                with self.assertRaisesRegex(ValueError,'unbound CPU calculation'):
                    a.ensure_followup('key',changed_proposal,None)
                self.assertFalse(a.verify_followup('key',changed_proposal,None,{}))
                self.assertEqual(list(path.iterdir()),[script])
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
                if not changed:
                    artifact = next(path.glob('*/result.json'))
                    artifact.write_bytes(b'{')
                    self.assertFalse(a.verify_followup('key',proposal,binding,result))
                    artifact.unlink()
                    self.assertFalse(a.verify_followup('key',proposal,binding,result))
                    self.assertEqual(a.ensure_followup('key',proposal,binding),result)

    def test_submitter_dies_before_ack_and_successor_joins_live_producer(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            script = root/'calculation.py'
            script.write_text(
                "import os,time\nfrom pathlib import Path\n"
                "with open('launches','a') as f: print(os.getpid(),file=f)\n"
                "while not Path('release').exists(): time.sleep(.01)\n"
                "print(42)")
            proposal = dict(task='original',instruction='calculate',evidence=['raw'])
            setup = (
                "import sys,time,os\nfrom pathlib import Path\n"
                "from agent_runtime.cpu_followup import CPUReproduction,canonical,digest\n"
                "root=Path(sys.argv[1]);script=root/'calculation.py'\n"
                f"proposal={proposal!r}\n"
                "adapter=CPUReproduction(root,proposal,script,digest(script.read_bytes()),digest(canonical(42)),10)\n"
                "binding=adapter.authorize_followup(proposal)\n"
                "def ensure(): return adapter.ensure_followup('original',proposal,binding)\n")
            def host(code):
                return subprocess.run([sys.executable,'-c',setup+code,str(root)],
                                      cwd=Path(__file__).resolve().parents[1],timeout=15)
            crash = host("from unittest.mock import patch\n"
                         "with patch('agent_runtime.cpu_followup.threading.Thread.start',"
                         "side_effect=lambda:os._exit(73)): ensure()\n")
            self.assertEqual(crash.returncode,73)
            target = root/digest(canonical(proposal))
            limit = time.monotonic()+5
            while not (target/'launches').exists() and time.monotonic()<limit:
                time.sleep(.01)
            self.assertTrue((target/'launches').exists())
            successor = host("assert ensure() is None\n"
                             "target=root/digest(canonical(proposal));(target/'release').touch()\n"
                             "result=ensure()\nwhile result is None: time.sleep(.01);result=ensure()\n"
                             "assert adapter.verify_followup('original',proposal,binding,result)\n")
            self.assertEqual(successor.returncode,0)
            receipt = json.loads((target/'receipt.json').read_bytes())
            self.assertEqual((target/'launches').read_text().splitlines(),[str(receipt['producer_pid'])])

    def test_pre_spawn_death_releases_claim_for_recovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            script = root/'worker.py'
            script.write_text('print(42)')
            proposal = dict(task='key')
            adapter = CPUReproduction(root,proposal,script,digest(script.read_bytes()),digest(canonical(42)),10)
            binding = adapter.authorize_followup(proposal)
            host = """import os,sys
from pathlib import Path
from unittest.mock import patch
from agent_runtime.cpu_followup import CPUReproduction,canonical,digest
root=Path(sys.argv[1]);script=root/'worker.py';p=dict(task='key')
a=CPUReproduction(root,p,script,digest(script.read_bytes()),digest(canonical(42)),10)
with patch('agent_runtime.cpu_followup.subprocess.Popen',side_effect=lambda *a,**k: os._exit(74)):
    a.ensure_followup('key',p,a.authorize_followup(p))
"""
            crashed = subprocess.run([sys.executable,'-c',host,str(root)],
                                     cwd=Path(__file__).resolve().parents[1],timeout=10)
            self.assertEqual(crashed.returncode,74)
            target = root/adapter.proposal_digest
            self.assertEqual(list(target.iterdir()),[])
            for _ in range(100):
                result = adapter.ensure_followup('key',proposal,binding)
                if result is not None:
                    break
                time.sleep(.05)
            self.assertIsNotNone(result)
            self.assertTrue(adapter.verify_followup('key',proposal,binding,result))

    def test_supervisor_loads_only_pinned_cpu_policy_and_exact_proposal(self):
        from scripts.supervise_training_continuation import load_followup_adapter
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            script = root/'producer.py'
            script.write_text('print(7)')
            proposal = dict(task='task',contract={'revision':1})
            policy = dict(schema='cpu-reproduction/v1',proposal=proposal,directory=str(root),
                          script=str(script),script_sha256=digest(script.read_bytes()),
                          result_sha256=digest(canonical(7)),timeout=10)
            path = root/'policy.json'
            path.write_text(json.dumps(policy))
            pin = digest(path.read_bytes())
            with self.assertRaisesRegex(ValueError,'explicit SHA'):
                load_followup_adapter(path)
            adapter = load_followup_adapter(path,pin)
            self.assertIsNone(adapter.authorize_followup(dict(proposal,contract={'revision':2})))
            self.assertIsNotNone(adapter.authorize_followup(proposal))
            path.write_text(json.dumps(dict(policy,timeout=1000)))
            with self.assertRaisesRegex(ValueError,'changed'):
                load_followup_adapter(path,pin)

    def test_pinned_choices_select_only_the_matching_experiment_and_recover_receipt(self):
        from scripts.supervise_training_continuation import load_followup_adapter
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            choices = []
            for number in (5,7):
                script = root/f'worker-{number}.py'
                script.write_text(f'print({number})')
                choices.append(dict(proposal=dict(task='same',instruction=str(number)),directory=str(root),
                                    script=str(script),script_sha256=digest(script.read_bytes()),
                                    result_sha256=digest(canonical(number)),timeout=10))
            path = root/'choices.json'
            def load(entries):
                path.write_text(json.dumps(dict(schema='cpu-reproduction-set/v1',choices=entries)))
                return load_followup_adapter(path,digest(path.read_bytes()))
            with self.assertRaisesRegex(ValueError,'distinct'):
                load([choices[0],choices[0]])
            a = load(choices)
            proposal = choices[1]['proposal']
            binding = a.authorize_followup(proposal)
            self.assertIsNone(a.authorize_followup(dict(task='same',instruction='other')))
            with self.assertRaisesRegex(ValueError,'unbound'):
                a.ensure_followup('same',proposal,a.authorize_followup(choices[0]['proposal']))
            a.ensure_followup('same',proposal,binding)
            recovered = load(choices)
            for _ in range(100):
                receipt = recovered.lookup_followup('same',proposal,binding)
                if receipt is not None:
                    break
                time.sleep(.05)
            self.assertTrue(recovered.verify_followup('same',proposal,binding,receipt))
            self.assertFalse((root/digest(canonical(choices[0]['proposal']))).exists())

    def test_timeout_stops_producer_group_before_late_file_write(self):
        from agent_runtime.cpu_followup import calculate
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            worker = root/'worker.py'
            marker = root/'late'
            child = f"import time;from pathlib import Path;time.sleep(1.4);Path({str(marker)!r}).touch()"
            worker.write_text(f"import subprocess,sys,time\nsubprocess.Popen([sys.executable,'-c',{child!r}])\ntime.sleep(10)")
            adapter = CPUReproduction(root,{},worker,digest(worker.read_bytes()),digest(canonical(42)),1)
            calculate(root,adapter.binding)
            receipt = json.loads((root/'receipt.json').read_bytes())
            self.assertTrue(receipt['timed_out'])
            self.assertEqual(receipt['returncode'],124)
            time.sleep(.7)
            self.assertFalse(marker.exists())

    def test_changed_input_blocks_launch_and_changed_during_run_blocks_acceptance(self):
        for change_before in (True,False):
            with self.subTest(change_before=change_before), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                raw = root/'input.json'
                raw.write_text('42')
                script = root/'worker.py'
                script.write_text(f"from pathlib import Path\np=Path({str(raw)!r})\nprint(p.read_text())\np.write_text('43')")
                proposal = dict(task='calculate')
                a = CPUReproduction(root,proposal,script,digest(script.read_bytes()),digest(canonical(42)),10,
                                    input_sha256={str(raw):digest(raw.read_bytes())})
                if change_before:
                    raw.write_text('44')
                binding = a.authorize_followup(proposal)
                for _ in range(100):
                    receipt = a.ensure_followup('calculate',proposal,binding)
                    if receipt is not None:
                        break
                    time.sleep(.05)
                self.assertIsNotNone(receipt)
                self.assertIn('input digest mismatch',receipt['error'])
                self.assertEqual('producer_pid' in receipt,not change_before)
                self.assertFalse(a.verify_followup('calculate',proposal,binding,receipt))
