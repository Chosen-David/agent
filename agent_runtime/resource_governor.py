"""Mission authorizations and accounting over the shared host invocation ledger."""
import hashlib
import json
from pathlib import Path

from .token_usage import worker_turn_usage


def migrate(db):
    db.execute("CREATE TABLE IF NOT EXISTS usage_reconciliations(identity TEXT PRIMARY KEY, thread TEXT UNIQUE NOT NULL, digest TEXT NOT NULL, amount INTEGER NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS project_resource_limits(project TEXT PRIMARY KEY, ceiling INTEGER NOT NULL, authorization TEXT NOT NULL)")
    db.execute("""CREATE TABLE IF NOT EXISTS research_missions (
        project TEXT NOT NULL, mission TEXT NOT NULL, mode TEXT NOT NULL,
        authorization TEXT NOT NULL, ceiling INTEGER, PRIMARY KEY(project,mission))""")
    if 'mission' not in {r[1] for r in db.execute('PRAGMA table_info(agent_claims)')}:
        db.execute('ALTER TABLE agent_claims ADD COLUMN mission TEXT')


def authorize(store, project, mission, mode, authorization, ceiling=None):
    if not all(isinstance(s,str) and s.strip() for s in (project,mission,authorization)):
        raise ValueError('mission needs project, identity and explicit host authorization')
    if mode not in ('strict','adaptive','goal-driven') or (ceiling is None and mode!='goal-driven'):
        raise ValueError('bounded mission requires a ceiling')
    if ceiling is not None and (type(ceiling)!=int or ceiling<0):
        raise ValueError('invalid mission ceiling')
    with store.transaction() as db:
        db.execute('INSERT OR IGNORE INTO research_missions VALUES(?,?,?,?,?)',
                   (project,mission,mode,authorization,ceiling))
        row=db.execute('SELECT mode,authorization,ceiling FROM research_missions WHERE project=? AND mission=?',(project,mission)).fetchone()
        if tuple(row)!=(mode,authorization,ceiling):
            raise ValueError('mission authorization already bound')


def check(db, project, mission, tokens, reserve):
    row=db.execute('SELECT mode,ceiling FROM research_missions WHERE project=? AND mission=?',(project,mission)).fetchone()
    if not row:
        raise ValueError('missing mission authorization')
    if row[1] is not None:
        used=db.execute('SELECT coalesce(sum(coalesce(used,reserved)),0) FROM agent_claims WHERE project=? AND mission=?',(project,mission)).fetchone()[0]
        if used+tokens+reserve>row[1]:
            raise ValueError('mission admission budget exhausted')


def usage(store, project):
    with store.transaction() as db:
        return [dict(row) for row in db.execute("""SELECT identity, parent, mission, cycle, released,
            CASE WHEN used IS NOT NULL THEN 'settled' WHEN released=1 THEN 'uncertain'
                 WHEN process_record IS NULL THEN 'reserved' ELSE 'running' END AS phase,
            used AS measured, CASE WHEN released=0 THEN reserved ELSE 0 END AS active_reservation,
            CASE WHEN released=1 AND used IS NULL THEN reserved ELSE 0 END AS uncertain_estimate
            FROM agent_claims WHERE project=? ORDER BY rowid""",(project,))]


def bind_project_limit(store, project, limit, authorization):
    if type(limit) is not int or limit<0 or not authorization.strip():
        raise ValueError('an explicit limit and authorization are required')
    with store.transaction() as db:
        db.execute('INSERT OR IGNORE INTO project_resource_limits VALUES(?,?,?)',(project,limit,authorization))
        if tuple(db.execute('SELECT ceiling,authorization FROM project_resource_limits WHERE project=?',(project,)).fetchone())!=(limit,authorization):
            raise ValueError('existing global limit requires explicit migration')


def enforce_project(db, project, committed, requested):
    row=db.execute('SELECT ceiling FROM project_resource_limits WHERE project=?',(project,)).fetchone()
    if row and committed+requested>row[0]:
        raise ValueError('authorized global admission budget exhausted')

def reconcile_usage(store, identity):
    """Late accounting for a released worker with an original host-bound event stream."""
    with store.transaction() as db:
        row=db.execute('SELECT released,process_record,binding,used FROM agent_claims WHERE identity=?',(identity,)).fetchone()
        if not row or not row['released'] or not row['process_record']:
            raise ValueError('released invocation with process evidence required')
        process=json.loads(row['process_record'])
        bound=Path(json.loads(row['binding'])['output'])/'codex-events.jsonl'
        if process.get('returncode')!=0 or process.get('event_path')!=str(bound) or bound.is_symlink():
            raise ValueError('successful bound executor and original stdout required')
        raw=bound.read_bytes()
        counters=worker_turn_usage(raw.decode().splitlines())
        receipt=(identity,counters['thread_id'],hashlib.sha256(raw).hexdigest(),counters['total_tokens'])
        if row['used'] not in (None,receipt[-1]):
            raise ValueError('existing usage conflicts with terminal evidence')
        db.execute('INSERT OR IGNORE INTO usage_reconciliations VALUES(?,?,?,?)',receipt)
        prior=db.execute('SELECT * FROM usage_reconciliations WHERE identity=?',(identity,)).fetchone()
        if not prior or tuple(prior)!=receipt:
            raise ValueError('conflicting invocation or event evidence')
        db.execute('UPDATE agent_claims SET used=? WHERE identity=?',(receipt[-1],identity))
        return counters
