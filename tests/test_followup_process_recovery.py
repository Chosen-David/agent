"""CPU integration: restarting an observer must not resubmit an accepted local job."""
import json
import multiprocessing
from pathlib import Path
import sqlite3
import tempfile
import time
import unittest

from agent_runtime.core import Store
from agent_runtime.research_handoff import ResearchHandoff
from agent_runtime.research_workers import Admission
from agent_runtime.resource_governor import CONTRACT_FIELDS, authorize, record_contract
from scripts.supervise_training_continuation import TrainingHost


class LocalQueue:
    def __init__(self, root):
        self.root = root

    def authorize_followup(self, proposal):
        return {'action': 'square', 'operand': 7}

    def ensure_followup(self, key, proposal, binding):
        with sqlite3.connect(self.root/'jobs') as db:
            db.execute('INSERT OR IGNORE INTO jobs(id,operand) VALUES(?,?)',(key,binding['operand']))
            value, = db.execute('SELECT result FROM jobs WHERE id=?',(key,)).fetchone()
        return None if value is None else {'result':value}

    def verify_followup(self, key, proposal, binding, result):
        return result['result'] == binding['operand']**2


def supervise(root):
    host = TrainingHost.__new__(TrainingHost)
    host.folder = root
    host.scope = ('project','mission')
    host.admission = Admission(Store(root/'ledger'))
    host.followup_adapter = LocalQueue(root)
    host.c = dict(catalog=str(root/'catalog'),poll_seconds=1,deadline_epoch=time.time()+30,
                  contract_approval=dict(id='ticket',sha256='a'*64))
    host.advance_verified_task('original',1)


def finish_job(path):
    with sqlite3.connect(path) as db:
        key,operand = db.execute('SELECT id,operand FROM jobs WHERE result IS NULL').fetchone()
        db.execute('UPDATE jobs SET result=?,executions=executions+1 WHERE id=?',(operand**2,key))


class ProcessRecovery(unittest.TestCase):
    def test_competing_retired_observer_exits_before_host_initialization(self):
        import os
        import subprocess
        import sys
        from agent_runtime.file_lock import try_owner_lock
        from scripts.supervise_training_continuation import ROOT

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = root/'config.json'
            config.write_text('{}')
            observer = root/'retired-followup'
            observer.mkdir()
            with try_owner_lock(observer/'service-worker.lock') as owner:
                self.assertTrue(owner)
                child = subprocess.run([sys.executable, str(ROOT/'scripts/supervise_training_continuation.py'),
                                        'await_retired_followup', str(config)], capture_output=True,
                                       env=dict(os.environ, HOME=tmp), timeout=10)
            self.assertEqual(child.returncode, os.EX_TEMPFAIL, child.stderr)
            self.assertFalse((root/'.local/share/chosen-agent-experiments').exists())
            self.assertFalse((root/'await_retired_followup-error.json').exists())

    def test_replacement_supervisor_recovers_original_pending_job(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            store = Store(root/'ledger')
            Admission(store)
            authorize(store,'project','mission','goal-driven','ticket')
            record_contract(store,'project','mission',dict.fromkeys(CONTRACT_FIELDS,'ticket'),
                            expected_revision=0,approval='ticket',verify_approval=lambda *args:True)
            catalog = ResearchHandoff(root/'catalog')
            try:
                catalog.record_verified_followup('original','mission','endpoint:original',
                    dict(next_task='square the input',disposition='adopt',evidence=['input']),
                    contract=dict(project='project',revision=1,approval='ticket',contract_sha256='a'*64))
            finally:
                catalog.db.close()
            with sqlite3.connect(root/'jobs') as db:
                db.execute('CREATE TABLE jobs(id PRIMARY KEY,operand,result,executions DEFAULT 0)')
            ctx = multiprocessing.get_context('spawn')
            first = ctx.Process(target=supervise,args=(root,))
            first.start()
            try:
                until = time.monotonic()+10
                while not (root/'followup-status.json').exists():
                    if not first.is_alive() or time.monotonic()>until:
                        self.fail('first supervisor did not record the pending job')
                    time.sleep(0.02)
                self.assertEqual(json.loads((root/'followup-status.json').read_bytes())['state'],'pending')
            finally:
                first.kill()
                first.join(5)
            self.assertFalse(first.is_alive())
            worker = ctx.Process(target=finish_job,args=(root/'jobs',))
            worker.start()
            worker.join(10)
            self.assertEqual(worker.exitcode,0)
            replacement = ctx.Process(target=supervise,args=(root,))
            replacement.start()
            replacement.join(10)
            self.assertEqual(replacement.exitcode,0)
            with sqlite3.connect(root/'jobs') as db:
                self.assertEqual(db.execute('SELECT id,result,executions FROM jobs').fetchall(),[('original',49,1)])
            with sqlite3.connect(root/'catalog') as db:
                self.assertEqual(db.execute('SELECT task,state FROM research_followup_tasks').fetchall(),
                                 [('original','completed')])

    def test_guard_restarts_signal_crash_but_not_an_application_error(self):
        import sys
        from unittest.mock import patch
        from scripts.supervise_training_continuation import guard_service
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            marker = root/'started'
            child = ("import os,signal,sys; from pathlib import Path; p=Path(sys.argv[1]); "
                     "seen=p.exists(); p.touch(); "
                     "sys.exit(0) if seen else os.kill(os.getpid(),signal.SIGKILL)")
            command = [sys.executable,'-c',child,str(marker)]
            with patch('scripts.supervise_training_continuation.time.sleep'):
                self.assertEqual(guard_service(root,'mission-key',command,time.time()+10),0)
                self.assertEqual(guard_service(root,'mission-key',[sys.executable,'-c','exit(7)'],time.time()+10),7)
            self.assertEqual(json.loads((root/'service-crashes.json').read_bytes())['failures'],1)

    def test_replacement_guard_waits_for_live_worker_without_using_crash_budget(self):
        import sys
        from unittest.mock import patch
        from agent_runtime.file_lock import try_owner_lock
        from scripts.supervise_training_continuation import guard_service
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            receipt = root/'started'
            command = [sys.executable,'-c','import sys;open(sys.argv[1],"x").close()',str(receipt)]
            held = try_owner_lock(root/'service-worker.lock')
            self.assertTrue(held.__enter__())
            def original_exits(delay):
                self.assertFalse(receipt.exists())
                held.__exit__(None,None,None)
            with patch('scripts.supervise_training_continuation.time.sleep',side_effect=original_exits) as wait:
                self.assertEqual(guard_service(root,'scope',command,time.time()+10),0)
            wait.assert_called_once()
            self.assertTrue(receipt.exists())
            self.assertFalse((root/'service-crashes.json').exists())
