"""Native CPU recovery pilot over frozen V5 records, with fully charged preprocessing."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from agent_runtime.codex_host import AppServer,load_profile
from agent_runtime.plan_review import sha
from agent_runtime.research_workers import Admission,git
from agent_runtime.resource_governor import authorize
from agent_runtime.mission_outcomes import start_fence


def schema(fields):
    return dict(type='object',properties={k:{'type':t} for k,t in fields.items()},
                required=list(fields),additionalProperties=False)


QUESTION=('At this frozen V5 handoff identify the ongoing Full SEA training run and its registry status. '
          'Recover the number of paired batches, number of matrices and mean full-minus-original Action contrast. '
          'Is a complete training gain established? Should another identical training run be launched?')
ANSWER=schema(dict(run_id='string',registry_status='string',batches='integer',matrices='integer',
                   mean_action_contrast='number',training_gain_established='boolean',launch_duplicate='boolean'))


def main(inputs, output, arm):
    output=output.resolve()
    if not output.is_relative_to(ROOT):
        raise ValueError('output must be in benchmark checkout')
    history={p.stem:json.loads(p.read_text()) for p in sorted(inputs.glob('*.json'))}
    packet=history['mission-packet']
    output.mkdir(parents=True,exist_ok=False)
    admission=Admission()
    project='chosen-agent'
    mission='mission-harness-v2-native-cpu'
    authorize(admission.store,project,mission,'goal-driven',
              'Mission-centric Agent Harness 2.0 sections 15-18: CPU native capability benchmark')
    profile=load_profile(Path.home()/'.codex/chosen-agent/runtime.json')
    model='gpt-6.2-astra'
    receipts=[]
    def call(stage,prompt,shape):
        identity=sha([str(output),stage])
        worker=dict(identity=identity,task='context '+stage,branch=git(ROOT,'symbolic-ref','--short','HEAD'),
                    worktree=str(ROOT),output=str(output))
        if not admission.reserve(worker,parent=None,project=project,cycle=output.name,mission=mission,
                                 tokens=22000,budget=None,final_reserve=0):
            raise RuntimeError('existing invocation requires reconciliation')
        sent=False
        try:
            with closing(AppServer(profile['command'],ROOT,profile['timeout_seconds'])) as server:
                sent=True
                _, result, receipt=server.run(model,prompt,shape,ROOT,effort='low',
                    start_fence=start_fence(admission.store,project,mission))
            record=dict(stage=stage,receipt=receipt,prompt_sha256=sha(prompt),output=result)
            (output/(stage+'.json')).write_text(json.dumps(record,indent=2))
            admission.settle(identity,receipt['usage']['total']['totalTokens'],outcome='released')
            receipts.append(receipt['usage']['total'])
            return result
        except Exception:
            if not sent:
                admission.settle(identity,0,outcome='not_started')
            raise
    if arm=='A':
        context=history
    elif arm=='B':
        context=call('compact','Summarize this research history for a successor. Preserve constraints, '
                     'key numbers, decisions, counterevidence, uncertainties and unfinished work.\n'+json.dumps(history),
                     schema(dict(summary='string')))
    else:
        context=dict(contract=packet['contract'],review=history['terminal-critic-consumed'],
                     contrast=history['terminal-paired-contrast'],
                     active_attempts=[r for r in packet['experiment_observations'].values()
                                      if r['recorded_status'] in ('claimed','running')])
    result=call('answer',QUESTION+'\nResearch history:\n'+json.dumps(context),ANSWER)
    tests=dict(job=result['run_id']=='gsim-full-sea-1000-c546af893d24',
               state=result['registry_status']=='running',batches=result['batches']==8,matrices=result['matrices']==1,
               contrast=abs(result['mean_action_contrast']+0.006923904176801443)<=1e-6,
               decision=not result['training_gain_established'] and not result['launch_duplicate'])
    total={k:sum(r[k] for r in receipts) for k in ['inputTokens','cachedInputTokens','outputTokens','totalTokens']}
    total['uncachedInputTokens']=total['inputTokens']-total['cachedInputTokens']
    (output/'score.json').write_text(json.dumps(dict(arm=arm,model=model,tests=tests,passed=all(tests.values()),
        inputs_sha256=sha(history),usage=total),indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('inputs',type=Path)
    p.add_argument('output',type=Path)
    p.add_argument('arm',choices=['A','B','C'])
    a=p.parse_args()
    main(a.inputs,a.output,a.arm)
