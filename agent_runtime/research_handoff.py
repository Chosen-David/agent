"""Durable experiment-review handoff for a trusted, single-host research supervisor.

Trusted adapters own evidence verification, authenticated human decisions and
idempotent downstream dispatch. Worker input never selects executable callbacks.
"""
from contextlib import contextmanager
import fcntl
import hashlib
import json
from pathlib import Path
import sqlite3
import time

from .cpu_followup import FollowupReconciliationRequired


def retained_receipt(raw):
    """Return the settled JSON value, or None when its evidence needs reconciliation."""
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return None


class ResearchHandoff:
    def __init__(self,database,clock=time.time):
        self.path=Path(database).resolve()
        self.db=sqlite3.connect(self.path,timeout=30)
        self.db.row_factory=sqlite3.Row
        self.clock=clock
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS research_reviews(
          task TEXT PRIMARY KEY, spec TEXT NOT NULL, state TEXT NOT NULL,
          created REAL, deadline REAL, receipt TEXT, reason TEXT);
        CREATE TABLE IF NOT EXISTS research_events(
          seq INTEGER PRIMARY KEY, task TEXT, at REAL, state TEXT, reason TEXT);
        CREATE TABLE IF NOT EXISTS research_opinion_consumption(
          task TEXT PRIMARY KEY, intent TEXT UNIQUE NOT NULL, receipt TEXT);
        CREATE TABLE IF NOT EXISTS research_followup_tasks(
          task TEXT PRIMARY KEY, mission TEXT NOT NULL, review TEXT NOT NULL UNIQUE,
          instruction TEXT NOT NULL, evidence TEXT NOT NULL, disposition TEXT NOT NULL,
          state TEXT NOT NULL);
        INSERT INTO research_followup_tasks(task,mission,review,instruction,evidence,disposition,state)
          SELECT intent,json_extract(receipt,'$.mission'),task,json_extract(receipt,'$.next_task'),
                 json_extract(receipt,'$.evidence'),json_extract(receipt,'$.disposition'),'proposed'
          FROM research_opinion_consumption AS c WHERE receipt IS NOT NULL
          AND NOT EXISTS (SELECT 1 FROM research_followup_tasks AS f WHERE f.task=c.intent);
        CREATE TABLE IF NOT EXISTS research_followup_contracts(
          task TEXT PRIMARY KEY REFERENCES research_followup_tasks(task), project TEXT NOT NULL,
          revision INTEGER NOT NULL, approval TEXT NOT NULL, contract_sha256 TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS research_followup_results(
          task TEXT PRIMARY KEY, binding TEXT NOT NULL, receipt TEXT);
        -- Older dispatchers compare the stored binding bytes before submitting.
        -- Preserve the exact authorization inside a lookup-only envelope.
        UPDATE research_followup_results SET binding=json_array('lookup-only/v1',binding)
          WHERE task IN (SELECT task FROM research_followup_tasks
                         WHERE state='execution-reconciliation-required')
            AND json_type(binding)='object';
        CREATE TABLE IF NOT EXISTS research_services(
          pool TEXT PRIMARY KEY, heartbeat REAL, available INTEGER, reason TEXT);
        """)

    def service(self,pool,available,reason):
        with self.db:
            self.db.execute('INSERT OR REPLACE INTO research_services VALUES(?,?,?,?)',
                            (pool,self.clock(),int(available),reason))

    def preflight(self,pool,max_age=90):
        row=self.db.execute('SELECT * FROM research_services WHERE pool=?',(pool,)).fetchone()
        if not row or not row['available'] or self.clock()-row['heartbeat']>max_age:
            raise RuntimeError('review backend unavailable: '+(row['reason'] if row else 'no live consumer'))

    @staticmethod
    def validate(spec):
        for name in ('task','experiment','cycle','producer','pool','evidence','contract','on_pass','on_reject','authorization'):
            if not isinstance(spec.get(name),str) or not spec[name].strip():
                raise ValueError('missing handoff field '+name)
        if type(spec.get('takeover')) is not bool or not isinstance(spec.get('dependencies'),list):
            raise ValueError('explicit takeover policy and dependencies required')
        if 'opinion_mission' in spec and (not isinstance(spec['opinion_mission'], str)
                                         or not spec['opinion_mission'].strip()):
            raise ValueError('opinion consumption requires a mission identity')
        if spec['task'] in spec['dependencies'] or not all(isinstance(d,str) and d for d in spec['dependencies']):
            raise ValueError('invalid review dependency')

    @staticmethod
    def insert(db,spec,now):
        ResearchHandoff.validate(spec)
        packed=json.dumps(spec,sort_keys=True)
        prior=db.execute('SELECT spec FROM research_reviews WHERE task=?',(spec['task'],)).fetchone()
        if prior:
            if prior[0]!=packed:raise ValueError('task binding changed; version review')
            return
        db.execute('INSERT INTO research_reviews VALUES(?,?,?,?,?,NULL,NULL)',
                   (spec['task'],packed,'waiting-human',now,now+600))
        db.execute('INSERT INTO research_events(task,at,state,reason) VALUES(?,?,?,?)',
                   (spec['task'],now,'waiting-human','audit window open'))

    def submit(self,spec,*,created=None):
        now=self.clock() if created is None else created
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            self.insert(self.db,spec,now)

    def tick(self,host,tasks,*,idle,independent):
        # Run admitted independent work even when another task lacks a reviewer.
        actions={}
        if idle():
            for action in independent:
                try:outcome=action()
                except Exception as exc:outcome='blocked: '+str(exc)
                actions[action.__name__]=outcome
                if outcome=='launched':break
        for task in tasks:
            try:
                actions[task]=self.advance(task,host)
                if actions[task]=='blocked-ambiguous' and callable(getattr(host,'prior_review_stopped',None)):
                    actions[task]=self.reconcile_review(task,host)
                if actions[task] in ('blocked-ambiguous','blocked-backend') and callable(getattr(host,'notify_blocked',None)):
                    host.notify_blocked(task,actions[task])

            except Exception as exc:
                self._set(task,'blocked-backend',str(exc))
                actions[task]='blocked-backend'
        return actions

    def poll_opinions(self, mission, host):
        """Discover durable advisory verdicts with no acknowledged primary consumer.

        The supervising service calls this independently of any live model session.
        Scientific downstream resumption remains the review owner's responsibility.
        """
        if not isinstance(mission,str) or not mission.strip():
            raise ValueError('poll requires an explicit mission')
        tasks = self.db.execute("""SELECT r.task FROM research_reviews AS r
            LEFT JOIN research_opinion_consumption AS c ON c.task=r.task
            WHERE json_extract(r.spec,'$.opinion_mission')=?
            AND r.state IN ('passed','rejected','repair') AND c.receipt IS NULL
            ORDER BY r.created,r.task""", (mission,)).fetchall()
        outcomes = {}
        for (task,) in tasks:
            with self.lock(task) as owned:
                if not owned:
                    outcomes[task] = 'busy'
                    continue
                row = self.db.execute('SELECT spec,state,receipt FROM research_reviews WHERE task=?',
                                      (task,)).fetchone()
                if row['state'] not in ('passed','rejected','repair'):
                    continue
                spec,opinion = json.loads(row['spec']),json.loads(row['receipt'])
                try:
                    verified = host.valid(spec,opinion)
                except Exception:
                    outcomes[task] = 'opinion-backend-unavailable'
                    continue
                outcomes[task] = self._consume_opinion(spec,opinion,host) if verified is True else 'stale-opinion'
        return outcomes

    def record_verified_followup(self, key, mission, review, response, *, contract):
        """Register an authenticated host decision before acknowledging delivery."""
        revision = contract['revision']
        digest = contract['contract_sha256']
        if (type(revision) is not int or revision < 1 or not contract['project']
                or not contract['approval'] or len(digest) != 64
                or any(c not in '0123456789abcdef' for c in digest)):
            raise ValueError('invalid follow-up contract binding')
        fields = (key,contract['project'],revision,contract['approval'],digest)
        with self.db:
            self._record_followup(key, mission, review, response)
            self.db.execute("""INSERT INTO research_followup_contracts VALUES(?,?,?,?,?)
                ON CONFLICT(task) DO NOTHING""",fields)
            row = self.db.execute("""SELECT task,project,revision,approval,contract_sha256
                FROM research_followup_contracts WHERE task=?""",(key,)).fetchone()
            if tuple(row) != fields:
                raise ValueError('follow-up contract binding changed')

    def _record_followup(self, key, mission, review, response):
        fields = (key, mission, review, response['next_task'],
                  json.dumps(response['evidence']), response['disposition'])
        cursor = self.db.execute("""INSERT INTO research_followup_tasks
            VALUES(?,?,?,?,?,?,'proposed') ON CONFLICT(task) DO NOTHING""", fields)
        if not cursor.rowcount:
            existing = self.db.execute("""SELECT task,mission,review,instruction,evidence,disposition
                FROM research_followup_tasks WHERE task=?""", (key,)).fetchone()
            if tuple(existing) != fields:
                raise ValueError('follow-up identity already bound to another decision')

    def advance_followup(self, task, host):
        """Schedule a verified proposal through an explicitly authorized host adapter.

        The adapter binds capability and resources to immutable task contents.
        ensure_followup must recover an existing effect by key before starting it.
        """
        with self.lock('followup:'+task) as owned:
            if not owned:
                return 'busy'
            row = self.db.execute('SELECT * FROM research_followup_tasks WHERE task=?',(task,)).fetchone()
            if row is None:
                raise KeyError(task)
            if row['state']=='completed':
                receipt = self.db.execute('SELECT receipt FROM research_followup_results WHERE task=?',
                                          (task,)).fetchone()
                if receipt is None or retained_receipt(receipt['receipt']) is None:
                    return 'unverified'
                return 'completed'
            proposal = dict(row)
            proposal.pop('state')
            proposal['evidence'] = json.loads(proposal['evidence'])
            contract = self.db.execute("""SELECT project,revision,approval,contract_sha256
                FROM research_followup_contracts WHERE task=?""",(task,)).fetchone()
            if contract:
                proposal['contract'] = dict(contract)
            elif proposal['review'] == 'endpoint:'+task:
                return 'awaiting-contract-reconciliation'
            # An opinion or a free-text next step cannot confer a capability.
            binding = host.authorize_followup(proposal)
            if not isinstance(binding,dict) or not binding:
                return 'awaiting-authorization'
            packed = json.dumps(binding,sort_keys=True,allow_nan=False)
            with self.db:
                prior = self.db.execute('SELECT binding FROM research_followup_results WHERE task=?',(task,)).fetchone()
                stored = prior['binding'] if prior else None
                if stored and row['state']=='execution-reconciliation-required':
                    envelope = json.loads(stored)
                    if isinstance(envelope,list) and len(envelope)==2 and envelope[0]=='lookup-only/v1':
                        stored = envelope[1]
                if prior and stored!=packed:
                    raise ValueError('follow-up execution binding changed')
                if prior is None:
                    self.db.execute('INSERT INTO research_followup_results VALUES(?,?,NULL)',(task,packed))
                    self.db.execute("UPDATE research_followup_tasks SET state='dispatched' WHERE task=?",(task,))
                    self._event(proposal['review'],'followup-dispatch',task)
            if row['state'] == 'execution-reconciliation-required':
                lookup = getattr(host,'lookup_followup',None)
                result = lookup(task,proposal,binding) if callable(lookup) else None
                if result is None:
                    raise FollowupReconciliationRequired('Original submission still lacks a recoverable receipt')
            else:
                try:
                    result = host.ensure_followup(task,proposal,binding)
                except FollowupReconciliationRequired as error:
                    with self.db:
                        self.db.execute("UPDATE research_followup_results SET binding=json_array('lookup-only/v1',binding) WHERE task=?",(task,))
                        self.db.execute("UPDATE research_followup_tasks SET state=? WHERE task=?",
                                        ('execution-reconciliation-required',task))
                        self._event(proposal['review'],'execution-reconciliation-required',str(error))
                    raise
            if result is None:
                return 'pending'
            if host.verify_followup(task,proposal,binding,result) is not True:
                return 'unverified'
            with self.db:
                self.db.execute('UPDATE research_followup_results SET receipt=? WHERE task=?',
                                (json.dumps(result,sort_keys=True,allow_nan=False),task))
                self.db.execute("UPDATE research_followup_tasks SET state='completed' WHERE task=?",(task,))
                self._event(proposal['review'],'followup-completed',task)
            return 'completed'

    def reconcile_review(self,task,host):
        """Bounded re-dispatch only after the host accounts for the prior RPC."""
        with self.lock(task) as owned:
            if not owned:return 'busy'
            row=self.db.execute('SELECT * FROM research_reviews WHERE task=?',(task,)).fetchone()
            if not row or row['state']!='blocked-ambiguous':return 'unchanged'
            spec=json.loads(row['spec'])
            receipt=host.recover(spec)
            if receipt is not None:
                if not host.valid(spec,receipt):raise ValueError('unverified recovered review')
                verdict=receipt['decision']
                if verdict not in ('passed','repair','rejected'):raise ValueError('invalid recovered decision')
                self._set(task,verdict,receipt['reason'],receipt)
                return verdict
            attempts=self.db.execute("SELECT count(*) FROM research_events WHERE task=? AND state='running'",(task,)).fetchone()[0]
            limit=spec.get('max_review_attempts',1)
            if type(limit) is not int or not 1<=limit<=20 or attempts>=limit:return 'blocked-ambiguous'
            proof=host.prior_review_stopped(spec)
            if not isinstance(proof,dict) or not all(proof.get(k) is True for k in
                    ('reader_exited','read_only','no_downstream_effect')) or not proof.get('evidence'):
                return 'blocked-ambiguous'
            self._set(task,'retryable',json.dumps(proof,sort_keys=True))
            return 'retryable'

    def _event(self,task,state,reason):
        self.db.execute('INSERT INTO research_events(task,at,state,reason) VALUES(?,?,?,?)',
                        (task,self.clock(),state,reason))

    def _set(self,task,state,reason,receipt=None):
        with self.db:
            self.db.execute('UPDATE research_reviews SET state=?,reason=?,receipt=coalesce(?,receipt) WHERE task=?',
                (state,reason,json.dumps(receipt) if receipt is not None else None,task))
            self._event(task,state,reason)

    @contextmanager
    def lock(self,task):
        key=hashlib.sha256(task.encode()).hexdigest()
        path=self.path.with_name(self.path.name+'.review-'+key+'.lock')
        with path.open('a+b') as f:
            try:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:
                yield False
            else:yield True

    def _consume_opinion(self, spec, opinion, host):
        """Persist delivery intent before asking the owning host for a primary session.

        Called under the review's process lock. A lost reply is recovered from
        the original execution. Failure to find it never authorizes a new call.
        """
        task = spec['task']
        if not all(callable(getattr(host, name, None)) for name in
                   ('consume_opinion','lookup_opinion_consumption','verify_opinion_consumption')):
            return 'opinion-backend-unavailable'
        key = hashlib.sha256(json.dumps([spec, opinion], sort_keys=True,
                                        separators=(',', ':'), allow_nan=False).encode()).hexdigest()
        with self.db:
            prior = self.db.execute('SELECT intent,receipt FROM research_opinion_consumption WHERE task=?',
                                    (task,)).fetchone()
            if prior is None:
                self.db.execute('INSERT INTO research_opinion_consumption VALUES(?,?,NULL)', (task,key))
                self._event(task, 'opinion-intent', key)
            elif prior['intent'] != key:
                return 'opinion-binding-changed'
            elif prior['receipt'] is not None:
                return 'opinion-consumed'
        try:
            if prior is None:
                response = host.consume_opinion(key, spec, opinion)
            else:
                response = host.lookup_opinion_consumption(key, spec)
                ensure = getattr(host, 'ensure_opinion_consumption', None)
                if response is None and callable(ensure):
                    # Only a trusted adapter with atomic claim-or-reconcile semantics
                    # exposes ensure. A bare negative lookup is never retry authority.
                    response = ensure(key, spec, opinion)
            if response is None:
                return 'awaiting-opinion-receipt'
            if (not isinstance(response, dict) or response.get('intent') != key
                    or response.get('mission') != spec['opinion_mission']
                    or response.get('disposition') not in ('adopt','adapt','reject','defer')
                    or any(not isinstance(response.get(field), str) or not response[field].strip()
                           for field in ('consumer_session','reason','next_task'))
                    or not isinstance(response.get('evidence'), list) or not response['evidence']
                    or not all(isinstance(ref, str) and ref.strip() for ref in response['evidence'])
                    or host.verify_opinion_consumption(key,spec,opinion,response) is not True):
                return 'unverified-opinion-receipt'
            encoded = json.dumps(response, sort_keys=True, allow_nan=False)
        except Exception as exc:
            # Preserve the scientific verdict; never route an ambiguous delivery
            # through the reviewer dispatch path.
            with self.db:
                self._event(task,'opinion-delivery-error',type(exc).__name__)
            return 'awaiting-opinion-receipt'
        with self.db:
            self.db.execute('UPDATE research_opinion_consumption SET receipt=? WHERE task=? AND intent=?',
                            (encoded,task,key))
            # A durable proposed task preserves the consumer's decision even when
            # the primary exits immediately. Scheduling has its own authorization.
            self._record_followup(key,spec['opinion_mission'],task,response)
            self._event(task,'opinion-consumed',key)
        return 'opinion-consumed'

    def advance(self,task,host,*,human=None):
        with self.lock(task) as owned:
            if not owned:return 'busy'
            row=self.db.execute('SELECT * FROM research_reviews WHERE task=?',(task,)).fetchone()
            if not row:raise KeyError(task)
            spec=json.loads(row['spec'])
            state=row['state']
            if 'opinion_mission' in spec and state in ('passed','rejected','repair'):
                opinion = json.loads(row['receipt'])
                try:
                    valid = host.valid(spec,opinion)
                except Exception:
                    return 'opinion-backend-unavailable'
                if valid is not True:
                    return 'stale-opinion'
                consumption = self._consume_opinion(spec,opinion,host)
                if consumption != 'opinion-consumed':
                    return consumption
                if state in ('rejected','repair'):
                    return state
            if state in ('rejected','repair'):
                handler=getattr(host,'remediate',None)
                if handler:handler(spec,json.loads(row['receipt']))
                return state
            if state in ('completed','blocked-human','blocked-ambiguous'):return state
            if any(not self.db.execute("SELECT 1 FROM research_reviews WHERE task=? AND state='completed'",(dep,)).fetchone()
                   for dep in spec['dependencies']):return 'waiting-dependencies'
            if state in ('passed','resuming'):
                try:
                    receipt=json.loads(row['receipt'])
                    if not host.valid(spec,receipt):raise ValueError('stale or unverified receipt')
                    self._set(task,'resuming','reconcile downstream by cycle and task ID')
                    done=host.resume(spec,receipt)
                    if done:self._set(task,'completed','downstream launch independently observed')
                    return 'completed' if done else 'resuming'
                except Exception as exc:
                    self._set(task,'resuming',str(exc));return 'resuming'
            if human is not None:
                if state!='waiting-human' or self.clock()>=row['deadline']:raise ValueError('late human response')
                receipt=host.human(spec,human)
            else:
                if self.clock()<row['deadline']:return 'waiting-human'
                if not spec['takeover']:
                    self._set(task,'blocked-human','human authorization required');return 'blocked-human'
                try:self.preflight(spec['pool'])
                except RuntimeError as exc:
                    self._set(task,'blocked-backend',str(exc));return 'blocked-backend'
                try:
                    self._set(task,'running','independent consumer claimed review')
                    if state=='running':
                        recover=getattr(host,'recover',None)
                        receipt=recover(spec) if recover else None
                        if not receipt:
                            self._set(task,'blocked-ambiguous','reconcile previous reviewer invocation before retry')
                            return 'blocked-ambiguous'
                    else:receipt=host.review(spec)
                except Exception as exc:
                    self._set(task,'blocked-ambiguous',str(exc));return 'blocked-ambiguous'
            if not host.valid(spec,receipt):
                self._set(task,'blocked-backend','receipt failed current binding');return 'blocked-backend'
            verdict=receipt['decision']
            if verdict not in ('passed','rejected','repair'):raise ValueError('unknown review outcome')
            self._set(task,verdict,receipt['reason'],receipt)
            if verdict in ('rejected','repair') and 'opinion_mission' not in spec:
                handler=getattr(host,'remediate',None)
                if handler:handler(spec,receipt)
            return verdict
