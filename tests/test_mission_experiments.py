import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from agent_runtime.mission_experiments import read_attempt, reconcile


class RegistryTests(unittest.TestCase):
    def test_replacement_keeps_original_attempt_and_detects_rewritten_request(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)/'registry'
            with sqlite3.connect(path) as db:
                db.execute('CREATE TABLE training_claims(claim PRIMARY KEY,owner,request,status,rc,host,pid,child,heartbeat)')
                db.execute('CREATE TABLE training_attempt_history(claim,previous)')
                db.execute('INSERT INTO training_claims VALUES(?,?,?,?,?,?,?,?,?)',
                           ('c','old',json.dumps({'run_id':'a'}),'running',None,'local',8,9,1))
            old = read_attempt(path,'c','old')
            snapshot = {'nodes':[dict(id='test',kind='experiment',source=old['reference'])]}
            with sqlite3.connect(path) as db:
                db.row_factory = sqlite3.Row
                prior = dict(db.execute('SELECT * FROM training_claims').fetchone())
                db.execute('INSERT INTO training_attempt_history VALUES(?,?)',('c',json.dumps(prior)))
                db.execute("UPDATE training_claims SET owner='new',status='awaiting-validation',rc=0")
            archived = reconcile(snapshot,path)['test']
            self.assertFalse(archived['current'])
            self.assertIsNone(archived['returncode'])
            self.assertEqual(archived['recorded_status'],'running')
            self.assertEqual(read_attempt(path,'c','new')['recorded_status'],'awaiting-validation')
            with sqlite3.connect(path) as db:
                prior['request'] = json.dumps({'run_id':'wrong'})
                db.execute('UPDATE training_attempt_history SET previous=?',(json.dumps(prior),))
            with self.assertRaisesRegex(ValueError,'pinned request'):
                reconcile(snapshot,path)

    def test_exit_replay_keeps_mission_open(self):
        from agent_runtime.core import Store
        from agent_runtime.research_workers import Admission
        from agent_runtime.resource_governor import CONTRACT_FIELDS, authorize, record_contract
        from agent_runtime.mission_state import MissionGraph
        from agent_runtime.mission_experiments import bind_experiment, late_exit_fixture, observe_exit
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            catalog = root/'catalog'
            with sqlite3.connect(catalog) as db:
                db.execute('CREATE TABLE training_claims(claim PRIMARY KEY,owner,request,status,rc,host,pid,child,heartbeat)')
                db.execute('INSERT INTO training_claims VALUES(?,?,?,?,?,?,?,?,?)',
                           ('c','owner','{"run_id":"trial"}','running',None,'local',1,2,3))
            store = Store(root/'ledger')
            Admission(store)
            authorize(store,'p','m','strict','receipt',0)
            record_contract(store,'p','m',dict.fromkeys(CONTRACT_FIELDS,'receipt'),expected_revision=0,
                            approval='test',verify_approval=lambda *args: True)
            graph = MissionGraph(store,'p','m')
            graph.append('q','question','question',links={},basis=(1,0))
            bind_experiment(graph,catalog,node='trial',summary='trial',tests=['q'],basis=(1,1),claim='c',owner='owner')
            self.assertIsNone(observe_exit(graph,catalog,'trial'))
            graph.append('paired','evidence','Original matched comparison.',links={'observed_in':['trial']},
                         source='immutable:paired',basis=(1,2))
            with sqlite3.connect(catalog) as db:
                db.execute("UPDATE training_claims SET status='awaiting-validation',rc=0")
            self.assertEqual(observe_exit(graph,catalog,'trial'),4)
            fixture = late_exit_fixture(graph,'trial',4)
            self.assertEqual(fixture['basis'],[1,4])
            revised = dict.fromkeys(CONTRACT_FIELDS,'receipt')
            revised['scope'] = 'amended research scope'
            record_contract(store,'p','m',revised,expected_revision=1,approval='second',
                            verify_approval=lambda *_:True)
            graph.append('later','evidence','Later reanalysis.',links={'observed_in':['trial']},
                         source='immutable:later',basis=(2,4))
            restarted = MissionGraph(Store(root/'ledger'),'p','m')
            self.assertEqual(observe_exit(restarted,catalog,'trial'),4)
            self.assertEqual(late_exit_fixture(restarted,'trial',4),fixture)
            self.assertEqual(fixture['nodes'][1]['id'],'paired')
            self.assertEqual(graph.snapshot()['outcome']['status'],'IN_PROGRESS')

class FollowupRegistryView(unittest.TestCase):
    def test_primary_receives_current_unfinished_tasks_in_its_own_project(self):
        from agent_runtime.mission_experiments import registry_view
        from agent_runtime.mission_views import compile_packet
        from agent_runtime.research_handoff import ResearchHandoff
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'registry'
            handoff = ResearchHandoff(path)
            self.addCleanup(handoff.db.close)
            for key,project,revision in [('current','p',2),('old','p',1),('other','q',2)]:
                handoff.record_verified_followup(key,'m','endpoint:'+key,
                    dict(next_task='investigate',evidence=['e'],disposition='adapt'),
                    contract=dict(project=project,revision=revision,approval='ticket',contract_sha256='a'*64))
            snapshot = dict(project='p',mission='m',nodes=[],basis=[2,0],contract={},frontier=[],prior_contract_decisions=[])
            snapshot.update(registry_view(snapshot,path))
            self.assertEqual({t['task'] for t in snapshot['followup_tasks']},{'old','current'})
            packet = compile_packet(snapshot,focus=[],role='primary')
            self.assertEqual([t['task'] for t in packet['followup_tasks']],['current'])
            self.assertNotIn('followup_tasks',compile_packet(snapshot,focus=[],role='critic'))

            with handoff.db:
                handoff.db.execute("UPDATE research_followup_tasks SET state='dispatched' WHERE task='current'")
                handoff.db.execute("INSERT INTO research_followup_results VALUES('current','{}',NULL)")
            snapshot.update(registry_view(snapshot,path))
            pending, = compile_packet(snapshot,focus=[],role='primary')['followup_tasks']
            self.assertEqual((pending['state'],pending['recorded_state']),('dispatch-intent','dispatched'))
            self.assertNotIn('receipt_sha256',pending)

            with handoff.db:
                handoff.db.execute("UPDATE research_followup_tasks SET state='completed' WHERE task='current'")
                handoff.db.execute("UPDATE research_followup_results SET receipt='bad JSON' WHERE task='current'")
            snapshot.update(registry_view(snapshot,path))
            unresolved, = compile_packet(snapshot,focus=[],role='primary')['followup_tasks']
            self.assertEqual((unresolved['state'],unresolved['recorded_state']),('unverified','completed'))

            receipt = dict(json_sha256='a'*64,binding_sha256='b'*64,producer_pid=101,
                           host_pid=99,boot_id='boot',returncode=0)
            with handoff.db:
                handoff.db.execute("UPDATE research_followup_results SET receipt=? WHERE task='current'",
                                   (json.dumps(dict(receipt,internal_detail='private')),))
            snapshot.update(registry_view(snapshot,path))
            current, = [t for t in snapshot['followup_tasks'] if t['task']=='current']
            self.assertEqual(current['result_reference'],receipt)
            self.assertNotIn('followup_tasks',compile_packet(snapshot,focus=[],role='primary'))
