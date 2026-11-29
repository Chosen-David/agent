import json
from pathlib import Path
import tempfile
import unittest

from agent_runtime.context_baseline import summarize


class ContextBaselineTests(unittest.TestCase):
    def test_partial_history_and_identity_cannot_grade_another_turn(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            totals = dict(input_tokens=5, cached_input_tokens=2, output_tokens=1, total_tokens=6)
            events = [{'type': 'thread.started', 'thread_id': 'a'}, {'type': 'turn.started'},
                      {'type': 'turn.completed', 'usage': totals}]
            (root/'events').write_text('\n'.join(map(json.dumps, events)))
            info = dict(total_token_usage=totals, last_token_usage=totals)
            count = dict(type='event_msg', payload=dict(type='token_count', info=info))
            identity = dict(type='session_meta', payload=dict(id='a'))
            def read():
                (root/'rollout').write_text('\n'.join(map(json.dumps, [identity, count, count])))
                return summarize(root/'events', root/'rollout')
            self.assertEqual(read()['counted_inferences'], 1)
            self.assertEqual(read()['uncached_input_tokens'], 3)
            emitted = [dict(type='item.completed', item=dict(type='command_execution',id=str(i),
                            aggregated_output='测量')) for i in range(2)]
            (root/'events').write_text('\n'.join(map(json.dumps,events[:2]+emitted+events[2:])))
            profile = summarize(root/'events',root/'rollout',details=True)
            self.assertEqual(len(profile['inferences']),1)
            self.assertEqual(profile['command_outputs'][1]['identical_output_to'],'0')
            self.assertEqual(profile['command_outputs'][0]['output_bytes'],6)
            identity['payload']['id'] = 'b'
            with self.assertRaisesRegex(ValueError, 'identity'):
                read()
            identity['payload']['id'] = 'a'
            info['last_token_usage'] = dict(totals, input_tokens=4)
            with self.assertRaisesRegex(ValueError, 'incomplete'):
                read()
