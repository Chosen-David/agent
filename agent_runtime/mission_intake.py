"""Host-side durable prompt intake. Deferred requirements never authorize execution."""
import argparse
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sqlite3
import sys

from .core import Store


def setup(db):
    db.execute("""CREATE TABLE IF NOT EXISTS mission_intake_requests(
        project TEXT NOT NULL,request_id TEXT NOT NULL,source TEXT NOT NULL,submitted_at TEXT NOT NULL,
        prompt TEXT NOT NULL,sha256 TEXT NOT NULL,state TEXT NOT NULL,PRIMARY KEY(project,request_id))""")
    db.execute("""CREATE TABLE IF NOT EXISTS mission_intake_after(
        project TEXT NOT NULL,request_id TEXT NOT NULL,mission TEXT NOT NULL,
        predecessor TEXT NOT NULL,milestones TEXT NOT NULL,request_sha256 TEXT NOT NULL,
        PRIMARY KEY(project,request_id))""")


def receive(store, project, request_id, prompt, source):
    if not all(isinstance(x,str) and x.strip() for x in (project,request_id,prompt,source)):
        raise ValueError('missing project, delivery ID, original prompt or host source')
    digest = hashlib.sha256(prompt.encode()).hexdigest()
    with store.transaction() as db:
        setup(db)
        db.execute('INSERT OR IGNORE INTO mission_intake_requests VALUES(?,?,?,?,?,?,?)',
                   (project,request_id,source,datetime.now(timezone.utc).isoformat(),prompt,digest,'RECEIVED'))
        prior = db.execute('SELECT sha256,source,state FROM mission_intake_requests WHERE project=? AND request_id=?',
                           (project,request_id)).fetchone()
        if (prior['sha256'],prior['source']) != (digest,source):
            raise ValueError('delivery identity already bound to another request')
        return dict(project=project,request_id=request_id,state=prior['state'],sha256=digest)


def defer_after(store, project, request_id, digest, mission, predecessor, milestones):
    """Trusted host interpretation of one request; all named milestones are required."""
    if not all(isinstance(x,str) and x.strip() for x in (mission,predecessor)) or mission==predecessor:
        raise ValueError('distinct mission and predecessor required')
    if isinstance(milestones,(str,bytes)) or not milestones or not all(isinstance(x,str) and x.strip() for x in milestones):
        raise ValueError('missing predecessor milestone')
    conditions=json.dumps(sorted(set(milestones)),ensure_ascii=False)
    with store.transaction() as db:
        setup(db)
        row=db.execute('SELECT sha256,state FROM mission_intake_requests WHERE project=? AND request_id=?',
                       (project,request_id)).fetchone()
        if not row or row['sha256']!=digest:
            raise ValueError('original request missing or changed')
        binding=(mission,predecessor,conditions,digest)
        stored=db.execute('SELECT mission,predecessor,milestones,request_sha256 FROM mission_intake_after WHERE project=? AND request_id=?',
                          (project,request_id)).fetchone()
        if stored:
            if tuple(stored)!=binding:
                raise ValueError('conflicting interpretation of existing request')
        else:
            if row['state']!='RECEIVED':
                raise ValueError('request no longer eligible for a new dependency')
            cycle=db.execute("""WITH RECURSIVE parents(m) AS (VALUES(?) UNION
                  SELECT a.predecessor FROM mission_intake_after a JOIN parents ON a.mission=parents.m
                  WHERE a.project=?) SELECT 1 FROM parents WHERE m=?""",(predecessor,project,mission)).fetchone()
            if cycle:
                raise ValueError('cyclic mission dependency')
            db.execute('INSERT INTO mission_intake_after VALUES(?,?,?,?,?,?)',(project,request_id,*binding))
            db.execute("UPDATE mission_intake_requests SET state='WAITING_DEPENDENCY' WHERE project=? AND request_id=?",
                       (project,request_id))
    if stored and row['state']!='WAITING_DEPENDENCY':
        return status(store.path,project,request_id)
    return dict(project=project,request_id=request_id,mode='AFTER',mission=mission,predecessor=predecessor,
                all_of=json.loads(conditions),state='WAITING_DEPENDENCY')


