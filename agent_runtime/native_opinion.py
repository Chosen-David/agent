"""Read-only primary sessions for consuming independently verified critic opinions.

The supervisor supplies the evidence loader, model, host ledger and checkout.
Review text selects neither executable callbacks nor local file paths.
"""
import json
from contextlib import closing, contextmanager
from pathlib import Path

from .codex_host import AppServer
from .plan_review import sha
from .mission_outcomes import start_fence


SCHEMA = {
    'type': 'object', 'additionalProperties': False,
    'properties': {
        'disposition': {'type':'string','enum':['adopt','adapt','reject','defer']},
        'reason': {'type':'string'}, 'next_task': {'type':'string'},
        'evidence': {'type':'array','items':{'type':'string'}},
    },
    'required':['disposition','reason','next_task','evidence'],
}


def prompt_packet(packet):
    """Keep evidence keys citable and transmit exact duplicate critic text only once."""
    def encode(value):
        return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)

    from .mission_views import session_input

    opinion = encode(packet['opinion'])
    original = encode(packet)
    result = dict(packet)
    for key, value in packet['evidence'].items():
        if encode(value) == opinion:
            result.pop('opinion')
            result['opinion_evidence_key'] = key
            break
    contract = packet['evidence'].get('mission_contract')
    if isinstance(contract,dict):
        reduced = json.loads(session_input({'contract':contract}))
        if len(reduced)>1:
            result['evidence'] = dict(packet['evidence'],mission_contract=reduced.pop('contract'))
            result['mission_contract_refs'] = reduced
    return min((original,encode(result)),key=lambda text:len(text.encode()))




