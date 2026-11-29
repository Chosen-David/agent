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
