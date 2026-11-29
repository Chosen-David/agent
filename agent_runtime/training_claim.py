"""Durable single-flight launch for an explicitly bound training request."""
from contextlib import nullcontext
import argparse
import importlib.util
import json
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys
import time
import uuid

from .experiment_catalog import ExperimentCatalog, fingerprint
from .result_store import ResultStore, _context
from .training_artifacts import plan


def execute(database, request, command, *, adapter=None):
    if not command or not isinstance(request, dict):
        raise ValueError('bound request and command required')
    for field in ('family', 'trajectory', 'purpose', 'goal', 'mode'):
        if not isinstance(request.get(field), str) or not request[field].strip():
            raise ValueError('missing request field ' + field)
    # The trusted launcher chooses the ledger and scope; payloads cannot name
    # files or executable policy adapters to authorize their own launch.
    resolve = getattr(adapter,'training_mission',None)
    binding = resolve(request) if callable(resolve) else None
    if 'mission_binding' in request and binding is None:
        raise PermissionError('mission-bound training requires a host binding')
    if binding is not None:
        from .mission_outcomes import start_fence
        store,project,mission,revision = binding
        if type(revision) is not int or revision < 1:
            raise ValueError('host must pin a contract revision')
        if request.get('mission_binding',dict(project=project,mission=mission,revision=revision)) != dict(
                project=project,mission=mission,revision=revision):
            raise PermissionError('training request differs from host mission')
        with start_fence(store,project,mission,bound_revision=revision):
            pass
    mode = request['mode']
    if mode not in ('NEW_TRAIN','RESUME','RERUN_REPLICATE','RERUN_REPLACE','DIAGNOSTIC_ONLY'):
        raise ValueError('unsupported launch mode')
    if mode.startswith('RERUN') and not all(request.get(k) for k in ('reason','prior_run','request_id')):
        raise ValueError('explicit rerun needs reason, prior run and stable request ID')
    context = request.get('scientific_context')
    _context(context)
    if not context or not isinstance(request.get('evidence_gap'), str) or not request['evidence_gap'].strip():
        raise ValueError('scientific conditions and an explicit evidence gap required')
    review_spec=request.get('review_handoff')
    if request.get('requires_independent_review') and not review_spec:
        raise ValueError('training requires a bound research review handoff before launch')
    if review_spec:
        from .research_handoff import ResearchHandoff
        ledger=ResearchHandoff(database)
        try:
            ledger.validate(review_spec)
            ledger.preflight(review_spec['pool'])
        finally:
            ledger.db.close()
    catalog = ExperimentCatalog(database)
    try:
        hits = catalog.find(context, verifier=getattr(adapter, 'verify', None))
        rerun = mode.startswith('RERUN')
        if hits and not rerun:
            action = 'REUSE_RESULT' if any(h['decision']=='reuse' for h in hits) else 'review_historical_result'
            decision = dict(action=action, hits=hits, purpose=request['purpose'])
            with catalog.db:
                catalog.db.execute("""CREATE TABLE IF NOT EXISTS training_decisions
                    (sequence INTEGER PRIMARY KEY, at REAL, context TEXT, decision TEXT)""")
                catalog.db.execute('INSERT INTO training_decisions(at,context,decision) VALUES(?,?,?)',
                                   (time.time(),fingerprint(context),json.dumps(decision)))
            print(json.dumps(decision),flush=True)
            return 75
        has_assets = catalog.db.execute("""SELECT 1 FROM sqlite_master
            WHERE type='table' AND name='checkpoint_assets'""").fetchone()
        candidates = []
        if has_assets and not rerun:
            candidates = [row[0] for row in catalog.db.execute("""SELECT artifact FROM checkpoint_assets
                WHERE trajectory=? AND family=? AND level='L3' ORDER BY step DESC""",
                (request['trajectory'],request['family']))]
        if candidates or mode=='RESUME':
            if adapter is None or not request.get('producer_project') or not candidates:
                print(json.dumps(dict(action='verify_recovery', candidates=candidates)), flush=True)
                return 75
            recovery = ResultStore(request['producer_project']).longest_recovery(candidates,
                trajectory_id=request['trajectory'],family_sha256=request['family'],
                target_step=request['target_step'],byte_limit=request['hash_budget'],provider=adapter)
            if recovery['action']!='resume':
                print(json.dumps(recovery), flush=True)
                return 75
            command = adapter.resume_command(command,recovery)
            if not isinstance(command,list) or not command or not all(isinstance(v,str) for v in command):
                raise ValueError('trusted adapter must bind the checked restore point to argv')
            request = dict(request, bound_recovery=recovery)
    finally:
        catalog.db.close()
    identity = dict(scientific_fingerprint=fingerprint(context), trajectory=request['trajectory'], goal=request['goal'])
    if request.get('benchmark_protocol') is not None:
        protocol = request['benchmark_protocol']
        if protocol != 'trainer-performance/v1' or mode == 'RESUME':
            raise ValueError('unsupported benchmark protocol or launch mode')
        _context(context, complete=True)
        execution = context['execution']
        for field in ('steps', 'warmup', 'world_size'):
            if type(execution.get(field)) is not int:
                raise ValueError('benchmark requires integer ' + field)
        if not 0 <= execution['warmup'] < execution['steps'] or execution['world_size'] < 1:
            raise ValueError('invalid benchmark window or world size')
        if execution.get('profiler') is not False or execution.get('checkpoint_writes') != 0:
            raise ValueError('formal benchmark requires profiling and checkpoint writes disabled')
        # Display aliases for one measurement must compete for the same claim.
        identity = dict(benchmark_protocol=protocol, scientific_fingerprint=fingerprint(context))
    if mode.startswith('RERUN'):
        identity.update(request_id=request['request_id'])
    key = fingerprint(identity)
    owner = uuid.uuid4().hex
    request = dict(request, run_id=request.get('run_id') or owner)
    db = sqlite3.connect(database, timeout=30)
    try:
        db.execute("""CREATE TABLE IF NOT EXISTS training_claims
        (claim TEXT PRIMARY KEY, owner TEXT, host TEXT, pid INTEGER, child INTEGER,
         heartbeat REAL, status TEXT, request TEXT, rc INTEGER)""")
        db.execute("""CREATE TABLE IF NOT EXISTS training_reservations
            (claim TEXT PRIMARY KEY, device TEXT, bytes INTEGER, pressure TEXT, released INTEGER)""")
        db.execute("""CREATE TABLE IF NOT EXISTS training_attempt_history
            (sequence INTEGER PRIMARY KEY, claim TEXT, previous TEXT, replaced_at REAL)""")
        with db:
            db.execute('BEGIN IMMEDIATE')
            changed = db.execute("INSERT OR IGNORE INTO training_claims VALUES(?,?,?,?,?,?,?,?,?)",
                (key,owner,socket.gethostname(),os.getpid(),None,time.time(),'claimed',
                 json.dumps(request,sort_keys=True),None)).rowcount
            if not changed and 'bound_recovery' in request:
                db.row_factory=sqlite3.Row
                prior=dict(db.execute('SELECT * FROM training_claims WHERE claim=?',(key,)).fetchone())
                db.row_factory=None
                stopped=getattr(adapter,'previous_launch_stopped',None)
                if (prior['status'] in ('failed','launch-failed','running','claimed') and
                        callable(stopped) and stopped(prior) is True):
                    db.execute('INSERT INTO training_attempt_history(claim,previous,replaced_at) VALUES(?,?,?)',
                               (key,json.dumps(prior,sort_keys=True),time.time()))
                    db.execute('DELETE FROM training_reservations WHERE claim=?',(key,))
                    db.execute('UPDATE training_claims SET owner=?,host=?,pid=?,child=NULL,heartbeat=?,status=?,request=?,rc=NULL WHERE claim=?',
                               (owner,socket.gethostname(),os.getpid(),time.time(),'claimed',json.dumps(request,sort_keys=True),key))
                    changed=1
            if changed and request.get('artifact_plan'):
                supplied = json.loads(Path(request['artifact_plan']).read_text())
                common = dict(output=supplied['physical_output'],run_id=supplied['run_id'],
                    policy=supplied['policy'],steps=supplied['steps'],interval=supplied['interval'],
                    checkpoint_bytes=supplied['checkpoint_bytes'],extra_bytes=supplied['extra_bytes'],
                    reserve_bytes=supplied['reserve_bytes'],quota_free_bytes=supplied.get('quota_free_bytes'),
                    staging_bytes=supplied.get('staging_bytes',0),watermarks=supplied.get('watermarks',(70,80,90,95)),
                    essential=supplied.get('essential',False))
                device = str(plan(**common)['disk_device'])
                reserved = db.execute('SELECT COALESCE(SUM(bytes),0) FROM training_reservations WHERE device=? AND released=0',
                                      (device,)).fetchone()[0]
                last = db.execute('SELECT pressure FROM training_reservations WHERE device=? ORDER BY rowid DESC LIMIT 1',
                                  (device,)).fetchone()
                budget = plan(**common,committed_bytes=reserved+supplied.get('committed_bytes',0),
                              previous_pressure=last[0] if last else None)
                if not budget['fits']:
                    raise ValueError('insufficient launch budget: '+json.dumps(budget))
                db.execute('INSERT INTO training_reservations VALUES(?,?,?,?,0)',
                           (key,device,budget['estimated_bytes'],budget['pressure']))
                print(json.dumps(dict(reservation=budget,claim=key)),flush=True)
        if not changed:
            row = db.execute('SELECT status,host,pid,child FROM training_claims WHERE claim=?',(key,)).fetchone()
            print(json.dumps(dict(claim=key, existing=row, action='inspect_existing')),flush=True)
            return 75
        print(json.dumps(dict(claim=key,owner=owner,request=request)),flush=True)
        try:
            if request.get('artifact_plan') and budget['policy']=='profile':
                options=[]
                if request.get('input_artifact'):
                    options.extend(['--input',request['input_artifact']])
                if request.get('measure_checkpoint_io'):
                    options.append('--io')
                profile_dir=Path(budget['physical_output']) / ('profile-'+key)
                command=[sys.executable,'-m','agent_runtime.profile_checkpoint',*options,
                         str(database),str(profile_dir),'--',*command]
            fence = start_fence(store,project,mission,bound_revision=revision) if binding is not None else nullcontext()
            with fence:
                child = subprocess.Popen(command)
        except OSError:
            with db:
                db.execute("UPDATE training_claims SET status='launch-failed' WHERE claim=? AND owner=?",(key,owner))
                db.execute("UPDATE training_reservations SET released=1 WHERE claim=? AND EXISTS(SELECT 1 FROM training_claims WHERE claim=? AND owner=?)",(key,key,owner))
            raise
        while True:
            with db:
                db.execute("UPDATE training_claims SET child=?,heartbeat=?,status='running' WHERE claim=? AND owner=?",
                           (child.pid,time.time(),key,owner))
            try:
                rc = child.wait(timeout=30)
                break
            except subprocess.TimeoutExpired:
                continue
        with db:
            # Fence every effect of completion under the same owner and transaction.
            db.execute('BEGIN IMMEDIATE')
            updated = db.execute("UPDATE training_claims SET heartbeat=?,status=?,rc=? WHERE claim=? AND owner=?",
                                 (time.time(),'awaiting-validation' if rc==0 else 'failed',rc,key,owner))
            if updated.rowcount != 1:
                raise ValueError('training ownership changed before exit settlement')
            if rc==0 and review_spec:
                ResearchHandoff.insert(db,review_spec,time.time())
            db.execute("UPDATE training_reservations SET released=1 WHERE claim=? AND EXISTS(SELECT 1 FROM training_claims WHERE claim=? AND owner=?)",(key,key,owner))
        return rc if rc>=0 else 128-rc
    finally:
        db.close()


