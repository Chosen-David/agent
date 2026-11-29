from agent_runtime.core import Store
from agent_runtime.research_workers import Admission
from agent_runtime.resource_governor import authorize,record_contract
from agent_runtime.mission_state import MissionGraph
from agent_runtime.mission_experiments import bind_experiment,reconcile
from agent_runtime.mission_views import compile_views
from pathlib import Path
import json,sqlite3,hashlib
import argparse
parser=argparse.ArgumentParser(description='Build an isolated inventory of the selected Forge training attempts')
parser.add_argument('catalog',type=Path)
parser.add_argument('destination',type=Path)
args=parser.parse_args()
root=args.destination
root.mkdir(parents=True,exist_ok=False)
dbpath=args.catalog.resolve(strict=True)
source=sqlite3.connect(dbpath.as_uri()+'?mode=ro',uri=True)
source.execute('BEGIN')
store=Store(root/'mission.sqlite')
Admission(store)
project='forge-universal'
rows=[(c,o,json.loads(r)) for c,o,r in source.execute('select claim,owner,request from training_claims order by claim')]
for mission in ['V4','V5']:
 auth='Read-only experiment inventory under user mission section 21; zero new model or GPU allocation'
 authorize(store,project,mission,'strict',auth,0)
 v4=mission=='V4'
 requirements=(['Persistent FlexShard','Owner pipeline','compute/communication overlap','H200 kernels','same-layout AdamW','profiling'] if v4 else ['Original Pion','ER-SEA','Full SEA','RMS Muon','Action and Video losses','update magnitude, effective and stable rank, spectral directions'])
 spec=dict(original_goal='以 Profiling 推进 V4 性能优化' if v4 else '依据真实证据推进 V5 Loss 优化',
  task_type='performance-driven' if v4 else 'hypothesis-driven',scope='Read-only inventory of existing claims for production migration',
  required_research=requirements,constraints=['Preserve checkpoint and running training','Independent validation before conclusions'],
  experiment_protocol='100-step screening; confirm valuable candidates at a matched layout' if v4 else 'Matched complete trajectories, Action and Video objectives separately',
  baselines=['same-layout AdamW'] if v4 else ['Original Pion','RMS Muon'],
  targets=['compare steady-state throughput with correctness preserved'] if v4 else ['improve loss under a fair matched training recipe'],
  allowed_negative_results=['Record unsupported candidates and unresolved branches'],acceptance=['Resolve registered claims by exact attempt','Track remaining evidence gaps'],
  resource_authorization=auth,deliverables=['Evidence-linked human and agent views'],stop_conditions=['Inventory reconciled; production research remains in progress'],
  human_decisions=['Any new resource authorization or changed acceptance criteria'])
 digest=hashlib.sha256(json.dumps(spec,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
 record_contract(store,project,mission,spec,expected_revision=0,approval='user-scope-section-21-inventory',verify_approval=lambda p,m,v,h,a:(p,m,v,h,a)==(project,mission,0,digest,'user-scope-section-21-inventory'))
 graph=MissionGraph(store,project,mission)
 graph.append('question','question',spec['original_goal'],links={},basis=(1,0))
 focus=[]
 for c,o,r in rows:
  name=r['trajectory'] if v4 else r['run_id']
  if not name.startswith('persistent41-' if v4 else 'gsim-'):continue
  bind_experiment(graph,dbpath,node=name,summary=r['purpose'],tests=['question'],basis=graph.snapshot()['basis'],claim=c,owner=o)
  focus.append(name)
 snap=graph.snapshot()
 snap['experiment_observations']=reconcile(snap,dbpath)
 packet,html=compile_views(snap,focus=focus,role='critic')
 (root/(mission+'.json')).write_text(json.dumps(packet,indent=2,ensure_ascii=False))
 (root/(mission+'.html')).write_text(html)
 print(mission,len(focus),snap['basis'])
source.close()
