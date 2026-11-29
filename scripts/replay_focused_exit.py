"""Replay a real scoped packet against two pinned versions of the index compiler."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from agent_runtime.documents import atomic_json
from agent_runtime.mission_experiments import exit_observation_id


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('packet','output'):
        parser.add_argument(name,type=Path)
    for name in ('baseline','candidate'):
        parser.add_argument('--'+name,required=True)
    args = parser.parse_args()
    replay_packet(args.packet,args.output,args.baseline,args.candidate)


def replay_packet(packet_path, output, baseline, candidate):
    raw = packet_path.read_bytes()
    packet = json.loads(raw)
    targets = {}
    for experiment in packet['nodes']:
        ref = experiment.get('source')
        if experiment['id'] not in packet['focus'] or not isinstance(ref,dict) or ref.get('type')!='training-attempt/v1':
            continue
        observations = sorted((n for n in packet['nodes'] if experiment['id'] in n['links'].get('observed_in',[])),
                              key=lambda n:n['revision'])
        if len(observations)>=2 and observations[-1]['id']==exit_observation_id(ref):
            targets[experiment['id']] = observations[-2]['id']
    if not targets:
        raise ValueError('packet contains no focused late exit with prior scientific evidence')
    replay = dict(signature='late-exit-displaces-focused-evidence',test='focused scientific summary after exit',
                  fixture_path=os.path.relpath(packet_path.resolve(strict=True),output.resolve().parent),
                  fixture_sha256=hashlib.sha256(raw).hexdigest(),single_experiment_focus=targets,basis=packet['basis'])
    program = """import json,sys
from agent_runtime.mission_views import evidence_index
p=json.load(sys.stdin)
expected={n['id']:n['summary'] for n in p['nodes']}
for experiment,key in json.loads(sys.argv[1]).items():
    index={n['id']:n for n in evidence_index(dict(p,focus=[experiment]))['catalog']}
    if index[key].get('summary')!=expected[key]:sys.exit(42)
"""
    for arm, version in [('baseline',baseline),('candidate',candidate)]:
        commit = subprocess.check_output(['git','rev-parse','--verify',version+'^{commit}'],cwd=ROOT,text=True).strip()
        with tempfile.TemporaryDirectory() as tmp:
            archive = subprocess.check_output(['git','archive',commit,'agent_runtime'],cwd=ROOT)
            subprocess.run(['tar','-xf','-','-C',tmp],input=archive,check=True)
            code = subprocess.run([sys.executable,'-E','-B','-c',program,json.dumps(targets)],input=raw,cwd=tmp).returncode
        if code not in (0,42):
            raise RuntimeError(f'{arm} compiler failed independently of the outcome grader: {code}')
        replay[arm]=dict(commit=commit,returncode=code,reproduced=code==42)
    atomic_json(output,replay)
    return replay


if __name__=='__main__':
    main()
