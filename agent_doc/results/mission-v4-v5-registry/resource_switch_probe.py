from pathlib import Path
import sys,json,subprocess
from agent_runtime.core import Store
from agent_runtime.research_workers import Admission
from agent_runtime.resource_governor import bind_project_limit,usage
tree=Path(sys.argv[1]);stage=sys.argv[2]; area=Path(__file__).parent
a=Admission(Store(area/'fixture.sqlite'))
w=dict(identity='fixture-1',task='fixture',worktree=str(tree),output=str(area/'output'),branch=subprocess.check_output(['git','-C',tree,'branch','--show-current'],text=True).strip())
def reserve(tokens):
    return a.reserve(w,parent=None,project='fixture',cycle='fixture',tokens=tokens,budget=1000,final_reserve=0)
if stage=='reserve':
    bind_project_limit(a.store,'fixture',100,'synthetic fixture only')
    assert reserve(80)
elif stage=='settle':
    assert usage(a.store,'fixture')[0]['active_reservation']==80
    a.settle('fixture-1',37)
else:
    a.settle('fixture-1',37)
    w['identity']='fixture-2'
    try: reserve(64)
    except ValueError as err: assert 'global admission budget exhausted' in str(err)
    else: raise AssertionError('exceeded ceiling')
    assert reserve(63)
print(json.dumps(dict(stage=stage,commit=subprocess.check_output(['git','-C',tree,'rev-parse','HEAD'],text=True).strip(),usage=usage(a.store,'fixture'))))
