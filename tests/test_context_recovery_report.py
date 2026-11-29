from pathlib import Path
import json
import tempfile
import unittest

from scripts.report_context_recovery import collect, grade, sha


class RecoveryReportTests(unittest.TestCase):
    def test_cumulative_snapshots_and_reset_bindings(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            answer=dict(run_id='wrong',registry_status='running',batches=8,matrices=1,
                        mean_action_contrast=0,training_gain_established=False,launch_duplicate=False)
            def receipt(thread,inp,out):
                return {'output':answer,'receipt':{'response_sha256':sha(answer),'identity':{'model_id':'model','context_id':thread},'status':'completed',
                                    'tools':[],'usage':{'total':{'inputTokens':inp,'cachedInputTokens':0,
                                                                 'outputTokens':out,'totalTokens':inp+out}}}}
            total={'inputTokens':20,'cachedInputTokens':0,'outputTokens':3,'totalTokens':23,'uncachedInputTokens':20}
            (root/'score.json').write_text(json.dumps(dict(arm='D',model='model',usage=total,tests=grade(answer),passed=False)))
            (root/'retrieve.json').write_text(json.dumps(receipt('one',6,1)))
            (root/'answer.json').write_text(json.dumps(receipt('one',20,3)))
            seen = set()
            _,rows=collect(root, seen_threads=seen)
            with self.assertRaisesRegex(ValueError,'across independent trials'):
                collect(root, seen_threads=seen)
            self.assertEqual([row['totalTokens'] for row in rows],[7,16])
            score = json.loads((root/'score.json').read_bytes())
            score['passed'] = True
            (root/'score.json').write_text(json.dumps(score))
            with self.assertRaisesRegex(ValueError,'grade differs'):
                collect(root)
            score['passed'] = False
            score['usage']['uncachedInputTokens'] -= 1
            (root/'score.json').write_text(json.dumps(score))
            with self.assertRaisesRegex(ValueError,'uncached'):
                collect(root)
            (root/'answer.json').write_text(json.dumps(receipt('two',20,3)))
            with self.assertRaisesRegex(ValueError,'reset'):
                collect(root)


class ReservationCalibration(unittest.TestCase):
    def test_only_settled_matching_observations_raise_next_reservation(self):
        from agent_runtime.core import Store
        from agent_runtime.research_workers import Admission
        from scripts.benchmark_context_recovery import repeated_call_reservation
        import tempfile
        from pathlib import Path
        import json
        with tempfile.TemporaryDirectory() as tmp:
            store=Store(Path(tmp)/'ledger')
            Admission(store)
            with store.transaction() as db:
                for i,(mission,condition,used,released) in enumerate([
                        ('m','same',28834,1),('m','same',27206,1),('other','same',80000,1),
                        ('m','different',90000,1),('m','same',100000,0)]):
                    db.execute("""INSERT INTO agent_claims(identity,project,mission,cycle,binding,
                        reserved,used,released,outcome) VALUES(?,?,?,?,?,?,?,?,?)""",
                        (str(i),'p',mission,'cycle',json.dumps({'benchmark_condition':condition}),
                         22000,used,released,'released'))
            self.assertEqual(repeated_call_reservation(store,'p','m','same'),28834)
            self.assertEqual(repeated_call_reservation(store,'p','m','unseen'),22000)
