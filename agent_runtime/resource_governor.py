"""Mission authorizations and accounting over the shared host invocation ledger."""
import hashlib
import json
from pathlib import Path

from . import mission_outcomes
from . import mission_state
from . import mission_continuation
from .token_usage import worker_turn_usage


def migrate(db):
    db.execute("CREATE TABLE IF NOT EXISTS usage_reconciliations(identity TEXT PRIMARY KEY, thread TEXT UNIQUE NOT NULL, digest TEXT NOT NULL, amount INTEGER NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS project_resource_limits(project TEXT PRIMARY KEY, ceiling INTEGER NOT NULL, authorization TEXT NOT NULL)")
    db.execute("""CREATE TABLE IF NOT EXISTS research_missions (
        project TEXT NOT NULL, mission TEXT NOT NULL, mode TEXT NOT NULL,
        authorization TEXT NOT NULL, ceiling INTEGER, PRIMARY KEY(project,mission))""")
    db.execute("""CREATE TABLE IF NOT EXISTS mission_contract_versions (
        project TEXT NOT NULL, mission TEXT NOT NULL, revision INTEGER NOT NULL CHECK(revision>0),
        approval TEXT NOT NULL, body TEXT NOT NULL, PRIMARY KEY(project,mission,revision),
        UNIQUE(project,mission,approval))""")
    mission_state.migrate(db)
    mission_continuation.migrate(db)
    if 'mission' not in {r[1] for r in db.execute('PRAGMA table_info(agent_claims)')}:
        db.execute('ALTER TABLE agent_claims ADD COLUMN mission TEXT')


CONTRACT_FIELDS = frozenset({
    'original_goal', 'scope', 'task_type', 'required_research', 'constraints',
    'experiment_protocol', 'baselines', 'targets', 'allowed_negative_results',
    'acceptance', 'resource_authorization', 'deliverables', 'stop_conditions',
    'human_decisions',
})


def record_contract(store, project, mission, contract, *, expected_revision, approval, verify_approval):
    """Trusted host entry point. Approval identifies the human-authorized change.

    Worker proposals must be reviewed by the host before invoking this operation.
    The same approval can be retried across a lost response or a later amendment.
    """
    if type(expected_revision) is not int or expected_revision < 0:
        raise ValueError('invalid expected revision')
    if not isinstance(approval, str) or not approval.strip():
        raise ValueError('contract requires a host approval reference')
    if not isinstance(contract, dict) or not CONTRACT_FIELDS <= contract.keys():
        raise ValueError('incomplete mission contract')
    for key in CONTRACT_FIELDS:
        value = contract[key]
        if not isinstance(value, (str, list, dict)) or isinstance(value, str) and not value.strip():
            raise ValueError(f'invalid contract field: {key}')
    for key in ('original_goal', 'scope', 'task_type', 'acceptance', 'deliverables', 'stop_conditions'):
        if not contract[key]:
            raise ValueError(f'empty required contract field: {key}')
    body = json.dumps(contract, sort_keys=True, ensure_ascii=False, allow_nan=False)
    # Host supplies this verifier out of band. A worker packet may supply only
    # the receipt identifier, never the verifier or its trust roots.
    digest = hashlib.sha256(body.encode('utf-8')).hexdigest()
    if verify_approval(project, mission, expected_revision, digest, approval) is not True:
        raise PermissionError('no verified approval for this exact mission amendment')
    with store.transaction() as db:
        binding = db.execute('SELECT authorization FROM research_missions WHERE project=? AND mission=?',
                             (project, mission)).fetchone()
        if not binding or binding[0] != contract['resource_authorization']:
            raise ValueError('contract must reference the existing resource authorization')
        prior = db.execute("""SELECT revision,body FROM mission_contract_versions
                              WHERE project=? AND mission=? AND approval=?""",
                           (project, mission, approval)).fetchone()
        if prior:
            if prior[0] == expected_revision + 1 and prior[1] == body:
                return prior[0]
            raise ValueError('approval already consumed')
        latest = db.execute("""SELECT revision,body FROM mission_contract_versions
                               WHERE project=? AND mission=? ORDER BY revision DESC LIMIT 1""",
                            (project, mission)).fetchone()
        if expected_revision != (latest[0] if latest else 0):
            raise ValueError('stale contract revision')
        if latest and json.loads(latest[1])['original_goal'] != contract['original_goal']:
            raise ValueError('retain the original user goal')
        revision = expected_revision + 1
        db.execute('INSERT INTO mission_contract_versions VALUES(?,?,?,?,?)',
                   (project, mission, revision, approval, body))
        return revision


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
    gate=mission_outcomes.dispatch_gate(db,(project,mission))
    if gate is not None:
        raise ValueError('mission admission suspended: '+gate)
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