def deliver_training_exit(database, claim, owner, *, on_success, on_failure):
    """Deliver a reconciled terminal attempt to a host-bound Engine run.

    Polling an active attempt performs no model calls. Engine.tick persists the
    event key and owns permission, claim, replay and external-effect checks.
    Success here means process completion; downstream evidence gates still apply.
    """
    uri = Path(database).resolve(strict=True).as_uri() + '?mode=ro'
    db = sqlite3.connect(uri, uri=True, timeout=30)
    try:
        row = db.execute('SELECT owner,status,rc FROM training_claims WHERE claim=?',
                         (claim,)).fetchone()
    finally:
        db.close()
    if row is None or row[0] != owner:
        raise ValueError('training attempt missing or superseded')
    _, status, rc = row
    if rc is None and status in ('running', 'claimed'):
        return None
    if status == 'awaiting-validation' and rc == 0:
        engine, run_id = on_success
    elif (status == 'failed' and type(rc) is int and rc != 0) or (status == 'launch-failed' and rc is None):
        engine, run_id = on_failure
    else:
        raise ValueError('ambiguous training exit requires reconciliation')
    return engine.tick(run_id, 'training-exit:' + fingerprint([claim, owner, status, rc]))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--adapter', help='trusted host verifier and native restore adapter')
    parser.add_argument('database')
    parser.add_argument('request',type=Path)
    parser.add_argument('command',nargs=argparse.REMAINDER)
    args=parser.parse_args()
    command=args.command[1:] if args.command[:1]==['--'] else args.command
    adapter = None
    if args.adapter:
        spec = importlib.util.spec_from_file_location('trusted_training_adapter',args.adapter)
        if spec is None or spec.loader is None:
            raise ValueError('invalid host adapter')
        adapter = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(adapter)
    return execute(args.database,json.loads(args.request.read_text()),command,adapter=adapter)


if __name__=='__main__':
    raise SystemExit(main())
