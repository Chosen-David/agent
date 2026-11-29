"""Host-owned continuation outbox. Native launch adapters must reconcile by key."""
import hashlib
import json

from .mission_outcomes import dispatch_gate
from .mission_state import MissionGraph


def migrate(db):
    db.execute("""CREATE TABLE IF NOT EXISTS mission_continuations(
        project TEXT NOT NULL, mission TEXT NOT NULL, source TEXT NOT NULL,
        intent TEXT NOT NULL UNIQUE, contract TEXT NOT NULL,
        state TEXT NOT NULL CHECK(state IN ('prepared','armed','dispatching','claimed','consumed')),
        supervisor TEXT, session TEXT UNIQUE, receipt TEXT,
        PRIMARY KEY(project,mission,source))""")
    db.execute("""CREATE TABLE IF NOT EXISTS mission_continuation_incidents(
        intent TEXT NOT NULL, stage TEXT NOT NULL, detail TEXT NOT NULL,
        at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY(intent,stage,detail))""")


def _json(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)


def _text(value):
    return isinstance(value, str) and bool(value.strip())


class Continuations:
    def __init__(self, store, project, mission):
        self.graph = MissionGraph(store, project, mission)
        self.store = store

    def prepare(self, source, contract):
        """Persist one immutable handoff per host-authenticated departing session."""
        if not _text(source) or contract.get('target_role') not in ('primary', 'executor', 'critic'):
            raise ValueError('invalid session or successor role')
        for key in ('task', 'worktree', 'commit', 'next_task', 'wake_condition'):
            if not _text(contract.get(key)):
                raise ValueError('missing continuation field '+key)
        for key in ('nodes', 'completed', 'external_jobs', 'evidence', 'unresolved'):
            if not isinstance(contract.get(key), list) or not all(_text(item) for item in contract[key]):
                raise ValueError('invalid continuation field '+key)
        project, mission = self.graph.scope
        body = _json(contract)
        intent = hashlib.sha256(_json([project, mission, source, body]).encode()).hexdigest()
        with self.store.transaction() as db:
            prior = db.execute("""SELECT intent FROM mission_continuations
                WHERE project=? AND mission=? AND source=?""", (project, mission, source)).fetchone()
            if prior:
                if prior[0] != intent:
                    raise ValueError('source already bound to a different continuation')
                return intent
            snapshot = self.graph.read_snapshot(db)
            if contract.get('basis') != list(snapshot['basis']):
                raise ValueError('stale continuation basis')
            if not set(contract['nodes']) <= {n['id'] for n in snapshot['nodes']}:
                raise ValueError('unknown research node')
            db.execute("""INSERT INTO mission_continuations(project,mission,source,intent,contract,state)
                VALUES(?,?,?,?,?,'prepared')""", (project, mission, source, intent, body))
        return intent

    def _row(self, db, intent):
        row = db.execute("""SELECT * FROM mission_continuations WHERE project=? AND mission=?
                            AND intent=?""", (*self.graph.scope, intent)).fetchone()
        if row is None:
            raise KeyError(intent)
        return row

    def record_incident(self, intent, supervisor, *, reason, recovery, evidence):
        if not all(_text(item) for item in (supervisor, reason, recovery, evidence)):
            raise ValueError('incident needs supervisor, reason, evidence and recovery condition')
        with self.store.transaction() as db:
            row = self._row(db, intent)
            if row['supervisor'] != supervisor or row['state'] not in ('armed','dispatching','claimed'):
                raise ValueError('incident requires an active owned continuation')
            detail = _json(dict(reason=reason, recovery=recovery, evidence=evidence))
            db.execute('INSERT OR IGNORE INTO mission_continuation_incidents(intent,stage,detail) VALUES(?,?,?)',
                       (intent,row['state'],detail))

    def incidents(self, intent):
        with self.store.transaction() as db:
            self._row(db, intent)
            return [dict(stage=stage, at=at, **json.loads(detail)) for stage, at, detail in
                    db.execute('SELECT stage,at,detail FROM mission_continuation_incidents WHERE intent=? ORDER BY rowid',
                               (intent,))]

    def arm(self, intent, supervisor):
        """Trusted supervisor accepts wake responsibility. Only then may source retire."""
        if not _text(supervisor):
            raise ValueError('missing supervisor identity')
        with self.store.transaction() as db:
            row = self._row(db, intent)
            if row['state'] == 'prepared':
                db.execute("UPDATE mission_continuations SET state='armed',supervisor=? WHERE intent=?",
                           (supervisor, intent))
            elif row['supervisor'] != supervisor:
                raise ValueError('continuation belongs to another supervisor')
        return intent

    def retirement_receipt(self, source, intent):
        """A source may exit after receiving this durable supervisor acknowledgment."""
        with self.store.transaction() as db:
            row = self._row(db, intent)
            if row['source'] != source:
                raise ValueError('source session identity mismatch')
            if row['state'] == 'prepared':
                return None
            return dict(intent=intent, source=source, supervisor=row['supervisor'],
                        project=row['project'], mission=row['mission'])

    def advance(self, intent, host):
        """Called by a trusted host after restart too. No model call while waiting.

        ensure_session must atomically deduplicate this key on the external runtime
        side, or reconcile the original attempt before *any* resubmission.
        """
        with self.store.transaction() as db:
            row = self._row(db, intent)
            state = row['state']
            if state in ('prepared', 'claimed', 'consumed'):
                return state
            contract = json.loads(row['contract'])
            gate = dispatch_gate(db,self.graph.scope,bound_revision=contract['basis'][0])
            if gate and state == 'armed':
                return gate
        if state == 'armed':
            if not host.source_stopped(row['source']) or not host.wake_ready(contract):
                return 'armed'
            with self.store.transaction() as db:
                gate = dispatch_gate(db,self.graph.scope,bound_revision=contract['basis'][0])
                if gate:
                    return gate
                db.execute("""UPDATE mission_continuations SET state='dispatching'
                              WHERE intent=? AND state='armed'""", (intent,))
        # An ambiguous host response leaves a durable dispatch intent.
        if gate:
            lookup = getattr(host,'lookup_session',None)
            session = lookup(intent) if callable(lookup) else None
            if session is None:
                return gate
        else:
            session = host.ensure_session(intent, *self.graph.scope, row['source'], contract)
        if not _text(session) or session == row['source']:
            raise ValueError('successor requires a distinct native session identity')
        with self.store.transaction() as db:
            row = self._row(db, intent)
            if row['session'] is not None and row['session'] != session:
                raise ValueError('external session identity changed')
            db.execute("""UPDATE mission_continuations SET session=?,state='claimed'
                          WHERE intent=? AND state='dispatching'""", (session, intent))
            return self._row(db, intent)['state']

    def poll(self, supervisor, host):
        """One deterministic sweep. The owning service calls again after restart.

        The host checks the registered source and resource owner before accepting
        a handoff. A failed or unknown external lookup stays pending.
        """
        if not _text(supervisor):
            raise ValueError('missing supervisor identity')
        with self.store.transaction() as db:
            rows = list(db.execute("""SELECT intent,source,state,contract FROM mission_continuations
                WHERE project=? AND mission=? AND state!='consumed'
                AND (supervisor IS NULL OR supervisor=?) ORDER BY rowid""",
                (*self.graph.scope, supervisor)))
        outcomes = {}
        for row in rows:
            intent = row['intent']
            try:
                if row['state'] == 'prepared':
                    if not host.accepts(self.graph.scope, row['source'], json.loads(row['contract'])):
                        outcomes[intent] = 'awaiting-supervisor'
                        continue
                    self.arm(intent, supervisor)
                state = self.advance(intent, host)
                if state == 'claimed':
                    with self.store.transaction() as db:
                        session = self._row(db, intent)['session']
                    receipt = host.lookup_consumption(intent, session)
                    if receipt is not None:
                        self.consume(intent, session, receipt, host.verify_consumption)
                        state = 'consumed'
                outcomes[intent] = state
            except Exception as exc:
                outcomes[intent] = {'error': type(exc).__name__, 'detail': str(exc)}
        return outcomes

    def consume(self, intent, session, receipt, verify):
        """A separate host receipt proves the successor actually consumed the packet."""
        with self.store.transaction() as db:
            row = self._row(db, intent)
            if row['session'] != session or row['state'] not in ('claimed', 'consumed'):
                raise ValueError('unclaimed successor')
            packed = _json(receipt)
            if row['state'] == 'consumed':
                if row['receipt'] != packed:
                    raise ValueError('consumption receipt changed')
                return
            contract = row['contract']
        # Native receipt verification can itself consult the shared admission ledger.
        if verify(intent, session, json.loads(contract), json.loads(packed)) is not True:
            raise PermissionError('unverified successor receipt')
        with self.store.transaction() as db:
            row = self._row(db, intent)
            if row['session'] != session or row['contract'] != contract:
                raise ValueError('successor binding changed during verification')
            if row['state'] == 'consumed' and row['receipt'] == packed:
                return
            if row['state'] != 'claimed':
                raise ValueError('conflicting consumption receipt or state')
            db.execute("UPDATE mission_continuations SET receipt=?,state='consumed' WHERE intent=?",
                       (packed, intent))
