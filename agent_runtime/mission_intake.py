"""Host-side durable prompt intake. Deferred requirements never authorize execution."""
import argparse
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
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
    if not milestones or not all(isinstance(x,str) and x.strip() for x in milestones):
        raise ValueError('missing predecessor milestone')
    conditions=json.dumps(sorted(set(milestones)),ensure_ascii=False)
    with store.transaction() as db:
        setup(db)
        row=db.execute('SELECT sha256,state FROM mission_intake_requests WHERE project=? AND request_id=?',
                       (project,request_id)).fetchone()
        if not row or row['sha256']!=digest or row['state'] not in ('RECEIVED','WAITING_DEPENDENCY'):
            raise ValueError('original request missing, changed or already applied')
        cycle=db.execute("""WITH RECURSIVE parents(m) AS (VALUES(?) UNION
              SELECT a.predecessor FROM mission_intake_after a JOIN parents ON a.mission=parents.m
              WHERE a.project=?) SELECT 1 FROM parents WHERE m=?""",(predecessor,project,mission)).fetchone()
        if cycle:
            raise ValueError('cyclic mission dependency')
        binding=(mission,predecessor,conditions,digest)
        db.execute('INSERT OR IGNORE INTO mission_intake_after VALUES(?,?,?,?,?,?)',(project,request_id,*binding))
        stored=db.execute('SELECT mission,predecessor,milestones,request_sha256 FROM mission_intake_after WHERE project=? AND request_id=?',
                          (project,request_id)).fetchone()
        if tuple(stored)!=binding:
            raise ValueError('conflicting interpretation of existing request')
        db.execute("UPDATE mission_intake_requests SET state='WAITING_DEPENDENCY' WHERE project=? AND request_id=?",
                   (project,request_id))
    return dict(project=project,request_id=request_id,mode='AFTER',mission=mission,predecessor=predecessor,
                all_of=json.loads(conditions),state='WAITING_DEPENDENCY')


def status(ledger, project, request_id):
    """Read one receipt without opening the prompt or creating any ledger objects."""
    uri=Path(ledger).resolve(strict=True).as_uri()+'?mode=ro'
    with closing(sqlite3.connect(uri,uri=True)) as db:
        db.execute('BEGIN')
        tables={r[0] for r in db.execute("""SELECT name FROM sqlite_master WHERE name IN
            ('mission_intake_requests','mission_intake_after')""")}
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
        return result


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('ledger',type=Path)
    parser.add_argument('project')
    parser.add_argument('request_id',help='stable delivery ID; retries reuse it')
    parser.add_argument('--source',default='local-cli')
    parser.add_argument('--status',action='store_true',help='read one receipt and dependencies without submission')
    args=parser.parse_args()
    if args.status:
        result=status(args.ledger,args.project,args.request_id)
    else:
        result=receive(Store(args.ledger),args.project,args.request_id,sys.stdin.read(),args.source)
    print(json.dumps(result,ensure_ascii=False))
