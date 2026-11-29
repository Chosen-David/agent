import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent_runtime.core import Store
from agent_runtime.mission_continuation import Continuations
from agent_runtime.research_workers import Admission
from agent_runtime.resource_governor import CONTRACT_FIELDS, authorize, record_contract
from scripts.supervise_training_continuation import TrainingHost


class SourceRecovery(unittest.TestCase):
    def test_recover_original_contract_after_receipt_before_prepare(self):
        with tempfile.TemporaryDirectory() as tmp:
            host = TrainingHost.__new__(TrainingHost)
            host.folder = Path(tmp)
            host.scope = ('project', 'mission')
            store = Store(host.folder/'state')
            host.admission = Admission(store)
            authorize(store, *host.scope, 'goal-driven', 'ticket')
            record_contract(store, *host.scope, dict.fromkeys(CONTRACT_FIELDS, 'ticket'),
                            expected_revision=0, approval='initial', verify_approval=lambda *args: True)
            host.outbox = Continuations(store, *host.scope)
            host.attempt_ref = dict(claim='job', request_sha256='digest')
            contract = dict(basis=[1,0], task='wait', worktree=tmp, commit='abc', next_task='review',
                            wake_condition='terminal', nodes=[], completed=[], external_jobs=['job'],
                            evidence=['digest'], unresolved=['outcome'], target_role='primary')
            source = dict(native=dict(identity=dict(context_id='s')), answer=dict(action='retire'),
                          continuation=contract, process=dict(pid=42, start_ticks='10', boot='boot'))
            (host.folder/'source.json').write_text(json.dumps(source))
            with patch('scripts.supervise_training_continuation.process_identity', return_value=source['process']):
                self.assertIsNone(host.registered_intent())
            with patch('scripts.supervise_training_continuation.process_identity', return_value=None):
                intent = host.registered_intent()
                self.assertEqual(intent, host.registered_intent())
            self.assertIsNone(host.outbox.retirement_receipt('s', intent))
            self.assertEqual(host.outbox.advance(intent, None), 'prepared')

    def test_service_surfaces_source_failure_without_spinning_or_dispatch(self):
        import time
        with tempfile.TemporaryDirectory() as tmp:
            host = TrainingHost.__new__(TrainingHost)
            host.folder = Path(tmp)
            host.c = dict(deadline_epoch=time.time()+10)
            error = dict(error='RuntimeError', detail='source declined physical retirement')
            (host.folder/'source-error.json').write_text(json.dumps(error))
            with patch('scripts.supervise_training_continuation.time.sleep', side_effect=AssertionError):
                host.serve()
            status = json.loads((host.folder/'service.json').read_text())
            self.assertEqual(status['state'], 'source-reconciliation-required')
            self.assertEqual(status['error'], error)
