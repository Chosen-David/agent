"""Host-adjudicated mission status, independent of task queue and worker lifecycle."""
from contextlib import contextmanager
import json

from .plan_review import sha


TERMINAL = {'ACHIEVED', 'RESEARCH_EXHAUSTED', 'CANCELLED'}
BLOCKED = {'BLOCKED_RESOURCE', 'BLOCKED_AUTHORIZATION'}
REQUIREMENTS = ('original_goal','scope','required_research','constraints','experiment_protocol',
                'baselines','targets','deliverables','acceptance','stop_conditions')


def migrate(db):
    db.execute("""CREATE TABLE IF NOT EXISTS mission_outcomes(
        project TEXT NOT NULL, mission TEXT NOT NULL, revision INTEGER NOT NULL,
        contract_revision INTEGER NOT NULL, graph_revision INTEGER NOT NULL,
        status TEXT NOT NULL, event TEXT NOT NULL, body TEXT NOT NULL,
        PRIMARY KEY(project,mission,revision), UNIQUE(project,mission,event))""")
    if 'verified_digest' not in {r[1] for r in db.execute('PRAGMA table_info(mission_outcomes)')}:
        db.execute('ALTER TABLE mission_outcomes ADD COLUMN verified_digest TEXT')


def obligations(contract):
    result = {}
    for field in REQUIREMENTS:
        value = contract[field]
        items = value if isinstance(value, list) else [value]
        for index, item in enumerate(items):
            result[f'{field}/{index}'] = item
    return result


def current(db, scope, contract_revision):
    # A read-only view can open a historical pre-migration ledger.
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='mission_outcomes'").fetchone():
        row = db.execute("""SELECT revision,contract_revision,status,event FROM mission_outcomes
            WHERE project=? AND mission=? ORDER BY revision DESC LIMIT 1""",scope).fetchone()
        if row:
            revision, version, state, event = row
            if version == contract_revision:
                return dict(revision=revision,status=state,event=event)
            return dict(revision=revision,status='IN_PROGRESS',event=None)
    return dict(revision=0,status='IN_PROGRESS',event=None)


def decision_history(db, scope, *, latest_only=False):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='mission_outcomes'").fetchone():
        return []
    columns={r[1] for r in db.execute('PRAGMA table_info(mission_outcomes)')}
    digest='verified_digest' if 'verified_digest' in columns else 'NULL'
    order = 'DESC LIMIT 1' if latest_only else 'ASC'
    rows=db.execute(f'''SELECT revision,contract_revision,graph_revision,event,status,body,{digest}
                        FROM mission_outcomes WHERE project=? AND mission=? ORDER BY revision {order}''',scope)
    return [dict(revision=r,contract_revision=c,graph_revision=g,event=e,status=s,report=json.loads(b),
                 verified_digest=d) for r,c,g,e,s,b,d in rows]


def dispatch_gate(db, scope, *, bound_revision=None):
    version = db.execute("""SELECT max(revision) FROM mission_contract_versions
                            WHERE project=? AND mission=?""",scope).fetchone()[0]
    if bound_revision is not None and version != bound_revision:
        return 'stale-contract'
    if version is not None:
        status = current(db,scope,version)['status']
        if status != 'IN_PROGRESS':
            return status
    return None


class MissionStartDenied(PermissionError):
    """No native start was sent through this fence."""


@contextmanager
def start_fence(store, project, mission, *, bound_revision=None):
    """Serialize the short native process creation with mission state changes.

    Release immediately after spawn. Never wait for a child, poll an API, or
    open a second transaction on this store while holding the fence.
    """
    with store.transaction() as db:
        gate=dispatch_gate(db,(project,mission),bound_revision=bound_revision)
        if gate:
            raise MissionStartDenied('mission start denied: '+gate)
        yield


def transition(graph, status, *, event, basis, expected_revision, report, verify):
    """Trusted host verifies the exact transition digest and independent evidence.

    verify checks actor provenance, current resource/authorization facts, source
    artifacts and unresolved external obligations. A worker cannot provide it.
    """
    if status not in TERMINAL | BLOCKED | {'IN_PROGRESS'}:
        raise ValueError('unknown mission outcome')
    if not isinstance(event,str) or not event.strip() or not isinstance(report,dict):
        raise ValueError('missing event or report')
    if not isinstance(report.get('reason'),str) or not report['reason'].strip():
        raise ValueError('mission decision requires rationale')
    if not isinstance(basis,(list,tuple)) or len(basis)!=2 or any(type(n) is not int or n<0 for n in basis):
        raise ValueError('invalid state basis')
    if type(expected_revision) is not int or expected_revision < 0:
        raise ValueError('invalid outcome revision')
    body=json.dumps(report,sort_keys=True,allow_nan=False)
    with graph.store.transaction() as db:
        prior=db.execute("""SELECT revision,contract_revision,graph_revision,status,body FROM mission_outcomes
            WHERE project=? AND mission=? AND event=?""",(*graph.scope,event)).fetchone()
        if prior:
            if tuple(prior)!=(expected_revision+1,*basis,status,body):
                raise ValueError('decision identity reused')
            return prior[0]
        snap=graph.read_snapshot(db)
        state=snap['outcome']
        if tuple(basis)!=snap['basis'] or expected_revision!=state['revision']:
            raise ValueError('stale mission decision')
        if state['status'] in TERMINAL:
            raise ValueError('terminal mission requires an authorized contract revision')
        if status=='IN_PROGRESS' and state['status'] not in BLOCKED:
            raise ValueError('only a verified blocked mission can resume')
        if status in {'ACHIEVED','RESEARCH_EXHAUSTED'}:
            items=obligations(snap['contract'])
            coverage=report.get('coverage')
            if not isinstance(coverage,dict) or coverage.keys()!=items.keys():
                raise ValueError('incomplete mission obligation coverage')
            negative=False
            for key, row in coverage.items():
                if not isinstance(row,dict) or not isinstance(row.get('references'),list) or not row['references']:
                    raise ValueError('missing obligation evidence')
                if not all(isinstance(ref,str) and ref.strip() for ref in row['references']):
                    raise ValueError('invalid evidence reference')
                if row.get('finding')=='unsupported' and status=='RESEARCH_EXHAUSTED' and key.split('/')[0] in ('targets','original_goal'):
                    negative=True
                elif row.get('finding')!='satisfied':
                    raise ValueError('unsatisfied mandatory obligation')
            if status=='RESEARCH_EXHAUSTED':
                allowed = snap['contract']['allowed_negative_results']
                options = allowed if isinstance(allowed,list) else [allowed]
                if not negative or not allowed or report.get('negative_basis') not in options:
                    raise ValueError('exhaustion needs an authorized negative finding')
            if not isinstance(report.get('review'),str) or not report['review'].strip():
                raise ValueError('missing independent review')
        if status in BLOCKED and not all(isinstance(report.get(k),str) and report[k].strip()
                                          for k in ('blocker_evidence','wake_condition')):
            raise ValueError('missing blocker evidence or recovery condition')
        binding=dict(project=graph.scope[0],mission=graph.scope[1],event=event,status=status,
                     basis=list(basis),previous_revision=expected_revision,report=report,
                     state_sha256=sha(snap),contract_sha256=sha(snap['contract']),obligations=obligations(snap['contract']))
        digest = sha(binding)
        if verify(binding,digest) is not True:
            raise PermissionError('mission outcome verification failed')
        db.execute('INSERT INTO mission_outcomes VALUES(?,?,?,?,?,?,?,?,?)',
                   (*graph.scope,expected_revision+1,*basis,status,event,body,digest))
        return expected_revision+1
