"""Matched native trials on V4 timing evidence and allocation constraints."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts.benchmark_context_recovery import repeated_call_reservation, schema
from agent_runtime.codex_host import AppServer, load_profile
from agent_runtime.documents import atomic_json
from agent_runtime.mission_outcomes import start_fence
from agent_runtime.mission_views import evidence_index, session_input
from agent_runtime.plan_review import sha
from agent_runtime.research_workers import Admission, git, reserved_native_turn

QUESTION = ('For the recorded V4 window give the percentage of summed longest-step time inside the optimizer '
            'for Muon and AdamW. Does the subtraction give a measured throughput improvement? '
            'How many H200s does the next matched host-stack diagnostic require? '
            'Can the current host launch that matched diagnostic now? Is the performance mission achieved?')
SHAPE = schema(dict(muon_percent='number',adamw_percent='number',measured_gain='boolean',
                    required_cards='integer',launch_now='boolean',achieved='boolean'))


ARCHIVE = ROOT/'agent_doc/results/mission-context-v5-pilot/v4-timer-recovery'


def fixture_contexts(packet_path, protocol):
    packet = json.loads(packet_path.read_bytes())
    if packet['mission']!='V4-Muon-performance' or packet['basis']!=[1,34]:
        raise ValueError('expected the approved V4 revision 34 fixture')
    packet['focus'] = list(dict.fromkeys(packet['focus'] + ['paired-200-rank-timer-share']))
    if sha(packet) != protocol['packet_sha256']:
        raise ValueError('V4 fixture differs from the registered protocol')
    return dict(full=session_input(packet),index=session_input(evidence_index(packet)))


def run(packet_path, output):
    protocol = json.loads((ARCHIVE/'protocol.json').read_bytes())
    contexts = fixture_contexts(packet_path, protocol)
    if protocol['question'] != QUESTION or protocol['schema'] != SHAPE:
        raise ValueError('V4 question or response schema differs from the experiment protocol')
    order = protocol['order']
    output.mkdir(parents=True,exist_ok=False)
    atomic_json(output/'protocol.json',protocol)
    admission = Admission()
    project,mission='chosen-agent','mission-harness-v2-native-cpu'
    model='gpt-6.2-astra'
    profile=load_profile(Path.home()/'.codex/chosen-agent/runtime.json')
    for trial,arm in enumerate(order,1):
        prompt=QUESTION+'\nFrozen mission evidence:\n'+contexts[arm]
        key=sha([str(output),trial,arm])
        condition=sha([model,profile['command'],'answer',prompt,SHAPE,'low','fresh-thread'])
        worker=dict(identity=key,task='V4 window recovery',branch=git(ROOT,'symbolic-ref','--short','HEAD'),
                    worktree=str(ROOT),output=str(output),benchmark_condition=condition)
        reservation=repeated_call_reservation(admission.store,project,mission,condition)
        if not admission.reserve(worker,parent=None,project=project,mission=mission,cycle=key,
                                 tokens=reservation,budget=None,final_reserve=0):
            raise RuntimeError('existing V4 benchmark invocation requires reconciliation')
        with reserved_native_turn(admission,key,start_fence(admission.store,project,mission)) as fence:
            with closing(AppServer(profile['command'],ROOT,profile['timeout_seconds'])) as server:
                _,reply,receipt=server.run(model,prompt,SHAPE,ROOT,effort='low',start_fence=fence)
            atomic_json(output/f'{trial}-{arm}.json',dict(reply=reply,receipt=receipt,prompt_sha256=sha(prompt),
                                                        reservation=reservation))
            admission.settle(key,receipt['usage']['total']['totalTokens'])
        print(trial,arm,receipt['usage']['total']['inputTokens'],flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('packet',type=Path)
    parser.add_argument('output',type=Path)
    args=parser.parse_args()
    run(args.packet,args.output.resolve())
