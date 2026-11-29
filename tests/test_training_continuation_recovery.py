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

    def test_missing_or_invalid_review_records_incident_and_preserves_intent(self):
        import time
        from unittest.mock import Mock
        for failure in (FileNotFoundError('review.json'), ValueError('comparison digest mismatch')):
            with self.subTest(error=failure), tempfile.TemporaryDirectory() as tmp:
                host = TrainingHost.__new__(TrainingHost)
                host.folder = Path(tmp)
                host.c = dict(deadline_epoch=time.time()+10, supervisor='host', critic_worker='critic')
                host.outbox = Mock()
                host.registered_intent = Mock(return_value='original')
                host._read_review = Mock(side_effect=failure)
                host.outbox.advance.side_effect = lambda *_: host.reviewer()
                host.serve()
                status = json.loads((host.folder/'service.json').read_text())
                self.assertEqual(status['state'], 'review-reconciliation-required')
                self.assertEqual(status['intent'], 'original')
                host.outbox.record_incident.assert_called_once()
                self.assertEqual(host.outbox.record_incident.call_args.kwargs['evidence'], 'critic')
                host.outbox.consume.assert_not_called()

    def test_revision_change_after_admission_blocks_native_successor_start(self):
        from unittest.mock import Mock
        from agent_runtime.native_opinion import NativeOpinionConsumer
        from agent_runtime.mission_outcomes import MissionStartDenied
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp)/'ledger')
            Admission(store)
            authorize(store, 'p', 'm', 'goal-driven', 'ticket')
            contract = dict.fromkeys(CONTRACT_FIELDS, 'ticket')
            def approve(body, version):
                record_contract(store, 'p', 'm', body, expected_revision=version,
                                approval='approval-'+str(version), verify_approval=lambda *args: True)
            approve(contract, 0)
            admission = Mock(store=store)
            consumer = NativeOpinionConsumer(admission, project='p', mission='m', tree=tmp, branch='b',
                output=tmp, profile=dict(command=['fixture'],timeout_seconds=1), model='fixture',
                reservation=10,load_evidence=lambda spec: {'id':'evidence'})
            server = Mock()
            def run(*args, start_fence):
                approve(dict(contract, scope='amended'), 1)
                with start_fence:
                    self.fail('stale request reached native send')
            server.run.side_effect = run
            with patch('agent_runtime.native_opinion.AppServer', return_value=server):
                with self.assertRaisesRegex(MissionStartDenied, 'stale-contract'):
                    consumer.consume_opinion('key', dict(task='t', cycle='c', opinion_mission='m',
                                                         contract_revision=1), {})
            admission.settle.assert_called_once_with('opinion-key', 0, outcome='not_started')
