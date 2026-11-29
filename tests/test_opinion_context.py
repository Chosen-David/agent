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

    def test_receipt_recovery_preserves_unknown_model_usage(self):
        from unittest.mock import Mock
        from agent_runtime.native_opinion import NativeOpinionConsumer
        consumer = NativeOpinionConsumer.__new__(NativeOpinionConsumer)
        consumer.mission = 'm'
        consumer.admission = Mock()
        for usage, expected in [(None,None), ({'total':{}},None), ({'total':{'totalTokens':8}},8)]:
            consumer._receipt = lambda _: dict(native=json.dumps(dict(usage=usage)),response='{"intent":"k"}')
            self.assertEqual(consumer.lookup_opinion_consumption('k',{'opinion_mission':'m'}),{'intent':'k'})
            consumer.admission.settle.assert_called_with('opinion-k',expected,outcome='released')

    def test_bound_digest_does_not_excuse_invalid_successor_reply(self):
        from agent_runtime.native_opinion import NativeOpinionConsumer
        from agent_runtime.plan_review import sha
        consumer = NativeOpinionConsumer.__new__(NativeOpinionConsumer)
        consumer.mission = 'm'
        consumer.load_evidence = lambda _: {'x':1}
        spec = {'opinion_mission':'m'}
        for change in ({'disposition':'finished'},{'evidence':{'x':1}},{'evidence':'x'},
                       {'evidence':[{}]},{'unexpected':True}):
            reply = dict(disposition='adapt',evidence=['x'],next_task='measure',reason='check')
            reply.update(change)
            response = dict(reply,mission='m',intent='k',consumer_session='s')
            native = dict(identity={'context_id':'s'},status='completed',tools=[],response_sha256=sha(reply))
            consumer._receipt = lambda _: dict(response=json.dumps(response),native=json.dumps(native),
                                               packet_sha256=sha(consumer._packet(spec,'critic')))
            self.assertFalse(consumer.verify_opinion_consumption('k',spec,'critic',response))

    def test_compact_index_retains_scoped_decision_limitations_without_polarity_tag(self):
        from agent_runtime.mission_views import evidence_index
        nodes = [dict(id=k,kind='evidence',links={},summary=k) for k in ('old','paired','limit')]
        for key,targets,basis in [('prior',['a'],['old']),('current',['a'],['limit']),('other',['b'],['paired'])]:
            nodes.append(dict(id=key,kind='decision',summary=key,links=dict(about=targets,based_on=basis)))
        entries = {n['id']:n for n in evidence_index(dict(nodes=nodes))['catalog']}
        self.assertNotIn('summary',entries['old'])
        self.assertEqual(entries['limit']['summary'],'limit')
        self.assertEqual(entries['paired']['summary'],'paired')
        focused = evidence_index(dict(nodes=nodes, role='executor', focus=['prior']))
        summaries = {node['id']: node.get('summary') for node in focused['catalog']}
        self.assertEqual(summaries['old'], 'old')
        self.assertEqual(summaries['limit'], 'limit')
        self.assertEqual(summaries['paired'], 'paired')

    def test_list_reference_roundtrips_mixed_values_and_repeated_fields(self):
        from agent_runtime.mission_views import session_input
        text = '保留完整验收条件'*100
        packet = dict(contract=dict(steps=[None,text,False],same_steps=[None,text,False],goal=text))
        compressed = json.loads(session_input(packet))
        self.assertEqual(compressed['contract_list_refs'],{'steps':{'1':'goal'}})
        for name, entries in compressed.pop('contract_list_refs').items():
            for position, owner in entries.items():
                compressed['contract'][name][int(position)] = compressed['contract'][owner]
        for name, owner in compressed.pop('contract_field_refs').items():
            compressed['contract'][name] = compressed['contract'][owner]
        self.assertEqual(compressed,packet)

    def test_successor_packet_restores_mission_constraints_and_evidence_keys(self):
        text = '必须保留历史反例'*80
        contract = dict(acceptance=text,stop=text,deliverables=['report',text])
        packet = dict(contract=dict(task='decide'),opinion='review'*80,
                      evidence=dict(critic='review'*80,mission_contract=contract,negative='failed'))
        reduced = json.loads(prompt_packet(packet))
        refs = reduced.pop('mission_contract_refs')
        body = reduced['evidence']['mission_contract']
        for field,items in refs['contract_list_refs'].items():
            for index,owner in items.items():
                body[field][int(index)] = body[owner]
        for field,owner in refs['contract_field_refs'].items():
            body[field] = body[owner]
        reduced['opinion'] = reduced['evidence'][reduced.pop('opinion_evidence_key')]
        self.assertEqual(reduced,packet)