def current_acceptance(db, scope):
    from .mission_outcomes import current, decision_history
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='mission_contract_versions'").fetchone():
        return None
    revision = db.execute('SELECT max(revision) FROM mission_contract_versions WHERE project=? AND mission=?',
                          scope).fetchone()[0]
    if revision is None or current(db,scope,revision)['status'] != 'ACHIEVED':
        return None
    return decision_history(db,scope,latest_only=True)[0]


def status(ledger, project, request_id):
    """Read one receipt without opening the prompt or creating any ledger objects."""
    uri=Path(ledger).resolve(strict=True).as_uri()+'?mode=ro'
    with closing(sqlite3.connect(uri,uri=True)) as db:
        db.execute('BEGIN')
        tables={r[0] for r in db.execute("""SELECT name FROM sqlite_master WHERE name IN
            ('mission_intake_requests','mission_intake_after','mission_release_dispatch','mission_contract_versions')""")}
        row=None
        if 'mission_intake_requests' in tables:
            row=db.execute("""SELECT state,sha256,submitted_at FROM mission_intake_requests
                WHERE project=? AND request_id=?""",(project,request_id)).fetchone()
        if row is None:
            raise KeyError('unknown project request')
        result=dict(project=project,request_id=request_id,state=row[0],sha256=row[1],submitted_at=row[2])
        if 'mission_intake_after' in tables:
            binding=db.execute("""SELECT mission,predecessor,milestones,request_sha256 FROM mission_intake_after
                WHERE project=? AND request_id=?""",(project,request_id)).fetchone()
            if binding:
                if binding[3]!=row[1]:
                    raise ValueError('dependency binding has a different request digest')
                result.update(mode='AFTER',mission=binding[0],predecessor=binding[1],all_of=json.loads(binding[2]))
                if 'mission_contract_versions' in tables:
                    from .mission_outcomes import current
                    scope = project,binding[1]
                    revision = db.execute('SELECT max(revision) FROM mission_contract_versions '
                                          'WHERE project=? AND mission=?',scope).fetchone()[0]
                    if revision is not None:
                        result['predecessor_contract_revision'] = revision
                        result['predecessor_status'] = current(db,scope,revision)['status']
        if result['state'] == 'READY':
            dispatch = None
            if 'mission_release_dispatch' in tables:
                dispatch = db.execute("""SELECT request_sha256,acceptance_digest,commit_sha
                    FROM mission_release_dispatch WHERE project=? AND request_id=?""",
                    (project,request_id)).fetchone()
            accepted = current_acceptance(db,(project,result['predecessor'])) if result.get('predecessor') else None
            if not (dispatch and accepted and dispatch[0]==result['sha256'] and
                    dispatch[1]==accepted['verified_digest'] and
                    dispatch[2]==accepted['report'].get('release',{}).get('commit')):
                result.update(recorded_state='READY',state='WAITING_DEPENDENCY',
                              waiting_for='current_acceptance')
                if dispatch and 'mission_contract_versions' in tables and db.execute(
                        "SELECT 1 FROM mission_contract_versions WHERE project=? AND mission=?",
                        (project,result['mission'])).fetchone():
                    result['waiting_for'] = 'successor_contract_reconciliation'
        return result


