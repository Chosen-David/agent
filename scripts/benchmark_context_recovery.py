"""Native CPU recovery pilot over frozen V5 records, with fully charged preprocessing."""
import argparse
from contextlib import closing, nullcontext
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from agent_runtime.codex_host import AppServer,load_profile
from agent_runtime.plan_review import sha
from agent_runtime.native_opinion import prompt_packet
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


def repeated_call_reservation(store, project, mission, condition, initial=22000):
    """Use the largest settled usage for the exact benchmark condition as a floor."""
    with store.transaction() as db:
        row = db.execute("""SELECT max(used) FROM agent_claims
            WHERE project=? AND mission=? AND released=1 AND outcome='released'
            AND json_extract(binding,'$.benchmark_condition')=?""",
            (project,mission,condition)).fetchone()
    return max(initial,row[0] or 0)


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
    prior_totals={}
    def call(stage,prompt,shape,*,shared=None,continuing=False):
        identity=sha([str(output),stage])
        worker=dict(identity=identity,task='context '+stage,branch=git(ROOT,'symbolic-ref','--short','HEAD'),
                    worktree=str(ROOT),output=str(output))
        reservation = 22000
        if not continuing:
            condition = sha([model,profile['command'],stage,prompt,shape,'low','fresh-thread'])
            worker['benchmark_condition'] = condition
            reservation = repeated_call_reservation(admission.store,project,mission,condition)
        if not admission.reserve(worker,parent=None,project=project,cycle=output.name,mission=mission,
                                 tokens=reservation,budget=None,final_reserve=0):
            raise RuntimeError('existing invocation requires reconciliation')
        sent=False
        try:
            manager = nullcontext(shared) if shared else closing(AppServer(profile['command'],ROOT,profile['timeout_seconds']))
            with manager as server:
                sent=True
                fence=start_fence(admission.store,project,mission)
                if continuing:
                    _,result,receipt=server.continue_readonly(prompt,shape,effort='low',start_fence=fence)
                else:
                    _,result,receipt=server.run(model,prompt,shape,ROOT,effort='low',start_fence=fence)
            record=dict(stage=stage,reserved_tokens=reservation,receipt=receipt,prompt_sha256=sha(prompt),output=result)
            (output/(stage+'.json')).write_text(json.dumps(record,indent=2))
            thread=receipt['identity']['context_id']
            total=receipt['usage']['total']
            prior=prior_totals.get(thread,{})
            delta={k:total[k]-prior.get(k,0) for k in ('inputTokens','cachedInputTokens','outputTokens','totalTokens')}
            if any(v<0 for v in delta.values()) or delta['inputTokens']+delta['outputTokens']!=delta['totalTokens']:
                raise ValueError('invalid native per-call accounting')
            prior_totals[thread]=total
            admission.settle(identity,delta['totalTokens'],outcome='released')
            receipts.append(delta)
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
    elif arm in ('C','literal-opinion','referenced-opinion'):
        context=dict(contract=packet['contract'],review=history['terminal-critic-consumed'],
                     contrast=history['terminal-paired-contrast'],
                     active_attempts=[r for r in packet['experiment_observations'].values()
                                      if r['recorded_status'] in ('claimed','running')])
    if arm in ('D','E'):
        data={'job-register':{k:v['recorded_status'] for k,v in packet['experiment_observations'].items()},
              'review-scope':history['terminal-critic-consumed']['scope'],
              'paired-action':history['terminal-paired-contrast'],
              'historical-endpoints':history['endpoint-summary']}
        prefix='You are restoring this Mission at its recorded revision. Use supplied evidence only.\n'
        index={k:sha(v) for k,v in data.items()}
        pick={'type':'object','properties':{'ids':{'type':'array','items':{'type':'string','enum':sorted(data)}}},
              'required':['ids'],'additionalProperties':False}
        with closing(AppServer(profile['command'],ROOT,profile['timeout_seconds'])) as server:
            request=prefix+json.dumps(packet['contract'])+'\n'+QUESTION+'\nSelect necessary evidence IDs: '+json.dumps(index)
            ids=call('retrieve',request,pick,shared=server)['ids']
            payload={k:data[k] for k in dict.fromkeys(ids)}
            if any(sha(v)!=index[k] for k,v in payload.items()):
                raise ValueError('retrieval revision changed')
            common=QUESTION+'\nRetrieved evidence:\n'+json.dumps(payload)
            if arm=='D':
                result=call('answer',common,ANSWER,shared=server,continuing=True)
        if arm=='E':
            result=call('answer',prefix+json.dumps(packet['contract'])+'\n'+common,ANSWER)
    else:
        if arm in ('literal-opinion','referenced-opinion'):
            opinion=context['review']
            body=dict(contract=context['contract'],opinion=opinion,
                      evidence={k:v for k,v in context.items() if k!='contract'})
            text=(prompt_packet(body) if arm=='referenced-opinion' else
                  json.dumps(body,ensure_ascii=False,sort_keys=True,separators=(',',':')))
        else:
            text=json.dumps(context)
        result=call('answer',QUESTION+'\nResearch history:\n'+text,ANSWER)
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
    p.add_argument('arm',choices=['A','B','C','D','E','literal-opinion','referenced-opinion'])
    a=p.parse_args()
    main(a.inputs,a.output,a.arm)
