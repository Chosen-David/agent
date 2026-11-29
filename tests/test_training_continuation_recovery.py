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
    def test_source_can_decline_retirement_without_optional_usage_notification(self):
        import os
        from contextlib import ExitStack, nullcontext
        from unittest.mock import Mock
        from scripts import supervise_training_continuation as supervisor
        with tempfile.TemporaryDirectory() as tmp, ExitStack() as patches:
            host = TrainingHost.__new__(TrainingHost)
            host.folder = Path(tmp)
            host.c = dict(source_worker='source',cycle='trial',reservation=100,model='model',catalog='catalog')
            host.scope = ('project','mission')
            host.attempt = lambda: {'recorded_status':'running'}
            host.bind_source = lambda: ('job',1)
            host.admission = Mock()
            host.admission.store.transaction.side_effect = lambda:nullcontext(None)
            host.graph = Mock()
            host.profile = dict(command='fixture',timeout_seconds=1)
            server = Mock()
            server.process.pid = os.getpid()
            server.run.return_value = ({'context_id':'source'}, {'action':'continue'}, {'usage':None})
            packet = dict(role='primary',focus=['job'],basis=[1,1],state_sha256='hash')
            for name,value in dict(git='branch',AppServer=server,read_view_snapshot={},
                                   registry_view={},compile_packet=packet,session_input='packet',
                                   start_fence=nullcontext()).items():
                patches.enter_context(patch.object(supervisor,name,return_value=value))
            with self.assertRaisesRegex(RuntimeError,'declined physical retirement'):
                host.source()
            self.assertEqual(json.loads((host.folder/'source.json').read_bytes())['answer']['action'],'continue')
            host.admission.settle.assert_called_once_with('source',None,outcome='insufficient')

    def test_pending_review_can_poll_while_another_writer_holds_the_ledger(self):
        with tempfile.TemporaryDirectory() as tmp:
            host = TrainingHost.__new__(TrainingHost)
            host.admission = Admission(Store(Path(tmp)/'ledger'))
            host.c = {'critic_worker': 'waiting'}
            with host.admission.store.transaction() as writer:
                writer.execute("INSERT INTO services VALUES ('pending', 1)")
                self.assertIsNone(host.reviewer())

    def test_invalid_task_binding_can_be_corrected_before_source_claim(self):
        from unittest.mock import Mock
        host = TrainingHost.__new__(TrainingHost)
        host.attempt = lambda: {'recorded_status': 'running'}
        host.admission = Mock()
        host.bind_source = Mock(side_effect=RuntimeError('passed binding preflight'))
        host.c = {'source_task_binding': {'project_root': 'relative', 'task_id': 'task'}}
        with self.assertRaisesRegex(ValueError, 'absolute project root'):
            host.source()
        host.bind_source.assert_not_called()
        host.admission.reserve.assert_not_called()
        with tempfile.TemporaryDirectory() as tmp:
            host.c['source_task_binding']['project_root'] = tmp
            with patch('scripts.supervise_training_continuation.task_navigation', return_value={}) as nav:
                with self.assertRaisesRegex(RuntimeError, 'passed binding preflight'):
                    host.source()
                nav.assert_called_once_with(Path(tmp), task_ids=['task'], summary_chars=256,
                                            progress_chars=64, limit=1, max_chars=4096)
        host.bind_source.assert_called_once_with()

    def test_endpoint_reconciliation_never_starts_a_missing_successor(self):
        from unittest.mock import Mock
        host = TrainingHost.__new__(TrainingHost)
        host.reviewer = lambda: {'critic_review': {'incidence':'incident'}}
        host.attempt = lambda: {'recorded_status':'awaiting-validation','returncode':0}
        host.approved_contract = lambda revision: {'acceptance':'approved'}
        host.c = {'critic_worker':'critic'}
        host.scope = ('p','m')
        host.attempt_ref = {'run_id':'run'}
        host.consumer = Mock()
        host.consumer.lookup_opinion_consumption.return_value = None
        for state in ('waiting-for-original-receipt','no-successor-claim','successor-not-started',
                      'successor-reconciliation-required'):
            host.consumer.missing_receipt_state.return_value = state
            self.assertEqual(host.reconcile_endpoint(),state)
        host.consumer.ensure_opinion_consumption.assert_not_called()
        host.consumer.pending_endpoint.assert_not_called()

    def test_post_ack_reconciliation_requires_original_owner_job_and_verified_receipt(self):
        from unittest.mock import Mock
        from scripts.supervise_training_continuation import SuccessorReconciliationError
        with tempfile.TemporaryDirectory() as tmp:
            host = TrainingHost.__new__(TrainingHost)
            host.folder = Path(tmp)
            host.admission = Admission(Store(host.folder/'db'))
            host.scope = ('project','mission')
            host.c = {'supervisor':'supervisor'}
            host.attempt_ref = {'claim':'job'}
            host.verify_successor_delivery = Mock(return_value=True)
            Continuations(host.admission.store,*host.scope)
            self.assertEqual(host.reconcile_retired_followup(),'waiting-for-source')
            (host.folder/'intent.json').write_text(json.dumps(dict(source='source',intent='key')))
            with host.admission.store.transaction() as db:
                db.execute('INSERT INTO mission_continuations VALUES(?,?,?,?,?,?,?,?,?)',
                    (*host.scope,'source','key',json.dumps({'external_jobs':['job']}),'armed',
                     'supervisor',None,None))
            self.assertEqual(host.reconcile_retired_followup(),'waiting-for-original-receipt')
            host.verify_successor_delivery.assert_not_called()
            with host.admission.store.transaction() as db:
                db.execute("UPDATE mission_continuations SET state='prepared',supervisor=NULL")
            self.assertEqual(host.reconcile_retired_followup(),'waiting-for-original-receipt')
            with host.admission.store.transaction() as db:
                db.execute("UPDATE mission_continuations SET supervisor='other',state='armed'")
            with self.assertRaisesRegex(SuccessorReconciliationError,'owner'):
                host.reconcile_retired_followup()
            with host.admission.store.transaction() as db:
                db.execute("UPDATE mission_continuations SET supervisor='supervisor'")
                db.execute("UPDATE mission_continuations SET state='consumed',session='s',receipt='{}'")
            self.assertEqual(host.reconcile_retired_followup(),'consumed')
            host.verify_successor_delivery.assert_called_once_with('key','s',{'external_jobs':['job']},{})
            with host.admission.store.transaction() as db:
                db.execute("UPDATE mission_continuations SET contract=?", (json.dumps(
                    dict(external_jobs=['job'],basis=[1,0])),))
            (host.folder/'intent.json').unlink()
            source_path = host.folder/'source.json'
            source_path.write_text(json.dumps(dict(native=dict(identity=dict(context_id='unrelated')))))
            self.assertEqual(host.reconcile_retired_followup(),'waiting-for-source')
            source_path.write_text(json.dumps(dict(native=dict(identity=dict(context_id='source')))))
            host.followup_adapter = object()
            host.advance_verified_task = Mock(return_value='awaiting-authorization')
            self.assertEqual(host.reconcile_retired_followup(),
                             dict(delivery='consumed',followup='awaiting-authorization'))
            host.advance_verified_task.assert_called_once_with('key',1)
            host.attempt_ref['claim'] = 'other'
            with self.assertRaises(SuccessorReconciliationError):
                host.reconcile_retired_followup()

    def test_observer_waits_through_source_and_receipt_then_returns_executor_state(self):
        from unittest.mock import Mock
        host = TrainingHost.__new__(TrainingHost)
        host.c = dict(deadline_epoch=10,poll_seconds=3)
        delivered = dict(delivery='consumed',followup='awaiting-authorization')
        host.reconcile_retired_followup = Mock(side_effect=[
            'waiting-for-source','waiting-for-original-receipt',delivered])
        with patch('scripts.supervise_training_continuation.time.time',side_effect=[2,9]), patch(
                'scripts.supervise_training_continuation.time.sleep') as sleep:
            self.assertEqual(host.await_retired_followup(),delivered)
        self.assertEqual([call.args for call in sleep.call_args_list],[(3,),(1,)])
        host.reconcile_retired_followup = Mock(return_value='waiting-for-original-receipt')
        with patch('scripts.supervise_training_continuation.time.time',return_value=11):
            with self.assertRaisesRegex(TimeoutError,'original continuation retained'):
                host.await_retired_followup()

    def test_restart_after_catalog_commit_before_continuation_ack(self):
        import sqlite3
        import time
        from unittest.mock import Mock
        with tempfile.TemporaryDirectory() as tmp:
            host = TrainingHost.__new__(TrainingHost)
            host.folder = Path(tmp)
            host.scope = ('project','mission')
            host.c = dict(supervisor='supervisor',deadline_epoch=time.time()+30,
                          catalog=str(host.folder/'catalog'), contract_approval=dict(id='approval',sha256='a'*64))
            store = Store(host.folder/'ledger')
            Admission(store)
            host.outbox = Continuations(store,*host.scope)
            with store.transaction() as db:
                db.execute('INSERT INTO mission_continuations VALUES(?,?,?,?,?,?,?,?,?)',
                    (*host.scope,'source','key',json.dumps({'basis':[1,0]}),'claimed','supervisor','session',None))
            host.registered_intent = lambda: 'key'
            host.spec = lambda key: {'contract_revision':1}
            host.evidence = lambda spec: {'critic_review':'review'}
            host.reviewer = lambda: {'critic_review':'review'}
            host.attempt = lambda: {'claim':'original-job'}
            host.consumer = Mock()
            host.consumer.lookup_opinion_consumption.return_value = dict(consumer_session='session',
                next_task='check counterevidence',evidence=['raw'],disposition='adapt')
            host.consumer.verify_opinion_consumption.return_value = True
            host.consumer._receipt.return_value = {'native':'{}'}
            record = host.record_followup
            def crash_after_commit(*args):
                record(*args)
                raise RuntimeError('interrupted after catalog commit')
            with patch.object(host,'record_followup',side_effect=crash_after_commit):
                with self.assertRaisesRegex(RuntimeError,'interrupted after catalog commit'):
                    host.serve()
            with store.transaction() as db:
                self.assertEqual(db.execute('SELECT state FROM mission_continuations').fetchone()[0],'claimed')
            host.outbox = Continuations(Store(host.folder/'ledger'),*host.scope)
            host.serve()
            with sqlite3.connect(host.c['catalog']) as db:
                self.assertEqual(db.execute('SELECT task,state FROM research_followup_tasks').fetchall(),
                                 [('key','proposed')])
            with store.transaction() as db:
                self.assertEqual(db.execute('SELECT state FROM mission_continuations').fetchone()[0],'consumed')
            host.consumer.ensure_opinion_consumption.assert_not_called()

    def test_trusted_followup_adapter_runs_once_and_stale_contract_is_blocked(self):
        from agent_runtime.research_handoff import ResearchHandoff
        from scripts.supervise_training_continuation import load_followup_adapter
        with tempfile.TemporaryDirectory() as tmp:
            host = TrainingHost.__new__(TrainingHost)
            host.folder = Path(tmp)
            host.scope = ('p','m')
            host.c = dict(catalog=str(host.folder/'catalog'),deadline_epoch=2**40,contract_approval=dict(id='ticket',sha256='a'*64))
            host.admission = Admission(Store(host.folder/'ledger'))
            store = host.admission.store
            authorize(store,*host.scope,'goal-driven','ticket')
            record_contract(store,*host.scope,dict.fromkeys(CONTRACT_FIELDS,'ticket'),
                            expected_revision=0,approval='ticket',verify_approval=lambda *args:True)
            catalog = ResearchHandoff(host.c['catalog'])
            self.addCleanup(catalog.db.close)
            for key in ('first','second'):
                catalog.record_verified_followup(key,'m','endpoint:'+key,
                    dict(next_task='compute',evidence=['raw'],disposition='adopt'),
                    contract=dict(project='p',revision=1,approval='ticket',contract_sha256='a'*64))
            plugin = host.folder/'adapter.py'
            plugin.write_text("from pathlib import Path\n"
                              "def authorize_followup(p): return {'capability':'compute'}\n"
                              "def ensure_followup(key,p,b):\n"
                              "    Path(__file__).with_name(key).touch(exist_ok=False)\n"
                              "    return {'value':sum([1,2])}\n"
                              "def verify_followup(key,p,b,r): return r['value']==3\n")
            import hashlib
            digest = hashlib.sha256(plugin.read_bytes()).hexdigest()
            host.followup_adapter = load_followup_adapter(plugin,digest)
            plugin.write_text("raise AssertionError('changed adapter must never run')")
            with self.assertRaisesRegex(ValueError,'changed since selection'):
                load_followup_adapter(plugin,digest)
            catalog.record_verified_followup('foreign','another-mission','endpoint:foreign',
                dict(next_task='compute',evidence=['raw'],disposition='adopt'),
                contract=dict(project='p',revision=1,approval='ticket',contract_sha256='a'*64))
            self.assertEqual(host.advance_verified_task('foreign',1),'awaiting-authorization')
            waiting = json.loads((host.folder/'followup-status.json').read_bytes())
            self.assertEqual((waiting['task'], waiting['contract_revision'], waiting['state']),
                             ('foreign', 1, 'awaiting-authorization'))
            self.assertIn('matching binding', waiting['recovery'])
            self.assertNotIn('next_poll_epoch', waiting)
            self.assertFalse((host.folder/'foreign').exists())
            host.advance_verified_task('first',1)
            host.advance_verified_task('first',1)
            self.assertEqual(json.loads((host.folder/'followup-status.json').read_bytes())['state'],'completed')
            def amend_during_authorization(proposal):
                record_contract(store,*host.scope,dict(dict.fromkeys(CONTRACT_FIELDS,'ticket'),scope='new scope'),
                                expected_revision=1,approval='new-ticket',verify_approval=lambda *args:True)
                return {'capability':'compute'}
            host.followup_adapter.authorize_followup = amend_during_authorization
            host.advance_verified_task('second',1)
            self.assertEqual(json.loads((host.folder/'followup-status.json').read_bytes())['state'],'stale-contract')
            self.assertFalse((host.folder/'second').exists())

    def test_followup_poll_keeps_original_key_without_reopening_model(self):
        import time
        from unittest.mock import Mock
        with tempfile.TemporaryDirectory() as tmp:
            host = TrainingHost.__new__(TrainingHost)
            host.folder = Path(tmp)
            host.c = dict(deadline_epoch=time.time()+60,poll_seconds=2)
            host.followup_adapter = object()
            host._advance_followup_once = Mock(side_effect=['busy','retry-admission','pending','completed'])
            def wait(delay):
                status=json.loads((host.folder/'followup-status.json').read_bytes())
                self.assertIn(status['state'],('busy','pending','retry-admission'))
                self.assertIn('next_poll_epoch',status)
            with patch('scripts.supervise_training_continuation.time.sleep',side_effect=wait):
                self.assertEqual(host.advance_verified_task('original',2),'completed')
            self.assertEqual([call.args for call in host._advance_followup_once.call_args_list],
                             [('original',2)]*4)

    def test_followup_deadline_after_wait_precedes_next_submit(self):
        from unittest.mock import Mock
        with tempfile.TemporaryDirectory() as tmp:
            host = TrainingHost.__new__(TrainingHost)
            host.folder = Path(tmp)
            host.c = dict(deadline_epoch=10,poll_seconds=30)
            host.followup_adapter = object()
            host._advance_followup_once = Mock(return_value='pending')
            clock = [9]
            def sleep(delay):
                clock[0] += delay
            with patch('scripts.supervise_training_continuation.time.time',side_effect=lambda:clock[0]), patch(
                    'scripts.supervise_training_continuation.time.sleep',side_effect=sleep):
                with self.assertRaises(TimeoutError):
                    host.advance_verified_task('original',1)
            host._advance_followup_once.assert_called_once_with('original',1)
            self.assertEqual(json.loads((host.folder/'followup-status.json').read_bytes())['state'],
                             'observation-expired')

    def test_verified_retirement_successor_enqueues_before_ack(self):
        from unittest.mock import Mock
        host = TrainingHost.__new__(TrainingHost)
        host.spec = Mock(return_value={'contract_revision':2})
        host.evidence = Mock(return_value={'critic_review':'review'})
        host.consumer = Mock()
        host.record_followup = Mock()
        receipt = {'consumer_session':'s'}
        for session,revision,verified in [('other',2,True),('s',1,True),('s',2,False)]:
            host.consumer.verify_opinion_consumption.return_value = verified
            self.assertFalse(host.verify_successor_delivery('key',session,{'basis':[revision,0]},receipt))
        host.record_followup.assert_not_called()
        host.consumer.verify_opinion_consumption.return_value = True
        host.record_followup.side_effect = OSError('catalog unavailable')
        with self.assertRaises(OSError):
            host.verify_successor_delivery('key','s',{'basis':[2,0]},receipt)
        host.record_followup.side_effect = None
        self.assertTrue(host.verify_successor_delivery('key','s',{'basis':[2,0]},receipt))
        host.record_followup.assert_called_with('key',2,receipt)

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

    def test_service_recovers_continue_decision_when_source_error_file_is_lost(self):
        import time
        from agent_runtime.plan_review import sha
        with tempfile.TemporaryDirectory() as tmp:
            host = TrainingHost.__new__(TrainingHost)
            host.folder = Path(tmp)
            host.scope = ('p','m')
            host.admission = Admission(Store(host.folder/'state'))
            host.outbox = Continuations(host.admission.store,*host.scope)
            host.c = dict(deadline_epoch=time.time()+10)
            answer = dict(action='continue',next_task='compare the baseline',reason='evidence is available')
            record = dict(native=dict(identity=dict(context_id='original'),status='completed',
                                      response_sha256=sha(answer)),answer=answer,
                          process=dict(pid=42,start_ticks='1',boot='previous'))
            (host.folder/'source.json').write_text(json.dumps(record))
            with patch.object(host.outbox,'arm',side_effect=AssertionError), patch(
                    'scripts.supervise_training_continuation.process_identity',return_value=None), patch(
                    'scripts.supervise_training_continuation.time.sleep',side_effect=AssertionError):
                host.serve()
            status = json.loads((host.folder/'service.json').read_bytes())
            self.assertEqual((status['state'],status['source'],status['decision'],status['next_task']),
                             ('source-reconciliation-required','original','continue','compare the baseline'))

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

    def test_correctly_sealed_review_is_scoped_to_its_contract_revision(self):
        import hashlib
        from scripts.supervise_training_continuation import ReviewSealError
        with tempfile.TemporaryDirectory() as tmp:
            host = TrainingHost.__new__(TrainingHost)
            host.scope = ('project', 'mission')
            host.admission = Admission(Store(Path(tmp)/'ledger'))
            host.attempt_ref = dict(run_id='training', claim='claim', owner='owner')
            comparison = Path(tmp)/'comparison.json'
            comparison.write_text(json.dumps(dict(claim='claim', owner='owner')))
            host.c = dict(critic_worker='critic', existing_contract_revision=2,
                          comparison=str(comparison), watchdog_project='project')
            artifact = Path(tmp)/'review.json'
            artifact.write_text(json.dumps(dict(incidence='incident',
                source_sha256=hashlib.sha256(comparison.read_bytes()).hexdigest())))
            seal = dict(name=artifact.name, sha256=hashlib.sha256(artifact.read_bytes()).hexdigest())
            with host.admission.store.transaction() as db:
                db.execute("""INSERT INTO agent_claims(identity,project,mission,cycle,binding,reserved,released,outcome)
                    VALUES('critic','project','mission','training',?,1,1,'accepted')""", (json.dumps(dict(output=tmp)),))
                db.execute('CREATE TABLE research_dispatch(project,incident,role,receipt)')
                db.execute("INSERT INTO research_dispatch VALUES('project','incident','critic',?)",
                           (json.dumps(dict(execution_id='critic',artifact=str(artifact))),))
            for revision in (None, 1, True, 2):
                with host.admission.store.transaction() as db:
                    db.execute("UPDATE agent_claims SET process_record=? WHERE identity='critic'",
                               (json.dumps(dict(accepted_artifact=seal, contract_revision=revision)),))
                if type(revision) is int and revision == 2:
                    self.assertEqual(host.reviewer()['endpoint_comparison']['claim'], 'claim')
                else:
                    with self.assertRaisesRegex(ReviewSealError, 'contract revision'):
                        host.reviewer()

            host.c['endpoint_review'] = dict(worker=dict(expected_head='a'*40))
            for head in (None, 'b'*40, 'a'*40):
                with host.admission.store.transaction() as db:
                    db.execute("UPDATE agent_claims SET binding=? WHERE identity='critic'",
                               (json.dumps(dict(output=tmp, head=head)),))
                if head == 'a'*40:
                    self.assertIsNotNone(host.reviewer())
                else:
                    with self.assertRaisesRegex(ReviewSealError, 'specified commit'):
                        host.reviewer()

    def test_successor_graph_changes_keep_original_wake_boundary_after_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp)/'ledger')
            host = TrainingHost.__new__(TrainingHost)
            host.scope = ('project','mission')
            host.admission = Admission(store)
            def append(revision):
                with store.transaction() as db:
                    db.execute("INSERT INTO mission_graph_events VALUES (?,?,?,?,?,?,?)",
                               (*host.scope,revision,1,str(revision),'question',
                                json.dumps(dict(summary='pending question',links={}))))
            append(1)
            append(2)
            changes = host.successor_graph_changes('first',[1,1])
            self.assertEqual([n['revision'] for n in changes['nodes']], [2])
            append(3)
            host.admission = Admission(Store(Path(tmp)/'ledger'))
            self.assertEqual(host.successor_graph_changes('first',[1,1]), changes)
            self.assertEqual(host.successor_graph_changes('second',[1,1])['through'], 3)
            from scripts.supervise_training_continuation import SuccessorReconciliationError
            with store.transaction() as db:
                db.execute("DELETE FROM mission_graph_events WHERE project=? AND mission=? AND revision=2",
                           host.scope)
            with self.assertRaisesRegex(SuccessorReconciliationError, 'incomplete successor graph history'):
                host.successor_graph_changes('first',[1,1])
            append(2)
            self.assertEqual(host.successor_graph_changes('first',[1,1]), changes)
            with store.transaction() as db:
                db.execute("UPDATE mission_graph_events SET payload=? WHERE project=? AND mission=? AND revision=2",
                           (json.dumps(dict(summary='different conclusion',links={})),*host.scope))
            with self.assertRaisesRegex(SuccessorReconciliationError, 'sealed successor graph history changed'):
                host.successor_graph_changes('first',[1,1])


    def test_registered_versions_deliver_their_original_evidence_format(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp)/'ledger')
            host = TrainingHost.__new__(TrainingHost)
            host.scope = ('p','m')
            host.admission = Admission(store)
            host.c = dict(cycle='cycle')
            host.approved_contract = lambda revision: dict(acceptance='original')
            authorize(store,*host.scope,'goal-driven','ticket')
            record_contract(store,*host.scope,dict.fromkeys(CONTRACT_FIELDS,'ticket'),
                            expected_revision=0,approval='ticket',verify_approval=lambda *args:True)
            outbox = Continuations(store,*host.scope)
            graph = outbox.graph
            graph.append('q','question','measure loss',links={},basis=(1,0))
            contract = dict(basis=[1,1], nodes=['q'], completed=[], evidence=[], unresolved=['loss'],
                            external_jobs=['job'], target_role='primary', worktree='/tree',
                            commit='sha', task='trial', next_task='read endpoint', wake_condition='exit')
            intents = [outbox.prepare(str(version),dict(contract,successor_context_version=version))
                       for version in (1,2,3,4)]
            graph.append('trial','experiment','measure',links={'tests':['q']},basis=(1,1))
            graph.append('result','evidence','negative',links={'observed_in':['trial']},
                         basis=(1,2),source='raw:trial')
            graph.append('stop','decision','drop trial',links={'about':['q'],'based_on':['result']},
                         basis=(1,3),action='prune')
            handoffs = [host.spec(intent)['handoff'] for intent in intents]
            self.assertNotIn('graph_changes',handoffs[0])
            v2, v3 = [handoff['graph_changes']['nodes'] for handoff in handoffs[1:3]]
            self.assertEqual([node['id'] for node in v3], ['trial','result','stop'])
            self.assertNotIn('source',v2[1])
            self.assertNotIn('action',v2[2])
            self.assertEqual(v3[1]['source'],'raw:trial')
            self.assertEqual(v3[2]['action'],'prune')
            host.reviewer = lambda: {'critic_review':'opinion'}
            host.attempt_ref = {'claim':'job'}
            for intent in intents[:-1]:
                self.assertNotIn('graph:3:result',host.evidence(host.spec(intent)))
            spec = host.spec(intents[-1])
            pointer = host.evidence(spec)['graph:3:result']['pointer']
            value = {'contract':spec}
            for part in pointer.strip('/').split('/'):
                value = value[int(part)] if isinstance(value,list) else value[part]
            self.assertEqual((value['summary'],value['source']),('negative','raw:trial'))

    def test_new_successor_packet_preserves_unresolved_work_and_legacy_digest(self):
        from unittest.mock import Mock
        host = TrainingHost.__new__(TrainingHost)
        host.scope = ('project','mission')
        host.c = dict(cycle='c',contract=dict(acceptance='target'))
        host.approved_contract = Mock(return_value=host.c['contract'])
        host.admission = Mock()
        from contextlib import nullcontext
        db = Mock()
        host.admission.store.transaction.side_effect = lambda: nullcontext(db)
        contract = dict(basis=[1,3],nodes=['n'],completed=['trained'],unresolved=['counterexample'],
                        next_task='check endpoint',evidence=['raw'],worktree='/tree',commit='sha',
                        external_jobs=['training'])
        db.execute.return_value.fetchone.return_value = dict(contract=json.dumps(contract))
        legacy = host.spec('old')
        self.assertNotIn('handoff',legacy)
        db.execute.return_value.fetchone.return_value = dict(contract=json.dumps(dict(contract,successor_context_version=1)))
        self.assertEqual(host.spec('new'),dict(legacy,handoff=contract))
        self.assertEqual(db.execute.call_args.args[1],('project','mission','new'))
        pending = [dict(task='review-gap', revision=1, instruction='analyze counterexample', state='proposed')]
        updated = dict(contract,successor_context_version=1,followup_tasks_at_retirement=pending)
        db.execute.return_value.fetchone.return_value = dict(contract=json.dumps(updated))
        self.assertEqual(host.spec('pending')['handoff']['followup_tasks_at_retirement'],pending)

    def test_missing_opinion_receipt_uses_durable_claim_outcome(self):
        from agent_runtime.native_opinion import NativeOpinionConsumer
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp)/'ledger')
            admission = Admission(store)
            consumer = NativeOpinionConsumer(admission,project='p',mission='m',tree=tmp,branch='b',
                output=tmp,profile={},model='fixture',reservation=10,load_evidence=None)
            self.assertEqual(consumer.missing_receipt_state('key'),'no-successor-claim')
            with store.transaction() as db:
                db.execute("""INSERT INTO agent_claims(identity,project,mission,cycle,binding,reserved)
                    VALUES('opinion-key','p','m','cycle','{}',10)""")
            self.assertEqual(consumer.missing_receipt_state('key'),'waiting-for-original-receipt')
            admission.settle('opinion-key',0,outcome='not_started')
            self.assertEqual(consumer.missing_receipt_state('key'),'successor-not-started')

    def test_standalone_pending_observation_survives_restart_without_releasing_claim(self):
        from agent_runtime.native_opinion import NativeOpinionConsumer
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp)/'ledger')
            admission = Admission(store)
            with store.transaction() as db:
                db.execute("""INSERT INTO agent_claims(identity,project,mission,cycle,binding,reserved)
                    VALUES('opinion-key','p','m','cycle','{}',10)""")
            for _ in range(2):
                consumer = NativeOpinionConsumer(admission,project='p',mission='m',tree=tmp,branch='b',
                    output=tmp,profile={},model='fixture',reservation=10,load_evidence=None)
                self.assertEqual(consumer.pending_endpoint('key'),'waiting-for-original-receipt')
            with store.transaction() as db:
                from unittest.mock import Mock
                from agent_runtime.mission_views import read_view_snapshot
                graph = Mock(scope=('p','m'))
                graph.read_snapshot.side_effect = lambda _: {}
                def state():
                    return read_view_snapshot(db,graph)['opinion_reconciliation'][0]['state']
                self.assertEqual(state(),'awaiting-receipt')
                db.execute("INSERT INTO native_opinion_receipts VALUES('key','p','m','digest','{}','{}')")
                self.assertEqual(state(),'receipt-present')
                self.assertEqual(db.execute('SELECT count(*) FROM native_opinion_pending').fetchone()[0],1)
                self.assertEqual(tuple(db.execute('SELECT reserved,released,used FROM agent_claims').fetchone()),(10,0,None))

    def test_same_revision_configuration_drift_rejected(self):
        import hashlib
        from scripts.supervise_training_continuation import SuccessorReconciliationError
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp)/'ledger')
            host = TrainingHost.__new__(TrainingHost)
            host.admission = Admission(store)
            host.scope = ('p','m')
            authorize(store,*host.scope,'goal-driven','ticket')
            body = dict.fromkeys(CONTRACT_FIELDS,'ticket')
            record_contract(store,*host.scope,body,expected_revision=0,approval='grant',verify_approval=lambda *_:True)
            digest = hashlib.sha256(json.dumps(body,sort_keys=True).encode()).hexdigest()
            host.c = dict(contract=body,contract_approval=dict(id='grant',sha256=digest))
            self.assertEqual(host.approved_contract(1),body)
            host.c['contract'] = dict(body,acceptance='changed')
            with self.assertRaisesRegex(SuccessorReconciliationError,'approved mission revision'):
                host.approved_contract(1)

    def test_restarted_claimed_successor_requires_existing_receipt(self):
        import time
        from unittest.mock import Mock
        with tempfile.TemporaryDirectory() as tmp:
            host = TrainingHost.__new__(TrainingHost)
            host.folder = Path(tmp)
            host.c = dict(deadline_epoch=time.time()+10, supervisor='host', critic_worker='critic')
            host.registered_intent = Mock(return_value='original')
            host.outbox = Mock()
            host.outbox.advance.return_value = 'claimed'
            host.consumer = Mock()
            host.consumer.lookup_opinion_consumption.return_value = None
            host.spec = Mock(return_value={})
            host.serve()
            self.assertEqual(json.loads((host.folder/'service.json').read_text())['state'],
                             'review-reconciliation-required')
            host.outbox.record_incident.assert_called_once()
            host.outbox.consume.assert_not_called()
            host.consumer.ensure_opinion_consumption.assert_not_called()

    def test_waiting_service_checks_live_state_without_rebinding_each_poll(self):
        import time
        from unittest.mock import Mock
        from scripts.supervise_training_continuation import TrainingEndpointError
        with tempfile.TemporaryDirectory() as tmp:
            host = TrainingHost.__new__(TrainingHost)
            host.folder = Path(tmp)
            host.c = dict(deadline_epoch=time.time()+10, supervisor='host', poll_seconds=0)
            host.attempt_ref = dict(claim='job')
            host.registered_intent = Mock(side_effect=[None,'original'])
            host.outbox = Mock()
            host.outbox.advance.side_effect = ['armed','armed',TrainingEndpointError('failed')]
            with patch('scripts.supervise_training_continuation.time.sleep'):
                host.serve()
            self.assertEqual(host.registered_intent.call_count,2)
            host.outbox.arm.assert_called_once_with('original','host')
            self.assertEqual(host.outbox.advance.call_count,3)
            host.outbox.record_incident.assert_called_once()

    def test_terminal_wakeup_dispatches_configured_review_only_when_evidence_exists(self):
        from scripts.supervise_training_continuation import SuccessorReconciliationError
        from unittest.mock import Mock
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'endpoint.json'
            host = TrainingHost.__new__(TrainingHost)
            host.c = dict(endpoint_review={},comparison=str(path))
            host.attempt = Mock(return_value=dict(recorded_status='running',returncode=None))
            host.reviewer = Mock(return_value=None)
            host.dispatch_endpoint = Mock(return_value='dispatched')
            contract = dict(basis=[1,4])
            self.assertFalse(host.wake_ready(contract))
            host.attempt.return_value = dict(recorded_status='awaiting-validation',returncode=0)
            self.assertFalse(host.wake_ready(contract))
            host.dispatch_endpoint.assert_not_called()
            path.write_text('{}')
            host.reviewer.return_value = {'critic_review': {}}
            with self.assertRaisesRegex(SuccessorReconciliationError, 'producer revision'):
                host.wake_ready(dict(basis=[2,4]))
            host.dispatch_endpoint.assert_not_called()
            host.reviewer.return_value = None
            host.dispatch_endpoint.return_value = 'rate-limited'
            self.assertFalse(host.wake_ready(contract))
            host.review_retry_at = 100
            with patch('scripts.supervise_training_continuation.time.time',return_value=99):
                self.assertFalse(host.wake_ready(contract))
                host.reviewer.return_value = {'critic_review':{}}
                self.assertTrue(host.wake_ready(contract))
            host.dispatch_endpoint.assert_called_once()
            host.dispatch_endpoint.return_value = 'dispatched'
            host.reviewer.side_effect = [None,{'critic_review':{}},{'critic_review':{}}]
            self.assertTrue(host.wake_ready(contract))
            self.assertTrue(host.wake_ready(contract))
            self.assertEqual(host.dispatch_endpoint.call_count,2)

    def test_observation_expiry_replaces_armed_heartbeat_and_preserves_intent(self):
        from unittest.mock import Mock
        with tempfile.TemporaryDirectory() as tmp:
            host = TrainingHost.__new__(TrainingHost)
            host.folder = Path(tmp)
            host.c = dict(deadline_epoch=10,supervisor='host',poll_seconds=30)
            host.registered_intent = Mock(return_value='original')
            host.outbox = Mock()
            host.outbox.advance.return_value = 'armed'
            host.review_retry_at = 9.5
            now = [9]
            def sleep(seconds):
                heartbeat = json.loads((host.folder/'service.json').read_bytes())
                self.assertEqual(heartbeat['state'], 'armed')
                if now[0] < 9.5:
                    self.assertEqual(heartbeat['wait_reason'], 'critic-rate-limited')
                    self.assertEqual(heartbeat['review_retry_at'], 9.5)
                else:
                    self.assertNotIn('wait_reason', heartbeat)
                    self.assertNotIn('review_retry_at', heartbeat)
                self.assertEqual(seconds, 0.5)
                now[0] += seconds
            with patch('scripts.supervise_training_continuation.time.time',side_effect=lambda:now[0]), patch(
                    'scripts.supervise_training_continuation.time.sleep',side_effect=sleep):
                with self.assertRaises(TimeoutError):
                    host.serve()
            status = json.loads((host.folder/'service.json').read_bytes())
            self.assertEqual((status['state'],status['intent'],status['review_retry_at']),
                             ('observation-expired','original',9.5))
            host.outbox.consume.assert_not_called()

    def test_failed_training_persists_status_without_dispatch_or_critic(self):
        import time
        from unittest.mock import Mock
        with tempfile.TemporaryDirectory() as tmp:
            host = TrainingHost.__new__(TrainingHost)
            host.folder = Path(tmp)
            host.c = dict(deadline_epoch=time.time()+10, supervisor='host')
            host.attempt_ref = dict(claim='original-training')
            host.attempt = Mock(return_value=dict(recorded_status='failed', returncode=137))
            host.reviewer = Mock()
            host.registered_intent = Mock(return_value='intent')
            host.outbox = Mock()
            host.outbox.advance.side_effect = lambda *_: host.wake_ready({})
            host.serve()
            status = json.loads((host.folder/'service.json').read_text())
            self.assertEqual(status['state'], 'training-reconciliation-required')
            self.assertIn('returncode=137', status['reason'])
            self.assertEqual(host.outbox.record_incident.call_args.kwargs['evidence'], 'original-training')
            host.reviewer.assert_not_called()
            host.outbox.consume.assert_not_called()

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

    def test_successor_transport_failure_charges_only_ambiguous_turn(self):
        from contextlib import nullcontext
        from unittest.mock import Mock
        from agent_runtime.native_opinion import NativeOpinionConsumer
        for attempted in (False, True):
            with self.subTest(attempted=attempted), tempfile.TemporaryDirectory() as tmp:
                store = Store(Path(tmp)/'ledger')
                admission = Mock(store=store)
                consumer = NativeOpinionConsumer(admission,project='p',mission='m',tree=tmp,branch='b',
                    output=tmp,profile=dict(command=['fixture'],timeout_seconds=1),model='fixture',
                    reservation=10,load_evidence=lambda _: {'id':'evidence'})
                server = Mock()
                def run(*args, start_fence):
                    if attempted:
                        with start_fence:
                            raise OSError('turn/start write interrupted')
                    raise OSError('thread/start failed')
                server.run.side_effect = run
                with patch('agent_runtime.native_opinion.AppServer',return_value=server), patch(
                        'agent_runtime.native_opinion.start_fence',return_value=nullcontext()):
                    with self.assertRaises(OSError):
                        consumer.consume_opinion('key',dict(task='t',cycle='c',opinion_mission='m'),{})
                if attempted:
                    admission.settle.assert_not_called()
                else:
                    admission.settle.assert_called_once_with('opinion-key',0,outcome='not_started')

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
