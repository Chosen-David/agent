"""Bound event-driven research dispatch. Trusted host observations own goal and resource facts."""
import hashlib
import json
from pathlib import Path
import time


PRIMARY = {'training_failed', 'benchmark_failed', 'checkpoint_restore_failed', 'research_decision_required',
           'missing_required_implementation', 'correctness_failed', 'ready_task_without_consumer'}
CRITIC = {'candidate_exhaustion', 'repeated_failure', 'completion_claim', 'agent_abnormal_exit', 'idle'}


class ResearchWatchdog:
    def __init__(self, store, *, clock=time.time, idle_seconds=1800, cooldown=3600, daily_limit=3, max_observation_gap=150):
        if min(idle_seconds, cooldown, daily_limit, max_observation_gap) < 1:
            raise ValueError('watchdog bounds must be positive')
        self.store, self.clock = store, clock
        self.max_gap = max_observation_gap
        self.idle_seconds, self.cooldown, self.daily_limit = idle_seconds, cooldown, daily_limit
        with store.transaction() as db:
            db.execute('CREATE TABLE IF NOT EXISTS research_idle(project TEXT PRIMARY KEY, since REAL)')
            if 'last_seen' not in {r[1] for r in db.execute('PRAGMA table_info(research_idle)')}:
                db.execute('ALTER TABLE research_idle ADD COLUMN last_seen REAL')
            db.execute('''CREATE TABLE IF NOT EXISTS research_dispatch(
                project TEXT, incident TEXT, category TEXT, role TEXT, at REAL, receipt TEXT,
                PRIMARY KEY(project,incident))''')

    def observe(self, project, sample, *, dispatch, reconcile=None, admission_gate=None, detailed_wait=False):
        """Dispatch must enforce native admission, persist identity and support lookup by key."""
        project = str(Path(project).resolve(strict=True))
        mission = sample.get('mission')
        if 'mission' in sample and (not isinstance(mission, str) or not mission.strip()):
            raise ValueError('a mission observation requires a nonempty mission identity')
        # Absolute legacy paths start with '/'. JSON arrays give scoped observations
        # a disjoint namespace while preserving outstanding legacy receipts and timers.
        scope = project if mission is None else json.dumps([project, mission])
        category = sample['event']
        now = self.clock()
        with self.store.transaction() as db:
            if sample['goal_state'] != 'unfinished' or sample['external_block'] or sample['active_consumer']:
                db.execute('DELETE FROM research_idle WHERE project=?', (scope,))
                return 'quiescent'
            if category == 'idle' and sample['owned_gpu_idle'] is True:
                db.execute('''INSERT INTO research_idle(project,since,last_seen) VALUES(?,?,?)
                    ON CONFLICT(project) DO UPDATE SET
                    since=CASE WHEN last_seen IS NULL OR last_seen>? OR last_seen<? THEN excluded.since ELSE since END,
                    last_seen=excluded.last_seen''', (scope,now,now,now,now-self.max_gap))
                since, = db.execute('SELECT since FROM research_idle WHERE project=?',(scope,)).fetchone()
                if now-since < self.idle_seconds:
                    return 'observing'
            else:
                db.execute('DELETE FROM research_idle WHERE project=?',(scope,))
                if category == 'idle':
                    return 'quiescent'
            if category not in PRIMARY | CRITIC:
                return 'quiescent'
            evidence = sample['evidence_sha256']
            if not isinstance(evidence,str) or len(evidence)!=64 or any(c not in '0123456789abcdef' for c in evidence):
                raise ValueError('require a stable evidence digest')
            key = hashlib.sha256(json.dumps([scope,category,evidence]).encode()).hexdigest()
            prior = db.execute('SELECT receipt FROM research_dispatch WHERE project=? AND incident=?',
                               (project,key)).fetchone()
            role = 'critic' if category in CRITIC else 'primary'
            if prior and prior[0]:
                return 'dispatched'
            if not prior:
                if admission_gate is not None:
                    blocked = admission_gate(db)
                    if blocked:
                        return blocked
                if role == 'critic':
                    recent = [row[0] for row in db.execute("""SELECT at FROM research_dispatch
                        WHERE project=? AND role='critic' AND at>? ORDER BY at DESC LIMIT ?""",
                        (project,now-max(86400,self.cooldown),self.daily_limit))]
                    bounds = {}
                    if recent:
                        bounds['cooldown'] = recent[0] + self.cooldown
                    if len(recent) == self.daily_limit:
                        bounds['rolling_daily_limit'] = recent[-1] + 86400
                    if bounds and max(bounds.values()) > now:
                        if detailed_wait:
                            return dict(state='rate-limited',observed_at=now,incident=key,
                                        retry_at=max(bounds.values()),
                                        constraints={k:v for k,v in bounds.items() if v>now})
                        return 'rate-limited'
                db.execute('INSERT INTO research_dispatch VALUES(?,?,?,?,?,NULL)',(project,key,category,role,now))
        if prior:
            receipt = reconcile(key) if reconcile else None
            if receipt is None:
                return 'reconcile-dispatch'
        else:
            receipt = dispatch(role,key,sample)
        if not isinstance(receipt,dict) or receipt.get('incident')!=key or not receipt.get('execution_id'):
            raise ValueError('research dispatch requires a bound execution identity; reconcile before retry')
        with self.store.transaction() as db:
            db.execute('UPDATE research_dispatch SET receipt=? WHERE project=? AND incident=?',
                       (json.dumps(receipt),project,key))
        return 'dispatched'
