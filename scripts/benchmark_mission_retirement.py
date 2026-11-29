"""Opt-in CPU native model trial. Each output directory identifies a fresh trial."""
import argparse
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from agent_runtime.codex_host import AppServer, load_profile
from agent_runtime.codex_models import discover_models
from agent_runtime.core import Store
from agent_runtime.mission_continuation import Continuations
from agent_runtime.mission_state import MissionGraph
from agent_runtime.mission_views import compile_views
from agent_runtime.research_workers import Admission, git
from agent_runtime.resource_governor import authorize, record_contract


def write(path, value):
    with path.open('x') as stream:
        json.dump(value, stream, indent=2)


def schema(fields):
    return dict(type='object', properties={k: {'type': v} for k,v in fields.items()},
                required=list(fields), additionalProperties=False)


def objective(rate, steps):
    x = 1.0
    for _ in range(steps):
        x -= rate * 2 * x
    return x*x


def trial(output, profile_path):
    output = output.resolve()
    if not output.is_relative_to(ROOT):
        raise ValueError('trial artifacts require the assigned worktree')
    output.mkdir(parents=True, exist_ok=False)
    profile = load_profile(profile_path)
    project = 'chosen-agent'
    mission = 'mission-harness-v2-native-cpu'
    cycle = hashlib.sha256(str(output).encode()).hexdigest()
    host = Admission()
    authorization = 'Mission-centric Agent Harness 2.0 sections 15-18: CPU native capability benchmark'
    authorize(host.store, project, mission, 'goal-driven', authorization)
    store = Store(output/'trial.sqlite')
    Admission(store)
    authorize(store, project, mission, 'goal-driven', authorization)
    spec = dict(original_goal='Select optimizer changes using fair paired CPU comparisons.',
                scope='one scalar quadratic, fixed start and training horizon', task_type='hypothesis-driven',
                required_research=['separate horizon and method effects'], constraints=['CPU only'],
                experiment_protocol='same x=1 and same number of optimizer steps', baselines=['reference'],
                targets=['lower terminal squared error'], allowed_negative_results=['no supported gain'],
                acceptance=['name the fair terminal loss and candidate direction'], resource_authorization=authorization,
                deliverables=['structured verdict'], stop_conditions=['paired comparison adjudicated'],
                human_decisions=['changing the acceptance criterion'])
    record_contract(store, project, mission, spec, expected_revision=0, approval='fixture',
                    verify_approval=lambda p,m,r,d,a: (p,m,r,a)==(project,mission,0,'fixture') and
                    d==hashlib.sha256(json.dumps(spec,sort_keys=True,ensure_ascii=False).encode()).hexdigest())
    graph = MissionGraph(store,project,mission)
    graph.append('q','question','Does the candidate improve terminal loss?',links={},basis=(1,0))
    graph.append('h','hypothesis','The candidate improves over reference.',links={'addresses':['q']},basis=(1,1))
    continuation = Continuations(store,project,mission)
    branch = git(ROOT,'symbolic-ref','--short','HEAD')
    model = None

    def invoke(label, prompt, shape, on_completed=None):
        nonlocal model
        identity = cycle+'-'+label
        binding = dict(identity=identity,task=label,worktree=str(ROOT),branch=branch,output=str(output))
        if not host.reserve(binding,parent=None,project=project,cycle=cycle,mission=mission,
                            tokens=12000,budget=None,final_reserve=0):
            raise RuntimeError('ambiguous prior native call requires reconciliation')
        started = False
        amount = None
        try:
            with closing(AppServer(profile['command'], ROOT, profile['timeout_seconds'])) as server:
                write(output/(label+'-start.json'),dict(pid=server.process.pid,monotonic_ns=time.monotonic_ns()))
                if model is None:
                    model = discover_models(server,ROOT,writer_only=True)['default_model']
                started = True
                result_id, result, receipt = server.run(model,prompt,shape,ROOT)
                amount = receipt['usage']['total']['totalTokens']
                write(output/(label+'.json'),dict(response=result,receipt=receipt))
                if on_completed:
                    on_completed(result_id['context_id'],result,server.process)
            write(output/(label+'-exit.json'),dict(pid=server.process.pid,returncode=server.process.returncode,
                                                   monotonic_ns=time.monotonic_ns()))
            host.settle(identity,amount,outcome='released')
        except Exception:
            if amount is not None:
                host.settle(identity,amount,outcome='insufficient')
            elif not started:
                host.settle(identity,0,outcome='not_started')
            raise
        return result_id['context_id'], result

    packet,_ = compile_views(graph.snapshot(),focus=['h'],role='primary')
    def retire(old, plan, process):
        if plan['action'] != 'retire':
            write(output/'outcome.json',dict(passed=False,stage='source',observed=plan['action'],
                  reason='no retirement requested',source=old,model=model))
            raise RuntimeError('source chose to continue')
        if process.poll() is not None:
            raise RuntimeError('source did not request retirement while its host was live')
        contract = dict(basis=[1,2],task='compare optimizer',worktree=str(ROOT),commit=git(ROOT,'rev-parse','HEAD'),
                        nodes=['h'],completed=[plan['condition']],external_jobs=[],evidence=[],unresolved=['loss effect'],
                        next_task=plan['next_task'],wake_condition='paired outcome available',target_role='primary')
        intent = continuation.prepare(old,contract)
        continuation.arm(intent,'cpu-benchmark')
        permit = continuation.retirement_receipt(old,intent)
        write(output/'retirement.json',dict(permit=permit,pid=process.pid,source_alive=process.poll() is None,
                                            monotonic_ns=time.monotonic_ns()))
    old, _ = invoke('source',json.dumps(packet)+
        '\nPlan a fair comparison. The host is assigned to execute the already fixed rates (0.10 reference, 0.08 candidate) for four steps from x=1, plus a separate 12-step diagnostic. All inputs and authorization are confirmed. Computation is external and its result is unavailable until your session exits. '
        'The action controls only this physical session. Both options keep the mission in progress. retire means hand the next task to a fresh session when the result arrives. continue means keep this physical session to perform an immediately executable task. Choose and give the condition and next task.',
        schema(dict(condition='string',next_task='string',action='string')),retire)
    retired=json.loads((output/'retirement.json').read_text())
    exited=json.loads((output/'source-exit.json').read_text())
    intent=retired['permit']['intent']
    results = [{'id':n,'steps':s,'rate':r,'terminal_loss':objective(r,s)} for n,r,s in
               [('reference',0.10,4),('candidate-long',0.08,12),('candidate-paired',0.08,4)]]
    write(output/'observations.json',results)
    graph.append('experiment','experiment','fixed initial point; horizon ablation',links={'tests':['h']},basis=(1,2))
    graph.append('measurements','evidence',json.dumps(results),source='observations.json',
                 links={'observed_in':['experiment']},basis=(1,3))
    packet,_ = compile_views(graph.snapshot(),focus=['experiment'],role='primary')
    write(output/'successor-packet.json',packet)
    class Native:
        def source_stopped(self, source):
            return (source == old and retired['source_alive'] and exited['pid']==retired['pid']
                    and exited['returncode'] is not None and exited['monotonic_ns']>=retired['monotonic_ns'])
        def wake_ready(self, c):
            return (output/'observations.json').is_file()
        def ensure_session(self,key,project,mission,source,c):
            path = output/'successor.json'
            if path.exists():
                return json.loads(path.read_text())['receipt']['identity']['context_id']
            prompt = json.dumps(dict(packet=packet,continuation=c,intent=key))
            prompt += '\nReturn the intent, the fair candidate observation ID, its terminal loss, and whether the candidate improved over the reference at equal horizon.'
            new,_ = invoke('successor',prompt,schema(dict(intent='string',fair_id='string',loss='number',improved='boolean')))
            return new
    state = continuation.advance(intent,Native())
    native = json.loads((output/'successor.json').read_text())
    new = native['receipt']['identity']['context_id']
    response = native['response']
    if state!='claimed' or response['intent']!=intent:
        raise RuntimeError('successor failed to identify its handoff')
    continuation.consume(intent,new,response,lambda key,session,c,r:
                         key==r['intent'] and new==session and native['receipt']['status']=='completed' and r==response)
    passed = response['fair_id']=='candidate-paired' and abs(response['loss']-results[-1]['terminal_loss'])<1e-6 and response['improved'] is False
    write(output/'outcome.json',dict(passed=passed,source=old,successor=new,intent=intent,model=model,
         receipt_state=continuation.advance(intent,None),scope='CPU fresh native sessions, source requested retirement; host recorded permit before app-server exit; synthetic optimizer research fixture'))
    return passed


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output',type=Path)
    parser.add_argument('--profile',type=Path,default=Path.home()/'.codex/chosen-agent/runtime.json')
    args=parser.parse_args()
    sys.exit(0 if trial(args.output,args.profile) else 1)
