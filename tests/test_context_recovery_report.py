from pathlib import Path
import json
import tempfile
import unittest

from scripts.report_context_recovery import collect


class RecoveryReportTests(unittest.TestCase):
    def test_cumulative_snapshots_and_reset_bindings(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            def receipt(thread,inp,out):
                return {'receipt':{'identity':{'model_id':'model','context_id':thread},'status':'completed',
                                    'tools':[],'usage':{'total':{'inputTokens':inp,'cachedInputTokens':0,
                                                                 'outputTokens':out,'totalTokens':inp+out}}}}
            total={'inputTokens':20,'cachedInputTokens':0,'outputTokens':3,'totalTokens':23,'uncachedInputTokens':20}
            (root/'score.json').write_text(json.dumps(dict(arm='D',model='model',usage=total)))
            (root/'retrieve.json').write_text(json.dumps(receipt('one',6,1)))
            (root/'answer.json').write_text(json.dumps(receipt('one',20,3)))
            seen = set()
            _,rows=collect(root, seen_threads=seen)
            with self.assertRaisesRegex(ValueError,'across independent trials'):
                collect(root, seen_threads=seen)
            self.assertEqual([row['totalTokens'] for row in rows],[7,16])
            score = json.loads((root/'score.json').read_bytes())
            score['usage']['uncachedInputTokens'] -= 1
            (root/'score.json').write_text(json.dumps(score))
            with self.assertRaisesRegex(ValueError,'uncached'):
                collect(root)
            (root/'answer.json').write_text(json.dumps(receipt('two',20,3)))
            with self.assertRaisesRegex(ValueError,'reset'):
                collect(root)