def release_readiness(ledger, project, request_id, checkout, remote, ref, *, enqueue=False):
    """Check the accepted project's exact release ref without starting its successor."""
    request = status(ledger,project,request_id)
    required = {'acceptance_passed','accepted_revision_remote_push_verified'}
    if request.get('mode') != 'AFTER' or set(request['all_of']) != required:
        raise ValueError('request does not specify the accepted release milestones')
    result = dict(request,release_ready=False)
    if request.get('waiting_for') == 'successor_contract_reconciliation':
        return result
    scope = project,request['predecessor']
    def acceptance():
        with closing(sqlite3.connect(Path(ledger).resolve(strict=True).as_uri()+'?mode=ro',uri=True)) as db:
            db.execute('BEGIN')
            return current_acceptance(db,scope)
    accepted = acceptance()
    if not accepted or not accepted['verified_digest']:
        return dict(result,waiting_for='acceptance_passed')
    release = accepted['report'].get('release',{})
    if (not isinstance(release,dict) or release.get('ref') != ref or release.get('remote') != remote
            or not re.fullmatch(r'[0-9a-f]{40}|[0-9a-f]{64}',str(release.get('commit','')))
            or not ref.startswith('refs/heads/')):
        return dict(result,waiting_for='accepted_release_binding')
    output = subprocess.check_output(['git','-C',str(checkout),'ls-remote','--refs','--',remote,ref],
                                     text=True,timeout=45)
    if output.splitlines() != [release['commit']+'\t'+ref]:
        return dict(result,waiting_for='accepted_revision_remote_push_verified')
    if enqueue:
        with Store(ledger).transaction() as db:
            if current_acceptance(db,scope) != accepted:
                return dict(result,waiting_for='current_acceptance')
            db.execute("""CREATE TABLE IF NOT EXISTS mission_release_dispatch(
                project TEXT,request_id TEXT,request_sha256 TEXT NOT NULL,
                acceptance_digest TEXT NOT NULL,commit_sha TEXT NOT NULL,
                PRIMARY KEY(project,request_id))""")
            binding = (project,request_id,request['sha256'],accepted['verified_digest'],release['commit'])
            db.execute("INSERT OR IGNORE INTO mission_release_dispatch VALUES(?,?,?,?,?)",binding)
            saved = db.execute("SELECT * FROM mission_release_dispatch WHERE project=? AND request_id=?",
                               binding[:2]).fetchone()
            if tuple(saved) != binding:
                from .mission_outcomes import decision_history
                old = next((entry for entry in decision_history(db,scope) if entry['status']=='ACHIEVED'
                            and entry['verified_digest']==saved[3]
                            and entry['report'].get('release',{}).get('commit')==saved[4]
                            and entry['contract_revision']<accepted['contract_revision']),None)
                started = db.execute("SELECT 1 FROM mission_contract_versions WHERE project=? AND mission=?",
                                     (project,request['mission'])).fetchone()
                if started:
                    return dict(result,waiting_for='successor_contract_reconciliation')
                if saved[2]!=binding[2] or old is None:
                    raise ValueError('existing dispatch requires acceptance reconciliation')
                db.execute("""CREATE TABLE IF NOT EXISTS mission_release_supersessions(
                    project TEXT,request_id TEXT,request_sha256 TEXT,acceptance_digest TEXT,commit_sha TEXT,
                    replaced_by TEXT NOT NULL, PRIMARY KEY(project,request_id,acceptance_digest))""")
                db.execute("INSERT INTO mission_release_supersessions VALUES(?,?,?,?,?,?)",
                           (*tuple(saved),accepted['verified_digest']))
                db.execute("""UPDATE mission_release_dispatch SET acceptance_digest=?,commit_sha=?
                    WHERE project=? AND request_id=?""",(*binding[3:],project,request_id))
            updated = db.execute("""UPDATE mission_intake_requests SET state='READY'
                WHERE project=? AND request_id=? AND sha256=? AND state IN ('WAITING_DEPENDENCY','READY')""",
                binding[:3])
            if updated.rowcount != 1:
                raise ValueError('request no longer eligible for release dispatch')
            result.pop('recorded_state',None)
            result.pop('waiting_for',None)
            result['state'] = 'READY'
    elif acceptance() != accepted:
        return dict(result,waiting_for='current_acceptance')
    return dict(result,release_ready=True,accepted_commit=release['commit'],
                acceptance_digest=accepted['verified_digest'])


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('ledger',type=Path)
    parser.add_argument('project')
    parser.add_argument('request_id',help='stable delivery ID; retries reuse it')
    parser.add_argument('--source',default='local-cli')
    parser.add_argument('--status',action='store_true',help='read one receipt and dependencies without submission')
    parser.add_argument('--check-release',nargs=3,metavar=('CHECKOUT','REMOTE','REF'),
                        help='inspect acceptance and remote release evidence without consuming the request')
    parser.add_argument('--enqueue',action='store_true',help='persist a ready dispatch if release evidence matches')
    args=parser.parse_args()
    if args.enqueue and not args.check_release:
        parser.error('--enqueue requires --check-release')
    if args.check_release:
        result=release_readiness(args.ledger,args.project,args.request_id,*args.check_release,enqueue=args.enqueue)
    elif args.status:
        result=status(args.ledger,args.project,args.request_id)
    else:
        result=receive(Store(args.ledger),args.project,args.request_id,sys.stdin.read(),args.source)
    print(json.dumps(result,ensure_ascii=False))
