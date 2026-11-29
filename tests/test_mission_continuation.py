import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from agent_runtime.core import Store
from agent_runtime.mission_continuation import Continuations
from agent_runtime.research_workers import Admission
from agent_runtime.resource_governor import CONTRACT_FIELDS, authorize, record_contract


class ContinuationCrashTests(unittest.TestCase):
    def test_restart_after_external_creation_and_duplicate_wake(self):
        with tempfile.TemporaryDirectory() as folder:
            db = Path(folder)/'research'
            store = Store(db)
            Admission(store)
            authorize(store, 'project', 'mission', 'goal-driven', 'receipt')
            record_contract(store, 'project', 'mission', dict.fromkeys(CONTRACT_FIELDS, 'receipt'),
                            expected_revision=0, approval='setup', verify_approval=lambda *args: True)
            outbox = Continuations(store, 'project', 'mission')
            contract = dict(basis=[1,0], task='review', worktree=folder, commit='abc', next_task='grade',
                            wake_condition='job exit', nodes=[], completed=['started'], external_jobs=['job1'],
                            evidence=[], unresolved=['outcome'], target_role='primary')
            intent = outbox.prepare('session-a', contract)
            with self.assertRaisesRegex(ValueError, 'different'):
                outbox.prepare('session-a', contract | {'next_task':'repeat'})
            self.assertEqual(outbox.advance(intent, None), 'prepared')
            outbox.arm(intent, 'service')
            # A real separate supervisor process durably creates the external identity,
            # then exits immediately before acknowledging it to the control ledger.
            script = """
import os, sqlite3, sys
from agent_runtime.core import Store
from agent_runtime.mission_continuation import Continuations
class Host:
    def source_stopped(self, source): return True
    def wake_ready(self, contract): return True
    def ensure_session(self, key, *args):
        with sqlite3.connect(sys.argv[3]) as db:
            db.execute('CREATE TABLE native(intent TEXT PRIMARY KEY, session TEXT)')
            db.execute('INSERT INTO native VALUES(?,?)',(key,'session-b'))
        os._exit(43)
Continuations(Store(sys.argv[1]),'project','mission').advance(sys.argv[2], Host())
"""
            native = Path(folder)/'external'
            result = subprocess.run([sys.executable,'-c',script,str(db),intent,str(native)])
            self.assertEqual(result.returncode, 43)
            class Recovered:
                def ensure_session(self, key, *args):
                    with sqlite3.connect(native) as registry:
                        return registry.execute('SELECT session FROM native WHERE intent=?',(key,)).fetchone()[0]
            restored = Continuations(Store(db), 'project', 'mission')
            self.assertEqual(restored.advance(intent, Recovered()), 'claimed')
            self.assertEqual(restored.advance(intent, None), 'claimed')
            with self.assertRaises(PermissionError):
                restored.consume(intent, 'session-b', {}, lambda *args: False)
            restored.consume(intent, 'session-b', {'read':intent}, lambda *args: True)
            self.assertEqual(restored.advance(intent, None), 'consumed')

    def test_supervisor_ack_precedes_retirement_and_verified_consumption(self):
        with tempfile.TemporaryDirectory() as folder:
            store = Store(Path(folder)/'db')
            Admission(store)
            authorize(store, 'p', 'm', 'goal-driven', 'ticket')
            record_contract(store, 'p', 'm', dict.fromkeys(CONTRACT_FIELDS, 'ticket'),
                            expected_revision=0, approval='setup', verify_approval=lambda *args: True)
            c = Continuations(store, 'p', 'm')
            payload = dict(basis=[1,0], task='run', worktree=folder, commit='abc', next_task='review',
                           wake_condition='job1 terminal', nodes=[], completed=[], external_jobs=['job1'],
                           evidence=[], unresolved=[], target_role='primary')
            key = c.prepare('old', payload)
            class Host:
                stopped = ready = accepted = False
                receipt = None
                launches = 0
                def accepts(self, scope, source, contract):
                    return self.accepted
                def source_stopped(self, source):
                    return self.stopped
                def wake_ready(self, contract):
                    return self.ready
                def ensure_session(self, *args):
                    self.launches += 1
                    return 'new'
                def lookup_consumption(self, key, session):
                    return self.receipt
                def verify_consumption(self, key, session, contract, receipt):
                    with store.transaction() as db:
                        return db.execute('SELECT 1').fetchone()[0] == 1 and receipt == {'packet_for': key}
            host = Host()
            self.assertIsNone(c.retirement_receipt('old', key))
            self.assertEqual(c.poll('service', host)[key], 'awaiting-supervisor')
            host.accepted = host.ready = True
            self.assertEqual(c.poll('service', host)[key], 'armed')
            incident = dict(reason='missing signed review', recovery='obtain authenticated review', evidence='critic')
            for _ in range(2):
                c.record_incident(key, 'service', **incident)
            with self.assertRaises(ValueError):
                c.record_incident(key, 'different-service', **incident)
            recovered = Continuations(Store(store.path), 'p', 'm').incidents(key)
            self.assertEqual(len(recovered), 1)
            self.assertEqual(recovered[0]['stage'], 'armed')
            self.assertEqual(recovered[0]['recovery'], incident['recovery'])
            self.assertEqual(c.retirement_receipt('old', key)['supervisor'], 'service')
            with self.assertRaisesRegex(ValueError, 'identity mismatch'):
                c.retirement_receipt('different', key)
            self.assertEqual(host.launches, 0)
            host.stopped = True
            self.assertEqual(c.poll('service', host)[key], 'claimed')
            self.assertEqual(c.poll('other-service', host), {})
            host.receipt = {'packet_for':key}
            self.assertEqual(c.poll('service', host)[key], 'consumed')
            self.assertEqual(c.poll('service', host), {})
            self.assertEqual(host.launches, 1)
