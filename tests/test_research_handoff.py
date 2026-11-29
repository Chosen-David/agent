import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from agent_runtime.research_handoff import ResearchHandoff


class HandoffIntegration(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.time=1000
        self.h=ResearchHandoff(self.root/'catalog',lambda:self.time)
        self.addCleanup(self.h.db.close)
        self.s=dict(task='review',experiment='one',cycle='cycle',producer='writer',pool='reviewer',evidence='evidence.json',
                    contract='digest',on_pass='continue',on_reject='repair',authorization='test scope',takeover=True,dependencies=[])
        self.h.submit(self.s)
        self.receipt=dict(decision='passed',reason='controlled human review of fixture')
        self.launch=self.root/'launched'
    def test_endpoint_delivery_replay_preserves_execution_state_and_identity(self):
        reply = dict(next_task='compare the paired outcomes', evidence=['paired'], disposition='adapt')
        contract = dict(project='p',revision=1,approval='ticket',contract_sha256='a'*64)
        self.h.record_verified_followup('key','mission','endpoint:key',reply,contract=contract)
        with self.h.db:
            self.h.db.execute("UPDATE research_followup_tasks SET state='dispatched' WHERE task='key'")
        reopened = ResearchHandoff(self.h.path)
        self.addCleanup(reopened.db.close)
        reopened.record_verified_followup('key','mission','endpoint:key',reply,contract=contract)
        with self.assertRaisesRegex(ValueError, 'already bound'):
            reopened.record_verified_followup('key','mission','endpoint:key',dict(reply,next_task='different'),contract=contract)
        with self.assertRaisesRegex(ValueError, 'contract binding changed'):
            reopened.record_verified_followup('key','mission','endpoint:key',reply,contract=dict(contract,revision=2))
        from unittest.mock import Mock
        host = Mock()
        host.authorize_followup.return_value = None
        self.assertEqual(reopened.advance_followup('key',host),'awaiting-authorization')
        self.assertEqual(host.authorize_followup.call_args.args[0]['contract'],contract)
        host.ensure_followup.assert_not_called()
        rows = reopened.db.execute('SELECT instruction,state FROM research_followup_tasks').fetchall()
        self.assertEqual([tuple(row) for row in rows], [(reply['next_task'],'dispatched')])

    def test_restarted_reconciliation_only_looks_up_original_receipt(self):
        from unittest.mock import Mock
        from agent_runtime.cpu_followup import FollowupReconciliationRequired
        host = Mock()
        host.authorize_followup.return_value = {'approved':'yes'}
        host.ensure_followup.side_effect = FollowupReconciliationRequired('partial output')
        self.h.record_verified_followup('k','m','endpoint:k',
            dict(next_task='measure', evidence=['raw'], disposition='adapt'),
            contract=dict(project='p',revision=1,approval='ticket',contract_sha256='a'*64))
        with self.assertRaises(FollowupReconciliationRequired):
            self.h.advance_followup('k',host)
        reopened = ResearchHandoff(self.h.path)
        self.addCleanup(reopened.db.close)
        self.assertEqual(reopened.db.execute('SELECT state FROM research_followup_tasks').fetchone()[0],
                         'execution-reconciliation-required')
        host.lookup_followup.return_value = None
        with self.assertRaises(FollowupReconciliationRequired):
            reopened.advance_followup('k',host)
        host.lookup_followup.return_value = {'execution':'original'}
        host.verify_followup.return_value = True
        self.assertEqual(reopened.advance_followup('k',host),'completed')
        host.ensure_followup.assert_called_once()

    def test_two_processes_register_one_native_followup(self):
        subprocess_code = """
import sys
from pathlib import Path
from agent_runtime.research_handoff import ResearchHandoff
catalog = ResearchHandoff(Path(sys.argv[1]))
print('ready',flush=True)
sys.stdin.readline()
catalog.record_verified_followup('same','mission','endpoint:same',
    dict(next_task='analyze',evidence=['raw'],disposition='adapt'),
    contract=dict(project='p',revision=1,approval='ticket',contract_sha256='a'*64))
catalog.db.close()
"""
        from contextlib import ExitStack
        with ExitStack() as stack:
            workers = [stack.enter_context(subprocess.Popen(
                [sys.executable,'-c',subprocess_code,str(self.h.path)],stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,text=True)) for _ in range(2)]
            try:
                for worker in workers:
                    self.assertEqual(worker.stdout.readline().strip(),'ready')
                for worker in workers:
                    worker.stdin.write('go\n')
                    worker.stdin.flush()
                for worker in workers:
                    self.assertEqual(worker.wait(timeout=15),0)
            finally:
                for worker in workers:
                    if worker.poll() is None:
                        worker.kill()
        row = self.h.db.execute("""SELECT f.state,c.revision FROM research_followup_tasks f
            JOIN research_followup_contracts c USING(task) WHERE f.task='same'""").fetchall()
        self.assertEqual([tuple(r) for r in row],[('proposed',1)])

    def valid(self,s,r):return r==self.receipt
    def human(self,s,answer):
        if answer!='trusted human input':raise ValueError('untrusted')
        return self.receipt
    def review(self,s):return self.receipt
    def resume(self,s,r):
        if not self.launch.exists():
            subprocess.run([sys.executable,'-c','import sys;open(sys.argv[1],"x").write("started")',str(self.launch)],check=True)
        return True
    def advance(self,**kw):return self.h.advance('review',self,**kw)
    def test_a_f_restart(self):
        self.assertEqual(self.advance(human='trusted human input'),'passed')
        other=ResearchHandoff(self.root/'catalog',lambda:self.time)
        try:
            self.assertEqual(other.advance('review',self),'completed')
            self.assertEqual(other.advance('review',self),'completed')
        finally:other.db.close()
        self.assertEqual(self.launch.read_text(),'started')
    def test_predeadline_and_human_only(self):
        self.h.submit(dict(self.s,task='permission',takeover=False))
        self.assertEqual(self.advance(),'waiting-human')
        self.time+=601
        self.assertEqual(self.h.advance('permission',self),'blocked-human')
    def test_d_e(self):
        self.time+=601
        def independent():
            subprocess.run([sys.executable,'-c','import sys;open(sys.argv[1],"x").close()',str(self.root/'diagnostic')],check=True)
            return 'launched'
        out=self.h.tick(self,['review'],idle=lambda:True,independent=[independent])
        self.assertEqual(out,dict(independent='launched',review='blocked-backend'))
        self.assertFalse(self.launch.exists())
    def test_c(self):
        self.time+=601
        self.h.service('reviewer',True,'controlled')
        self.receipt=dict(decision='rejected',reason='known wrong reference')
        self.assertEqual(self.advance(),'rejected')
        self.assertEqual(self.advance(),'rejected')
        self.assertFalse(self.launch.exists())
    def test_g(self):
        with self.h.lock('review') as owns:
            self.assertTrue(owns)
            code='from agent_runtime.research_handoff import ResearchHandoff;import sys;print(ResearchHandoff(sys.argv[1]).advance("review",None))'
            self.assertEqual(subprocess.check_output([sys.executable,'-c',code,str(self.root/'catalog')],text=True).strip(),'busy')
        self.assertEqual(self.advance(human='trusted human input'),'passed')
        self.h.submit(self.s)
        self.assertEqual(self.advance(),'completed')
        self.assertEqual(self.advance(),'completed')

    def test_timeout_dispatch_is_scoped(self):
        from agent_runtime.collaborative_flow import Flow
        for kind,expected in [('implementation','review-dispatched'),('permission','blocked')]:
            flow=Flow(self.root,kind,clock=lambda:self.time)
            flow.create('test',mode='human')
            flow.ask([dict(id='q',kind=kind,question='Which bounded test?',options=['a','b'])])
            self.time+=601
            calls=[]
            def dispatch(task,state):
                calls.append(task)
                self.h.submit(dict(self.s,task=task))
                return dict(task=task,cycle='cycle',consumer='reviewer',authorization='test experiment')
            self.assertTrue(flow.timeout(dispatch))
            self.assertEqual(flow.state['phase'],expected)
            self.assertEqual(len(calls),int(kind=='implementation'))

    def test_unavailable_real_backend_before_dispatch(self):
        from agent_runtime.codex_host import load_profile
        from agent_runtime.training_claim import execute
        try:load_profile(self.root/'missing-profile.json')
        except (ValueError,OSError) as error:self.h.service('reviewer',False,str(error))
        req=dict(family='f',trajectory='t',goal='g',purpose='test',mode='NEW_TRAIN',
                 scientific_context={'scope':'test'},evidence_gap='test gap',review_handoff=self.s)
        with self.assertRaisesRegex(RuntimeError,'review backend unavailable'):
            execute(self.root/'catalog',req,[sys.executable,'-c','raise AssertionError("must not run")'])
        self.assertFalse(self.launch.exists())

    def test_crashed_reviewer_must_reconcile_before_replay(self):
        self.time+=600
        self.h.service('reviewer',True,'test')
        self.h._set('review','running','persisted dispatch')
        self.assertEqual(self.advance(),'blocked-ambiguous')
        self.assertEqual(self.advance(),'blocked-ambiguous')
        self.assertFalse(self.launch.exists())


    def test_replaced_training_owner_cannot_publish_terminal_review(self):
        import time
        from agent_runtime.training_claim import execute
        self.time = time.time()
        self.h.service('reviewer', True, 'CPU fixture')
        spec = dict(self.s, task='terminal-review')
        request = dict(family='family', trajectory='trial', goal='endpoint', purpose='test',
                       mode='NEW_TRAIN', scientific_context={'scope':'owner fence'},
                       evidence_gap='test', review_handoff=spec)
        program = """import sqlite3, sys
with sqlite3.connect(sys.argv[1]) as db:
    db.execute("UPDATE training_claims SET owner='replacement', status='claimed', rc=NULL")
"""
        path = self.root/'catalog'
        with self.assertRaisesRegex(ValueError, 'ownership changed'):
            execute(path, request, [sys.executable, '-c', program, str(path)])
        self.assertEqual(self.h.db.execute(
            "SELECT count(*) FROM research_reviews WHERE task='terminal-review'").fetchone()[0], 0)
        self.assertEqual(tuple(self.h.db.execute(
            "SELECT owner,status,rc FROM training_claims").fetchone()), ('replacement','claimed',None))

    def test_required_consumer_before_gpu(self):
        from agent_runtime.training_claim import execute
        req=dict(family='f',trajectory='t',goal='g',purpose='test',mode='NEW_TRAIN',
                 scientific_context={'scope':'test'},evidence_gap='new',requires_independent_review=True)
        with self.assertRaisesRegex(ValueError,'bound research review'):
            execute(self.root/'catalog',req,[sys.executable,'-c','raise AssertionError()'])

    def test_reconcile_only_after_stopped_and_with_budget(self):
        self.h.submit(dict(self.s,task='rpc',max_review_attempts=2))
        self.h._set('rpc','running','old invocation')
        self.h._set('rpc','blocked-ambiguous','deadline')
        self.recover=lambda s:None
        self.prior_review_stopped=lambda s:{}
        self.assertEqual(self.h.reconcile_review('rpc',self),'blocked-ambiguous')
        self.prior_review_stopped=lambda s:dict(reader_exited=True,read_only=True,no_downstream_effect=True,evidence='host observer test')
        self.assertEqual(self.h.reconcile_review('rpc',self),'retryable')
        self.time+=601;self.h.service('reviewer',True,'test')
        self.assertEqual(self.h.advance('rpc',self),'passed')

class OpinionDeliveryTests(unittest.TestCase):
    def test_new_primary_refutes_critic_and_recovers_lost_return(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'catalog'
            handoff=ResearchHandoff(path,lambda:1000)
            spec=dict(task='critic',experiment='e',cycle='c',producer='source',pool='independent',
                      evidence='paired.json',contract='v1',on_pass='continue',on_reject='repair',
                      authorization='cpu-only',takeover=True,dependencies=[],opinion_mission='V5')
            handoff.submit(spec)
            opinion=dict(decision='repair',reason='critic compared unequal horizons')
            class Host:
                launches=0
                def valid(self,s,r):return r==opinion
                def human(self,s,r):return opinion
                def consume_opinion(self,key,s,r):
                    self.launches+=1
                    self.response=dict(intent=key,mission='V5',consumer_session='new-primary',disposition='reject',
                                       reason='fair paired recomputation contradicts the critic',
                                       evidence=['paired.json#equal-horizon'],next_task='retain paired baseline')
                    raise TimeoutError('reply lost after processing')
                def lookup_opinion_consumption(self,key,s):return self.response
                def verify_opinion_consumption(self,key,s,r,response):return response==self.response
            host=Host()
            self.assertEqual(handoff.advance('critic',host,human='verified fixture'),'repair')
            self.assertEqual(handoff.poll_opinions('unrelated',host),{})
            self.assertEqual(handoff.poll_opinions('V5',host),{'critic':'awaiting-opinion-receipt'})
            handoff.db.close()
            restored=ResearchHandoff(path,lambda:1000)
            self.addCleanup(restored.db.close)
            self.assertEqual(restored.poll_opinions('V5',host),{'critic':'opinion-consumed'})
            self.assertEqual(restored.poll_opinions('V5',host),{})
            self.assertEqual(restored.advance('critic',host),'repair')
            row=restored.db.execute('SELECT receipt FROM research_opinion_consumption').fetchone()
            import json
            self.assertEqual(json.loads(row[0])['disposition'],'reject')
            self.assertEqual(host.launches,1)
            proposed=restored.db.execute('SELECT mission,instruction,state FROM research_followup_tasks').fetchall()
            self.assertEqual([tuple(row) for row in proposed],[('V5','retain paired baseline','proposed')])
            self.assertEqual(restored.db.execute("SELECT count(*) FROM research_events WHERE state='opinion-consumed'").fetchone()[0],1)

    def test_crash_before_primary_creation_can_use_host_atomic_ensure(self):
        import json
        from hashlib import sha256
        with tempfile.TemporaryDirectory() as folder:
            h=ResearchHandoff(Path(folder)/'catalog',lambda:1000)
            self.addCleanup(h.db.close)
            spec=dict(task='critic',experiment='e',cycle='cycle',producer='writer',pool='independent',
                      evidence='paired.json',contract='v1',on_pass='continue',on_reject='repair',
                      authorization='cpu',takeover=True,dependencies=[],opinion_mission='V5')
            h.submit(spec)
            opinion=dict(decision='repair',reason='check horizon')
            h._set('critic','repair','check horizon',opinion)
            key=sha256(json.dumps([spec,opinion],sort_keys=True,separators=(',',':')).encode()).hexdigest()
            with h.db:
                h.db.execute('INSERT INTO research_opinion_consumption VALUES(?,?,NULL)',('critic',key))
            class Host:
                calls=0
                def valid(self,*args):return True
                def lookup_opinion_consumption(self,*args):return None
                def consume_opinion(self,*args):raise AssertionError('must reconcile by original key')
                def ensure_opinion_consumption(self,k,s,r):
                    self.calls+=1
                    return dict(intent=k,mission='V5',consumer_session='recovered',disposition='adapt',
                                reason='horizon differs',next_task='compare equal steps',evidence=['paired.json'])
                def verify_opinion_consumption(self,k,s,r,answer):return k==key
            host=Host()
            self.assertEqual(h.advance('critic',host),'repair')
            self.assertEqual(h.advance('critic',host),'repair')
            self.assertEqual(host.calls,1)
            # Simulate an earlier schema with a verified receipt but no task registry.
            with h.db:
                h.db.execute('DROP TABLE research_followup_tasks')
            upgraded=ResearchHandoff(h.path)
            self.addCleanup(upgraded.db.close)
            followup=upgraded.db.execute('SELECT task,mission,instruction,state FROM research_followup_tasks').fetchone()
            self.assertEqual(tuple(followup),(key,'V5','compare equal steps','proposed'))
            host.authorize_followup=lambda proposal: None
            self.assertEqual(upgraded.advance_followup(key,host),'awaiting-authorization')
            host.authorize_followup=lambda proposal: {'capability':'paired CPU comparison'}
            host.ensure_followup=lambda *args: {'verified_steps':4}
            host.verify_followup=lambda *args: False
            self.assertEqual(upgraded.advance_followup(key,host),'unverified')
            host.verify_followup=lambda k,p,b,result: result=={'verified_steps':4}
            self.assertEqual(upgraded.advance_followup(key,host),'completed')
            self.assertEqual(upgraded.advance_followup(key,None),'completed')
            for damaged in (None, 'null', 'invalid JSON'):
                with upgraded.db:
                    upgraded.db.execute('UPDATE research_followup_results SET receipt=? WHERE task=?',
                                        (damaged,key))
                self.assertEqual(upgraded.advance_followup(key,None),'unverified')
            with upgraded.db:
                upgraded.db.execute('DELETE FROM research_followup_results WHERE task=?',(key,))
            self.assertEqual(upgraded.advance_followup(key,None),'unverified')
