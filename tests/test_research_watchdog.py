from pathlib import Path
import tempfile
import unittest
from agent_runtime.core import Store
from agent_runtime.research_watchdog import ResearchWatchdog


class LivenessTests(unittest.TestCase):
    def test_idle_restart_and_new_cycle_dedup(self):
        with tempfile.TemporaryDirectory() as folder:
            store=Store(Path(folder)/'db')
            now=[0]
            calls=[]
            def dispatch(role,key,sample):
                calls.append(role)
                return dict(incident=key,execution_id='controlled')
            def observe():
                return ResearchWatchdog(store,clock=lambda:now[0]).observe(folder,sample,dispatch=dispatch)
            sample=dict(event='idle',active_consumer=False,goal_state='unfinished',external_block=False,
                        evidence_sha256='1'*64,owned_gpu_idle=True)
            self.assertEqual(observe(),'observing')
            now[0]=1801
            self.assertEqual(observe(),'observing')
            for _ in range(29):
                now[0]+=60
                self.assertEqual(observe(),'observing')
            now[0]+=60
            self.assertEqual(observe(),'dispatched')
            self.assertEqual(observe(),'dispatched')
            sample['evidence_sha256']='2'*64
            self.assertEqual(observe(),'rate-limited')
            sample['event']='checkpoint_restore_failed'
            self.assertEqual(observe(),'dispatched')
            sample['external_block']=True
            self.assertEqual(observe(),'quiescent')
            self.assertEqual(calls,['critic','primary'])

    def test_ambiguous_submission_recovers_original_execution(self):
        with tempfile.TemporaryDirectory() as folder:
            watch=ResearchWatchdog(Store(Path(folder)/'db'))
            sample=dict(event='research_decision_required',active_consumer=False,goal_state='unfinished',
                        external_block=False,evidence_sha256='a'*64)
            calls=[]
            def lost(role,key,sample):
                calls.append(key)
                raise TimeoutError('response lost')
            with self.assertRaises(TimeoutError):
                watch.observe(folder,sample,dispatch=lost)
            self.assertEqual(watch.observe(folder,sample,dispatch=lost),'reconcile-dispatch')
            self.assertEqual(watch.observe(folder,sample,dispatch=lost,reconcile=lambda key:
                             dict(incident=key,execution_id='original-turn')),'dispatched')
            self.assertEqual(len(calls),1)