class NativeOpinionConsumer:
    def __init__(self, admission, *, project, mission, tree, branch, output, profile,
                 model, reservation, load_evidence):
        self.admission = admission
        self.project, self.mission = project, mission
        self.tree, self.branch, self.output = Path(tree), branch, Path(output)
        self.profile, self.model = profile, model
        self.reservation, self.load_evidence = reservation, load_evidence
        with admission.store.transaction() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS native_opinion_receipts(
                intent TEXT PRIMARY KEY, project TEXT NOT NULL, mission TEXT NOT NULL,
                packet_sha256 TEXT NOT NULL, response TEXT NOT NULL, native TEXT NOT NULL)""")

    def missing_receipt_state(self, key):
        """Inspect the original scoped claim without admitting or modifying a worker."""
        with self.admission.store.transaction() as db:
            claim = db.execute("""SELECT released, outcome, used FROM agent_claims
                WHERE identity=? AND project=? AND mission=?""",
                ('opinion-'+key,self.project,self.mission)).fetchone()
        if claim is None:
            return 'no-successor-claim'
        if claim['released'] and claim['outcome']=='not_started' and claim['used']==0:
            return 'successor-not-started'
        if claim['released']:
            # Receipt commit precedes successful settlement; it may have arrived
            # just after the caller's first lookup.
            if self._receipt(key) is not None:
                return 'receipt-present'
            return 'successor-reconciliation-required'
        return 'waiting-for-original-receipt'

    def pending_endpoint(self, key):
        """Record an ambiguous standalone invocation, including when its owner is still running."""
        with self.admission.store.transaction() as db:
            claim = db.execute("""SELECT released FROM agent_claims
                WHERE identity=? AND project=? AND mission=?""",('opinion-'+key,self.project,self.mission)).fetchone()
            if claim is None:
                raise ValueError('missing scoped opinion claim')
            # Only invoked on ambiguity. Keep the observation for postmortems even
            # when the original owner subsequently supplies a valid receipt.
            db.execute("""CREATE TABLE IF NOT EXISTS native_opinion_pending(
                project TEXT,mission TEXT,intent TEXT,first_seen TEXT DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY(project,mission,intent))""")
            db.execute('INSERT OR IGNORE INTO native_opinion_pending(project,mission,intent) VALUES(?,?,?)',
                       (self.project,self.mission,key))
        return 'waiting-for-original-receipt'

    def _receipt(self, key):
        with self.admission.store.transaction() as db:
            return db.execute("""SELECT * FROM native_opinion_receipts
                WHERE intent=? AND project=? AND mission=?""",(key,self.project,self.mission)).fetchone()

    def _packet(self, spec, opinion):
        if spec['opinion_mission'] != self.mission:
            raise ValueError('consumer mission differs from supervision contract')
        # Keys identify stable evidence. The trusted loader resolves these against
        # the producing project and may decline stale or unavailable data.
        evidence = self.load_evidence(spec)
        if not isinstance(evidence,dict) or not evidence or any(not isinstance(k,str) or not k for k in evidence):
            raise ValueError('consumer requires bound, addressable evidence')
        return dict(contract=spec,opinion=opinion,evidence=evidence)

    def consume_opinion(self, key, spec, opinion):
        revision = spec.get('contract_revision')
        if 'contract_revision' in spec and (type(revision) is not int or revision < 1):
            raise ValueError('invalid opinion contract revision')
        packet = self._packet(spec, opinion)
        worker = dict(identity='opinion-'+key,task='consume critic '+spec['task'],branch=self.branch,
                      worktree=str(self.tree),output=str(self.output))
        if not self.admission.reserve(worker,parent=None,project=self.project,cycle=spec['cycle'],
                                      tokens=self.reservation,budget=None,final_reserve=0,mission=self.mission):
            return self.lookup_opinion_consumption(key,spec)
        # Thread setup can fail before turn/start. Reserve ambiguous usage only
        # once the transport is allowed to send the actual inference request.
        send_attempted = False

        @contextmanager
        def turn_fence():
            nonlocal send_attempted
            with start_fence(self.admission.store,self.project,self.mission,bound_revision=revision):
                send_attempted = True
                yield

        try:
            with closing(AppServer(self.profile['command'],self.tree,self.profile['timeout_seconds'])) as server:
                prompt = ('Act as the successor primary. Independently evaluate the critic against the contract '
                          'and supplied evidence. Cite exact evidence keys and identify an executable next task. '
                          'Preserve negative results and call out unsupported claims. When opinion_evidence_key is present, '
                          'read the critic opinion from that evidence entry. In mission_contract_refs, contract_list_refs '
                          'maps a list field and zero-based index to its source field; contract_field_refs maps '
                          'whole fields to their sources in evidence.mission_contract.\n'+prompt_packet(packet))
                properties = dict(SCHEMA['properties'], evidence={
                    'type':'array','items':{'type':'string','enum':sorted(packet['evidence'])}})
                identity, response, native = server.run(self.model,prompt,dict(SCHEMA,properties=properties),self.tree,
                    start_fence=turn_fence())
        except Exception:
            if not send_attempted:
                self.admission.settle(worker['identity'],0,outcome='not_started')
            raise
        delivered = dict(response,intent=key,mission=self.mission,consumer_session=identity['context_id'])
        with self.admission.store.transaction() as db:
            db.execute('INSERT INTO native_opinion_receipts VALUES(?,?,?,?,?,?)',
                       (key,self.project,self.mission,sha(packet),json.dumps(delivered),json.dumps(native)))
        return self.lookup_opinion_consumption(key,spec)

    def ensure_opinion_consumption(self,key,spec,opinion):
        existing = self.lookup_opinion_consumption(key,spec)
        if existing is not None:
            return existing
        # The host ledger's unique invocation identity serializes retries.
        # A claim without a receipt remains reserved, including after a crash.
        return self.consume_opinion(key,spec,opinion)

    def lookup_opinion_consumption(self,key,spec):
        if spec['opinion_mission'] != self.mission:
            raise ValueError('receipt scope changed')
        row = self._receipt(key)
        if row is None:
            return None
        native = json.loads(row['native'])
        # A completed native turn can omit its optional usage notification.
        # Unknown usage keeps the reservation in historical budget accounting.
        usage = native.get('usage')
        total = usage.get('total') if isinstance(usage,dict) else None
        used = total.get('totalTokens') if isinstance(total,dict) else None
        self.admission.settle('opinion-'+key,used,outcome='released')
        return json.loads(row['response'])

    def verify_opinion_consumption(self,key,spec,opinion,response):
        row = self._receipt(key)
        if not isinstance(response,dict) or row is None or json.loads(row['response']) != response:
            return False
        native = json.loads(row['native'])
        packet = self._packet(spec,opinion)
        if set(response) != set(SCHEMA['required']) | {'intent','mission','consumer_session'}:
            return False
        if response['disposition'] not in SCHEMA['properties']['disposition']['enum']:
            return False
        citations = response['evidence']
        if not isinstance(citations,list) or not citations or not all(
                isinstance(key,str) and key in packet['evidence'] for key in citations):
            return False
        reply = {k:response[k] for k in SCHEMA['required']}
        return (all(isinstance(reply[field], str) and reply[field].strip()
                    for field in ('reason', 'next_task'))
                and response['intent']==key and response['mission']==self.mission
                and native['identity']['context_id']==response['consumer_session']
                and native['status']=='completed' and native['tools']==[]
                and native['response_sha256']==sha(reply) and row['packet_sha256']==sha(packet))
