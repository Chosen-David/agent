"""Host binding for the particular CPU-only follow-up approved by the trial contract."""
from pathlib import Path
import json
import sys
from decimal import Decimal

from agent_runtime.research_handoff import ResearchHandoff
from agent_runtime.plan_review import sha

root=Path(__file__).resolve().parent
report=json.loads((root/'report.json').read_text())
key=report['consumption']['intent']
class Host:
    def authorize_followup(self,proposal):
        if (key==proposal['task'] and proposal['instruction']==report['consumption']['next_task']
                and proposal['mission']=='mission-harness-v2-native-cpu'
                and report['spec']['authorization']=='CPU only'
                and key=='85caf4dcb8994c325f53b679a5f0429f8e8f3c3637128e54b978cce2a7c9b607'):
            return dict(capability='scalar quadratic CPU diagnostic',rates=[0.1,0.08],steps=[4,12],start=1)
    def ensure_followup(self,key,proposal,binding):
        artifact=root/'followup.json'
        if artifact.exists():
            return json.loads(artifact.read_text())
        rows=[]
        for steps in binding['steps']:
            for rate in binding['rates']:
                x=binding['start']
                for _ in range(steps):
                    x-=2*rate*x
                rows.append(dict(steps=steps,rate=rate,loss=x*x))
        receipt=dict(task=key,binding_sha256=sha(binding),rows=rows)
        with artifact.open('x') as stream:json.dump(receipt,stream,indent=2)
        return receipt
    def verify_followup(self,key,proposal,binding,result):
        expected={(n,r):float((1-2*Decimal(str(r)))**(2*n)) for n in binding['steps'] for r in binding['rates']}
        actual={(r['steps'],r['rate']):r['loss'] for r in result['rows']}
        return (result['task']==key and result['binding_sha256']==sha(binding) and len(result['rows'])==len(expected)
                and actual.keys()==expected.keys() and all(abs(actual[k]-v)<1e-14 for k,v in expected.items()))

if __name__=='__main__':
    h=ResearchHandoff(root/'review.sqlite')
    try:
        state=h.advance_followup(key, Host())
        print(state)
        sys.exit(0 if state=='completed' else 1)
    finally:h.db.close()
