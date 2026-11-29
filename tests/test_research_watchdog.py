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

    def test_retry_deadline_uses_recent_admissions_and_recovers_after_restart(self):
        with tempfile.TemporaryDirectory() as folder:
            store = Store(Path(folder)/'db')
            now = [100]
            sample = dict(event='completion_claim',active_consumer=False,goal_state='unfinished',
                          external_block=False)
            def observe(tag):
                watch = ResearchWatchdog(store,clock=lambda:now[0],daily_limit=2,cooldown=60)
                return watch.observe(folder,dict(sample,evidence_sha256=tag*64),detailed_wait=True,
                    dispatch=lambda role,key,s:dict(incident=key,execution_id=tag))
            self.assertEqual(observe('a'),'dispatched')
            now[0]=160
            self.assertEqual(observe('b'),'dispatched')
            now[0]=170
            wait=observe('c')
            self.assertEqual(wait['constraints'],dict(cooldown=220,rolling_daily_limit=86500))
            now[0]=wait['retry_at']
            self.assertEqual(observe('c'),'dispatched')

    def test_restart_preserves_cooldown_longer_than_rolling_day(self):
        with tempfile.TemporaryDirectory() as folder:
            store = Store(Path(folder)/'db')
            calls = []
            def dispatch(role, key, sample):
                calls.append(key)
                return dict(incident=key, execution_id=key)
            def observe(now, evidence):
                sample = dict(event='completion_claim', active_consumer=False, goal_state='unfinished',
                              external_block=False, evidence_sha256=evidence*64)
                watch = ResearchWatchdog(store, clock=lambda:now, cooldown=172800, daily_limit=1)
                return watch.observe(folder, sample, detailed_wait=True, dispatch=dispatch)
            self.assertEqual(observe(100, 'a'), 'dispatched')
            wait = observe(86501, 'b')
            self.assertEqual(wait['constraints'], {'cooldown':172900})
            self.assertEqual(wait['retry_at'], 172900)
            self.assertEqual(observe(172900, 'b'), 'dispatched')
            self.assertEqual(len(calls), 2)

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

    def test_same_evidence_in_distinct_missions(self):
        with tempfile.TemporaryDirectory() as folder:
            store = Store(Path(folder) / 'db')
            sample = dict(event='research_decision_required', active_consumer=False,
                          goal_state='unfinished', external_block=False, evidence_sha256='a'*64)
            calls = []
            def launch(role, key, observed):
                calls.append(observed['mission'])
                return dict(incident=key, execution_id=observed['mission'])
            for mission in ('v4', 'v5', 'v4'):
                ResearchWatchdog(store).observe(folder, dict(sample, mission=mission), dispatch=launch)
            self.assertEqual(calls, ['v4', 'v5'])

    def test_idle_interval_is_owned_by_mission(self):
        with tempfile.TemporaryDirectory() as folder:
            now = [0]
            watch = ResearchWatchdog(Store(Path(folder)/'db'), clock=lambda: now[0],
                                     idle_seconds=10)
            def observe(mission, active=False):
                sample = dict(event='idle', mission=mission, active_consumer=active,
                              goal_state='unfinished', external_block=False,
                              owned_gpu_idle=True, evidence_sha256='1'*64)
                return watch.observe(folder, sample, dispatch=lambda role, key, sample:
                                     dict(incident=key, execution_id=mission))
            self.assertEqual(observe('A'), 'observing')
            now[0] = 11
            self.assertEqual(observe('B'), 'observing')
            self.assertEqual(observe('B', active=True), 'quiescent')
            self.assertEqual(observe('A'), 'dispatched')
