import json
import unittest
from agent_runtime.native_opinion import prompt_packet


class OpinionContext(unittest.TestCase):
    def test_reference_preserves_critic_and_counterevidence(self):
        opinion = {'negative': '无长期收益'*40, 'early': 0.9}
        packet = dict(contract='preserve scope', opinion=opinion,
                      evidence={'review':dict(reversed(list(opinion.items()))),'opposing':'other observation'})
        text = prompt_packet(packet)
        decoded = json.loads(text)
        self.assertEqual(decoded['evidence'][decoded['opinion_evidence_key']], opinion)
        self.assertEqual(decoded['contract'], packet['contract'])
        self.assertEqual(decoded['evidence'], packet['evidence'])
        self.assertEqual(text.count(opinion['negative']),1)

    def test_python_equal_but_distinct_json_values_are_preserved(self):
        packet = dict(contract={},opinion={'allowed':False}, evidence={'near':{'allowed':0}})
        self.assertEqual(json.loads(prompt_packet(packet)), packet)

    def test_source_packet_preserves_all_contract_fields_and_evidence(self):
        from agent_runtime.mission_views import session_input
        contract = dict(acceptance='相同要求'*100, stop_conditions='相同要求'*100, a=False, b=0)
        packet = dict(contract=contract, nodes=['counterevidence'], basis=[1,2])
        compact = json.loads(session_input(packet))
        for name, target in compact.pop('contract_field_refs').items():
            compact['contract'][name] = compact['contract'][target]
        self.assertEqual(json.dumps(compact,sort_keys=True), json.dumps(packet,sort_keys=True))
        self.assertEqual(packet['contract'], contract)

    def test_archived_lookup_checks_content_scope_and_state(self):
        from pathlib import Path
        import tempfile
        from agent_runtime.mission_views import archived_evidence, evidence_index
        packet=dict(project='p',mission='m',role='critic',focus=['exp'],basis=[1,4],
                    state_sha256='old',nodes=[dict(id='exp',kind='experiment',links={})])
        digest=evidence_index(packet)['packet_sha256']
        args=dict(digest=digest,project='p',mission='m',role='critic',focus=['exp'],ids=['exp'],state_sha256='old')
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'packet.json'
            path.write_text(json.dumps(packet))
            self.assertEqual(archived_evidence(path,**args)['basis'],[1,4])
            with self.assertRaisesRegex(ValueError,'scope'):
                archived_evidence(path,**dict(args,role='primary'))
            with self.assertRaisesRegex(ValueError,'snapshot digest'):
                archived_evidence(path,**dict(args,state_sha256='new'))
            packet['nodes'][0]['summary']='modified'
            path.write_text(json.dumps(packet))
            with self.assertRaisesRegex(ValueError,'packet digest'):
                archived_evidence(path,**args)

    def test_signed_response_requires_bound_mission_and_actionable_text(self):
        from agent_runtime.native_opinion import NativeOpinionConsumer
        from agent_runtime.plan_review import sha
        consumer = NativeOpinionConsumer.__new__(NativeOpinionConsumer)
        consumer.mission = 'm'
        consumer.load_evidence = lambda spec: {'raw': 'endpoint'}
        spec = {'opinion_mission': 'm'}
        packet = consumer._packet(spec, 'critic')
        for task, reason, mission, intent, valid in [
            ('compare', 'gap', 'm', 'k', True),
            ('  ', 'gap', 'm', 'k', False),
            ('compare', '', 'm', 'k', False),
            ('compare', 'gap', 'other', 'k', False),
            ('compare', 'gap', 'm', 'other', False),
        ]:
            reply = dict(next_task=task, reason=reason, disposition='adapt', evidence=['raw'])
            response = dict(reply, mission=mission, intent=intent, consumer_session='session')
            native = dict(identity={'context_id': 'session'}, status='completed', tools=[],
                          response_sha256=sha(reply))
            row = dict(response=json.dumps(response), native=json.dumps(native), packet_sha256=sha(packet))
            consumer._receipt = lambda key: row
            with self.subTest(task=task, reason=reason, mission=mission, intent=intent):
                self.assertEqual(consumer.verify_opinion_consumption('k', spec, 'critic', response), valid)
