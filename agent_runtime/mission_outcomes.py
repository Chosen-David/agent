"""Host-adjudicated mission status, independent of task queue and worker lifecycle."""
import json

from .plan_review import sha


TERMINAL = {'ACHIEVED', 'RESEARCH_EXHAUSTED', 'CANCELLED'}
BLOCKED = {'BLOCKED_RESOURCE', 'BLOCKED_AUTHORIZATION'}
REQUIREMENTS = ('original_goal', 'required_research', 'targets', 'deliverables', 'acceptance', 'stop_conditions')


def migrate(db):
    db.execute("""CREATE TABLE IF NOT EXISTS mission_outcomes(
        project TEXT NOT NULL, mission TEXT NOT NULL, revision INTEGER NOT NULL,
        contract_revision INTEGER NOT NULL, graph_revision INTEGER NOT NULL,
        status TEXT NOT NULL, event TEXT NOT NULL, body TEXT NOT NULL,
        PRIMARY KEY(project,mission,revision), UNIQUE(project,mission,event))""")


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
            if status=='RESEARCH_EXHAUSTED' and (not negative or not snap['contract']['allowed_negative_results']):
                raise ValueError('exhaustion needs an authorized negative finding')
            if not isinstance(report.get('review'),str) or not report['review'].strip():
                raise ValueError('missing independent review')
        if status in BLOCKED and not all(isinstance(report.get(k),str) and report[k].strip()
                                          for k in ('blocker_evidence','wake_condition')):
            raise ValueError('missing blocker evidence or recovery condition')
        binding=dict(project=graph.scope[0],mission=graph.scope[1],event=event,status=status,
                     basis=list(basis),previous_revision=expected_revision,report=report)
        if verify(binding,sha(binding)) is not True:
            raise PermissionError('mission outcome verification failed')
        db.execute('INSERT INTO mission_outcomes VALUES(?,?,?,?,?,?,?,?)',
                   (*graph.scope,expected_revision+1,*basis,status,event,body))
        return expected_revision+1
