import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from agent_runtime.core import Store
from agent_runtime.mission_state import MissionGraph
from agent_runtime.research_workers import Admission
from agent_runtime.resource_governor import CONTRACT_FIELDS, authorize, record_contract


class MissionGraphTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)/'ledger'
        store = Store(self.path)
        Admission(store)
        authorize(store, 'p', 'm', 'goal-driven', 'receipt')
        record_contract(store, 'p', 'm', dict.fromkeys(CONTRACT_FIELDS, 'receipt'),
                        expected_revision=0, approval='first', verify_approval=lambda *args: True)
        self.graph = MissionGraph(store, 'p', 'm')

    def test_counterevidence_survives_prune_restart_and_retry(self):
        g = self.graph
        g.append('q', 'question', 'Does X help?', links={}, basis=(1, 0))
        for i, h in enumerate(['h1', 'h2']):
            g.append(h, 'hypothesis', h, links={'addresses': ['q']}, basis=(1, i+1))
        g.append('e', 'experiment', 'paired test', links={'tests': ['h2', 'h1']}, basis=(1, 3))
        g.append('r', 'evidence', 'failed prediction', links={'observed_in': ['e'], 'contradicts': ['h1']},
                 source='registry:run/trial-1', basis=(1, 4))
        args = dict(links={'about': ['h1'], 'based_on': ['r']}, action='prune', basis=(1, 5))
        g.append('d', 'decision', 'reject h1', **args)
        restored = MissionGraph(Store(self.path), 'p', 'm')
        self.assertEqual(restored.append('d', 'decision', 'reject h1', **args), 6)
        state = restored.snapshot()
        self.assertEqual(state['frontier'], ['q', 'h2'])
        self.assertEqual(state['nodes'][4]['links']['contradicts'], ['h1'])
        self.assertEqual(state['basis'], (1, 6))
        revised = dict(state['contract'], scope='recheck with changed experimental protocol')
        record_contract(g.store, 'p', 'm', revised, expected_revision=1, approval='second',
                        verify_approval=lambda *args: True)
        after = restored.snapshot()
        self.assertIn('h1', after['frontier'])
        self.assertEqual(after['prior_contract_decisions'], ['d'])
        self.assertEqual(after['nodes'][4]['links']['contradicts'], ['h1'])
        self.assertEqual(restored.append('d', 'decision', 'reject h1', **args), 6)

    def test_concurrent_writers_and_invalid_reference_roll_back(self):
        def submit(node):
            g = MissionGraph(Store(self.path), 'p', 'm')
            try:
                return g.append(node, 'question', node, links={}, basis=(1, 0))
            except ValueError as exc:
                self.assertEqual(str(exc), 'stale mission basis')
                return 0
        with ThreadPoolExecutor(max_workers=2) as workers:
            self.assertEqual(sorted(workers.map(submit, ['q1', 'q2'])), [0, 1])
        with self.assertRaisesRegex(ValueError, 'target'):
            self.graph.append('e', 'experiment', 'broken', links={'tests': ['unbound']}, basis=(1, 1))
        self.assertEqual(self.graph.snapshot()['basis'], (1, 1))

    def test_views_preserve_counterevidence_and_share_one_revision(self):
        from agent_runtime.mission_views import compile_views
        g = self.graph
        g.append('q', 'question', 'question', links={}, basis=(1, 0))
        g.append('h', 'hypothesis', '<script>old</script>', links={'addresses': ['q']}, basis=(1, 1))
        g.append('e', 'experiment', 'test', links={'tests': ['h']}, basis=(1, 2))
        g.append('negative', 'evidence', 'failed', links={'observed_in': ['e'], 'contradicts': ['h']},
                 source='registry:test', basis=(1, 3))
        g.append('other', 'question', 'unrelated', links={}, basis=(1, 4))
        packet, document = compile_views(g.snapshot(), focus=['h'], role='critic')
        self.assertEqual([n['id'] for n in packet['nodes']], ['q', 'h', 'e', 'negative'])
        self.assertIn(packet['state_sha256'], document)
        self.assertNotIn('<script>old', document)
        self.assertIn('unrelated', document)
        g.append('inconclusive', 'evidence', 'outcome pending', links={'observed_in': ['e']},
                 source='registry:ungraded', basis=(1, 5))
        by_experiment, _ = compile_views(g.snapshot(), focus=['e'], role='executor')
        self.assertIn('inconclusive', [n['id'] for n in by_experiment['nodes']])

    def test_exhaustion_requires_negative_target_and_complete_research(self):
        from agent_runtime.mission_outcomes import obligations,transition
        g=self.graph
        def submit(report, state='RESEARCH_EXHAUSTED', verifier=lambda *_:True):
            return transition(g,state,event='review-1',basis=(1,0),expected_revision=0,report=report,verify=verifier)
        self.assertEqual(g.snapshot()['outcome']['status'],'IN_PROGRESS')
        report={'reason':'no more queued experiments','coverage':{},'review':'independent-1'}
        with self.assertRaisesRegex(ValueError,'incomplete'):
            submit(report)
        for key in obligations(g.snapshot()['contract']):
            report['coverage'][key]={'finding':'satisfied','references':['verified-run']}
        with self.assertRaisesRegex(ValueError,'negative finding'):
            submit(report)
        report['coverage']['targets/0']['finding']='unsupported'
        with self.assertRaisesRegex(ValueError,'unsatisfied'):
            submit(report,'ACHIEVED')
        with self.assertRaisesRegex(ValueError,'negative finding'):
            submit(report)
        report['negative_basis']=g.snapshot()['contract']['allowed_negative_results']
        with self.assertRaises(PermissionError):
            submit(report,verifier=lambda *_:False)
        self.assertEqual(submit(report),1)
        self.assertEqual(submit(report),1)
        self.assertEqual(g.snapshot()['outcome']['status'],'RESEARCH_EXHAUSTED')
        with self.assertRaisesRegex(ValueError,'terminal mission'):
            g.append('q','question','keep running',links={},basis=(1,0))

    def test_resource_wait_resume_and_revision_fences(self):
        from agent_runtime.mission_outcomes import transition
        g=self.graph
        def move(status,event,revision,report):
            return transition(g,status,event=event,basis=(1,0),expected_revision=revision,
                              report=report,verify=lambda *_:True)
        with self.assertRaisesRegex(ValueError,'blocker'):
            move('BLOCKED_RESOURCE','limit',0,{'reason':'budget exceeded'})
        move('BLOCKED_RESOURCE','limit',0,dict(reason='provider rate limit',blocker_evidence='HTTP-429',
                                               wake_condition='Retry-After deadline'))
        self.assertEqual(g.snapshot()['outcome']['status'],'BLOCKED_RESOURCE')
        with self.assertRaisesRegex(ValueError,'stale'):
            move('IN_PROGRESS','resume',0,dict(reason='service restored'))
        move('IN_PROGRESS','resume',1,dict(reason='provider receipt'))
        move('CANCELLED','cancel',2,dict(reason='authenticated user cancellation'))
        with self.assertRaisesRegex(ValueError,'terminal mission'):
            move('IN_PROGRESS','unexpected',3,dict(reason='new work'))
        revised=dict(g.snapshot()['contract'],scope='user authorized a new phase')
        record_contract(g.store,'p','m',revised,expected_revision=1,approval='amend',
                        verify_approval=lambda *_:True)
        self.assertEqual(g.snapshot()['outcome'],dict(status='IN_PROGRESS',revision=3,event=None))

    def test_forked_graph_with_same_numeric_revision_cannot_reuse_approval(self):
        import sqlite3
        from agent_runtime.mission_outcomes import obligations,transition
        copy=self.path.with_name('fork')
        with sqlite3.connect(self.path) as source, sqlite3.connect(copy) as target:
            source.backup(target)
        other=MissionGraph(Store(copy),'p','m')
        for g,query in ((self.graph,'check scalar CPU result'),(other,'check V5 1000-step result')):
            g.append('q','question',query,links={},basis=(1,0))
        approved=[]
        def sign(binding,digest):
            approved.append(digest)
            return True
        def submit(g,verifier):
            contract=g.snapshot()['contract']
            report=dict(reason='verified',review='independent receipt',
                        coverage={key:dict(finding='satisfied',references=['verified:comparison']) for key in obligations(contract)})
            self.assertIn('baselines/0',report['coverage'])
            self.assertIn('experiment_protocol/0',report['coverage'])
            return transition(g,'ACHIEVED',event='signed',basis=(1,1),expected_revision=0,report=report,verify=verifier)
        self.assertEqual(submit(self.graph,sign),1)
        with self.assertRaises(PermissionError):
            submit(other,lambda _binding,digest:digest==approved[0])
        self.assertEqual(other.snapshot()['outcome']['status'],'IN_PROGRESS')

    def test_cancelled_mission_cannot_launch_an_armed_successor_or_reserve_tokens(self):
        from agent_runtime.mission_continuation import Continuations
        from agent_runtime.mission_outcomes import transition
        from agent_runtime.resource_governor import check
        g=self.graph
        outbox=Continuations(g.store,'p','m')
        packet=dict(basis=[1,0],task='wait',worktree='/tmp/test',commit='abc',next_task='review',
                    wake_condition='job done',nodes=[],completed=[],external_jobs=['job'],
                    evidence=[],unresolved=[],target_role='primary')
        intent=outbox.prepare('old',packet)
        outbox.arm(intent,'service')
        transition(g,'CANCELLED',event='user-stop',basis=(1,0),expected_revision=0,
                   report={'reason':'verified human cancellation'},verify=lambda *_:True)
        self.assertEqual(outbox.advance(intent,None),'CANCELLED')
        with g.store.transaction() as db:
            with self.assertRaisesRegex(ValueError,'suspended'):
                check(db,'p','m',1,0)
            digest=db.execute('SELECT verified_digest FROM mission_outcomes').fetchone()[0]
            self.assertEqual(len(digest),64)

    def test_focused_primary_sees_mission_wide_reconciliation(self):
        from agent_runtime.mission_continuation import Continuations
        from agent_runtime.mission_views import compile_views, read_view_snapshot
        graph = self.graph
        graph.append('q','question','Open research question',links={},basis=(1,0))
        outbox = Continuations(graph.store,'p','m')
        intent = outbox.prepare('old', dict(basis=[1,1],task='wait',worktree='/tmp/test',commit='abc',
            next_task='review',wake_condition='job done',nodes=[],completed=[],external_jobs=['job'],
            evidence=[],unresolved=[],target_role='primary'))
        outbox.arm(intent,'service')
        outbox.record_incident(intent,'service',reason='unverified endpoint',recovery='verify original bytes',evidence='job')
        with graph.store.transaction() as db:
            snapshot = read_view_snapshot(db,graph)
        packet, html = compile_views(snapshot,focus=['q'],role='primary')
        self.assertEqual(packet['continuations'][0]['incidents'][0]['recovery'],'verify original bytes')
        self.assertIn(packet['state_sha256'],html)
        self.assertIn('verify original bytes',html)
        executor,_ = compile_views(snapshot,focus=['q'],role='executor')
        self.assertNotIn('continuations',executor)

    def test_training_cancelled_after_reuse_lookup_does_not_start_child(self):
        from unittest.mock import patch
        import sqlite3
        import sys
        from types import SimpleNamespace
        from agent_runtime.training_claim import execute
        from agent_runtime.mission_outcomes import transition
        graph=self.graph
        registry=self.path.with_name('catalog')
        marker=self.path.with_name('started')
        request=dict(family='f',trajectory='t',purpose='test',goal='end',mode='NEW_TRAIN',
                     scientific_context={'scope':'cancel during launch'},evidence_gap='CPU test',
                     mission_binding=dict(project='p',mission='m',revision=1))
        adapter=SimpleNamespace(training_mission=lambda req:(graph.store,'p','m',1))
        def cancel(*args,**kwargs):
            transition(graph,'CANCELLED',event='stop',basis=(1,0),expected_revision=0,
                       report={'reason':'human cancellation'},verify=lambda *_:True)
            return []
        with patch('agent_runtime.training_claim.ExperimentCatalog.find',side_effect=cancel):
            with self.assertRaisesRegex(PermissionError,'CANCELLED'):
                execute(registry,request,[sys.executable,'-c','from pathlib import Path; import sys; Path(sys.argv[1]).touch()',str(marker)],adapter=adapter)
        self.assertFalse(marker.exists())
        with sqlite3.connect(registry) as db:
            self.assertEqual(db.execute('SELECT status,child FROM training_claims').fetchone(),('launch-failed',None))

    def test_native_turn_fence_denies_charge_and_releases_before_rpc_reply(self):
        from agent_runtime.codex_host import AppServer
        from agent_runtime.mission_outcomes import start_fence,transition,MissionStartDenied
        g=self.graph
        server=object.__new__(AppServer)
        server.sequence=0
        sent=[]
        server.send=sent.append
        def receive():
            transition(g,'CANCELLED',event='stop',basis=(1,0),expected_revision=0,
                       report={'reason':'cancel while result pending'},verify=lambda *_:True)
            return {'id':1,'result':'accepted before cancellation'}
        server.next=receive
        self.assertEqual(server.call('turn/start',{},start_fence=start_fence(g.store,'p','m')),
                         'accepted before cancellation')
        with self.assertRaises(MissionStartDenied):
            server.call('turn/start',{},start_fence=start_fence(g.store,'p','m'))
        self.assertEqual(len(sent),1)

    def test_late_exit_preserves_latest_focused_scientific_summary(self):
        from agent_runtime.mission_experiments import exit_observation_id
        from agent_runtime.mission_views import compile_packet, evidence_index
        ref = dict(type='training-attempt/v1', claim='claim', owner='owner',
                   run_id='stage-transfer', request_sha256='a'*64)
        graph = self.graph
        graph.append('q','question','Does the direction transfer?',links={},basis=(1,0))
        graph.append('stage','experiment','stage scan',links={'tests':['q']},source=ref,basis=(1,1))
        graph.append('reversal','evidence','Length 12 reverses at the endpoint.',
                     links={'observed_in':['stage']},source='verified-result',basis=(1,2))
        exit_id = exit_observation_id(ref)
        graph.append(exit_id,'evidence','Producer exited successfully.',
                     links={'observed_in':['stage']},source='registered-exit',basis=(1,3))
        index = evidence_index(compile_packet(graph.snapshot(),focus=['stage'],role='primary'))
        entries = {item['id']:item for item in index['catalog']}
        self.assertIn(exit_id,entries)
        self.assertEqual(entries['reversal'].get('summary'),'Length 12 reverses at the endpoint.')

    def test_scoped_evidence_retrieval_pins_snapshot_and_shows_counterevidence(self):
        from agent_runtime.mission_views import compile_packet,evidence_index,retrieve_nodes
        g=self.graph
        g.append('q','question','research question',links={},basis=(1,0))
        g.append('h','hypothesis','proposed hypothesis',links={'addresses':['q']},basis=(1,1))
        g.append('e','experiment','evaluation',links={'tests':['h']},basis=(1,2))
        g.append('r','evidence','counterexample',links={'observed_in':['e'],'contradicts':['h']},
                 source='registry:result',basis=(1,3))
        g.append('x','question','unrelated',links={},basis=(1,4))
        g.append('paired','evidence','three blocks reversed',links={'observed_in':['e']},
                 source='registry:paired',basis=(1,5))
        packet=compile_packet(g.snapshot(),focus=['h'],role='critic')
        from agent_runtime.mission_views import graph_delta
        delta = graph_delta(packet, since=3, state_sha256=packet['state_sha256'])
        self.assertEqual([node['id'] for node in delta['nodes']], ['r','paired'])
        self.assertEqual(graph_delta(packet, since=6, state_sha256=packet['state_sha256'])['nodes'], [])
        with self.assertRaisesRegex(ValueError, 'revision'):
            graph_delta(packet, since=7, state_sha256=packet['state_sha256'])
        with self.assertRaisesRegex(ValueError, 'digest'):
            graph_delta(packet, since=3, state_sha256='obsolete')
        idx=evidence_index(packet)
        self.assertNotIn('summary',next(n for n in idx['catalog'] if n['id']=='paired'))
        experiment=evidence_index(compile_packet(g.snapshot(),focus=['e'],role='primary'))
        self.assertEqual(next(n['summary'] for n in experiment['catalog'] if n['id']=='paired'),
                         'three blocks reversed')
        focused=evidence_index(compile_packet(g.snapshot(),focus=['paired'],role='executor'))
        self.assertEqual(next(n['summary'] for n in focused['catalog'] if n['id']=='paired'),
                         'three blocks reversed')
        self.assertEqual(next(n['summary'] for n in idx['catalog'] if n['id']=='r'),'counterexample')
        found=retrieve_nodes(packet,['r','r'],state_sha256=idx['state_sha256'])
        self.assertEqual([n['id'] for n in found['nodes']],['r'])
        with self.assertRaisesRegex(ValueError,'unknown'):
            retrieve_nodes(packet,['x'],state_sha256=idx['state_sha256'])
        with self.assertRaisesRegex(ValueError,'digest'):
            retrieve_nodes(packet,['r'],state_sha256='old')

    def test_primary_restores_latest_observation_of_an_open_question_without_focus(self):
        from agent_runtime.mission_views import compile_packet
        g=self.graph
        g.append('q','question','Can the input be reproduced?',links={},basis=(1,0))
        for i in range(2):
            trial='trial'+str(i)
            g.append(trial,'experiment','replay',links={'tests':['q']},basis=(1,1+2*i))
            g.append('result'+str(i),'evidence','matched',links={'observed_in':[trial]},
                     basis=(1,2+2*i),source=trial+'.json')
        ids={n['id'] for n in compile_packet(g.snapshot(),role='primary',focus=[])['nodes']}
        self.assertEqual(ids,{'q','trial1','result1'})

        from agent_runtime.mission_experiments import exit_observation_id
        ref=dict(type='training-attempt/v1',claim='claim',owner='owner')
        g.append('new','experiment','next trial',links={'tests':['q']},basis=(1,5),source=ref)
        exit_id=exit_observation_id(ref)
        g.append(exit_id,'evidence','exit only',links={'observed_in':['new']},
                 basis=(1,6),source='exit receipt')
        ids={n['id'] for n in compile_packet(g.snapshot(),role='primary',focus=[])['nodes']}
        self.assertEqual(ids,{'q','trial1','result1','new',exit_id})
