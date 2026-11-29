from pathlib import Path
import json
from agent_runtime.documents import atomic_json
import os,signal,sqlite3,time,unittest
from agent_runtime.core import Store
from agent_runtime.research_workers import Admission
from agent_runtime.resource_governor import CONTRACT_FIELDS, authorize, record_contract
from agent_runtime.mission_continuation import Continuations
boot=Path('/proc/sys/kernel/random/boot_id').read_text().strip()
store=Store(Path('/work/ledger'))
runtime=Continuations(store,'demo','reboot')
external=Path('/work/native.sqlite')
class Endpoint:
 def source_stopped(self,source):return True
 def wake_ready(self,contract):return True
 def ensure_session(self,key,*args):
    with sqlite3.connect(external) as db:
        db.execute("PRAGMA synchronous=EXTRA")
        if db.execute("select count(*) from sqlite_master where name='sessions'").fetchone()[0]:
            return db.execute('select session from sessions where intent=?',(key,)).fetchone()[0]
        db.execute('create table sessions(intent text primary key,session text,boot text)')
        db.execute('insert into sessions values(?,?,?)',(key,'fixture-successor',boot))
    atomic_json(Path('/work/submission.json'), dict(intent=key,boot=boot))
    if Path('/work/inject-panic').exists():
        print('COMMIT_BEFORE_CRASH',boot,key,flush=True)
        os.kill(1,signal.SIGUSR1)
        time.sleep(15)
        raise RuntimeError('guest init failed to inject panic')
    raise InterruptedError('injected interruption after external commit')
if not external.exists():
 Admission(store)
 authorize(store,'demo','reboot','goal-driven','test')
 record_contract(store,'demo','reboot',dict.fromkeys(CONTRACT_FIELDS,'test'),expected_revision=0,approval='setup',verify_approval=lambda *args:True)
 key=runtime.prepare('old',dict(basis=[1,0],task='review',worktree='/work',commit='fixture',next_task='grade',wake_condition='exit',nodes=[],completed=[],external_jobs=['fixture'],evidence=[],unresolved=[],target_role='primary'))
 runtime.arm(key,'host')
 try:runtime.advance(key,Endpoint())
 except InterruptedError:print('EXTERNAL_COMMITTED',boot,key)
 else:raise AssertionError()
else:
 with store.transaction() as db:
    [(key,)]=db.execute('select intent from mission_continuations where project=? and mission=? and source=?',('demo','reboot','old')).fetchall()
 assert runtime.advance(key,Endpoint())=='claimed'
 with sqlite3.connect(external) as db:
    rows=db.execute('select intent,session,boot from sessions').fetchall()
 assert len(rows)==1 and rows[0][:2]==(key,'fixture-successor') and rows[0][2]!=boot
 assert json.loads(Path('/work/submission.json').read_bytes())==dict(intent=key,boot=rows[0][2])
 runtime.consume(key,'fixture-successor',{'read':key},lambda *args:True)
 assert runtime.advance(key,None)=='consumed'
 print('RECOVERED',boot,key,'external_rows',len(rows))
 suite=unittest.defaultTestLoader.discover('tests')
 assert unittest.TextTestRunner().run(suite).wasSuccessful()
