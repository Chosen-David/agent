"""Trusted host entry point for a read-only primary spanning an existing training attempt.

Configuration is installed by the operator. The existing experiment owner and
critic keep their claims. No new training or critic invocation is issued here.
"""
import argparse
from contextlib import closing, nullcontext
import hashlib
import json
import os
import signal
import subprocess
from pathlib import Path
import sys
import time
from types import SimpleNamespace

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from agent_runtime.codex_host import AppServer,load_profile
from agent_runtime.core import read_transaction
from agent_runtime.cpu_followup import FollowupReconciliationRequired
from agent_runtime.documents import atomic_json
from agent_runtime.crash_restart import read_crash_state,record_crash
from agent_runtime.file_lock import try_owner_lock
from agent_runtime.mission_continuation import Continuations
from agent_runtime.mission_experiments import bind_experiment,read_attempt,registry_view
from agent_runtime.mission_outcomes import MissionStartDenied, dispatch_gate, start_fence
from agent_runtime.mission_state import MissionGraph
from agent_runtime.mission_views import compile_packet, evidence_index, read_view_snapshot, session_input
from agent_runtime.native_opinion import NativeOpinionConsumer
from agent_runtime.project_docs import task_navigation
from agent_runtime.plan_review import sha
from agent_runtime.research_handoff import ResearchHandoff
from agent_runtime.research_workers import Admission,git,run_endpoint_review
from agent_runtime.research_watchdog import ResearchWatchdog
from agent_runtime.resource_governor import record_contract


def read(path):
    return json.loads(Path(path).read_text())


def source_context(packet, mode):
    if mode == 'full':
        return session_input(packet)
    if mode != 'focused-index':
        raise ValueError('unknown source context mode')
    index = evidence_index(packet)
    focus = set(packet['focus'])
    index['focused_nodes'] = [node for node in packet['nodes'] if node['id'] in focus]
    index['experiment_observations'] = {key:value for key,value in packet.get('experiment_observations',{}).items()
                                        if key in focus}
    return session_input(index)


def process_identity(pid):
    stat=Path(f'/proc/{pid}/stat')
    try:
        ticks=stat.read_text().rsplit(')',1)[1].split()[19]
    except (FileNotFoundError,ProcessLookupError):
        return None
    return dict(pid=pid,start_ticks=ticks,boot=Path('/proc/sys/kernel/random/boot_id').read_text().strip())


class ReviewSealError(ValueError):
    pass


class SuccessorReconciliationError(RuntimeError):
    """The successor binding must be reconciled before consuming this intent."""


class TrainingEndpointError(RuntimeError):
    """The pinned training attempt cannot supply a validated successful endpoint."""


def load_followup_adapter(path, expected_sha256=None):
    """The operator selects this executable file, outside model-provided configuration."""
    path = path.resolve(strict=True)
    source = path.read_bytes()
    if expected_sha256 is not None and hashlib.sha256(source).hexdigest() != expected_sha256:
        raise ValueError('follow-up adapter changed since selection')
    if path.suffix == '.json':
        from agent_runtime.cpu_followup import CPUProposalSet, CPUReproduction
        if not expected_sha256:
            raise ValueError('CPU reproduction policy requires an explicit SHA-256')
        policy = json.loads(source)
        schema = policy.pop('schema',None)
        if schema == 'cpu-reproduction-set/v1' and set(policy) == {'choices'} and isinstance(policy['choices'],list):
            choices = policy['choices']
        elif schema == 'cpu-reproduction/v1':
            choices = [policy]
        else:
            raise ValueError('unsupported follow-up policy schema')
        if not all(Path(choice[name]).is_absolute() for choice in choices for name in ('directory','script')):
            raise ValueError('CPU reproduction policy requires absolute host paths')
        adapters = [CPUReproduction(**choice) for choice in choices]
        return adapters[0] if schema == 'cpu-reproduction/v1' else CPUProposalSet(adapters)
    namespace = dict(__file__=str(path), __name__='<run_path>', __package__='')
    exec(compile(source,str(path),'exec'),namespace)
    names = ('authorize_followup','ensure_followup','verify_followup')
    if not all(callable(namespace.get(name)) for name in names):
        raise ValueError('follow-up adapter requires authorize, ensure and verify callbacks')
    if callable(namespace.get('lookup_followup')):
        names += ('lookup_followup',)
    return SimpleNamespace(**{name:namespace[name] for name in names})


class TrainingHost:
    followup_adapter = None
    review_retry_at = 0

    def __init__(self, config, folder):
        self.c=config
        self.folder=folder
        self.admission=Admission()
        self.scope=config['project'],config['mission']
        self.graph=MissionGraph(self.admission.store,*self.scope)
        self.outbox=Continuations(self.admission.store,*self.scope)
        self.profile=load_profile(Path(config['profile']))
        self.attempt_ref=config['attempt']
        self.consumer=NativeOpinionConsumer(self.admission,project=self.scope[0],mission=self.scope[1],
            tree=ROOT,branch=git(ROOT,'symbolic-ref','--short','HEAD'),output=folder,profile=self.profile,
            model=config['model'],reservation=config['reservation'],load_evidence=self.evidence)

    def attempt(self):
        ref=self.attempt_ref
        result=read_attempt(self.c['catalog'],ref['claim'],ref['owner'])
        if result['reference']!=ref or not result['current']:
            raise TrainingEndpointError('attempt superseded or provenance changed')
        return result

    def bind_source(self):
        c = self.c
        spec = c['contract']
        approved = c['contract_approval']
        node = self.attempt_ref['run_id']
        if 'existing_contract_revision' in c:
            revision = c['existing_contract_revision']
            with self.admission.store.transaction() as db:
                snapshot = self.graph.read_snapshot(db)
                row = db.execute("""SELECT approval,body FROM mission_contract_versions
                    WHERE project=? AND mission=? AND revision=?""", (*self.scope,revision)).fetchone()
            if (type(revision) is not int or snapshot['basis'][0] != revision or not row or
                    row['approval'] != approved['id'] or snapshot['contract'] != spec or
                    hashlib.sha256(row['body'].encode()).hexdigest() != approved['sha256']):
                raise ValueError('existing mission contract differs from the selected approval')
            matches = [n for n in snapshot['nodes'] if n['id'] == node and n['kind'] == 'experiment'
                       and n['contract_revision'] == revision and n['source'] == self.attempt_ref]
            if len(matches) != 1:
                raise ValueError('missing pinned experiment on the selected contract revision')
            return node, revision
        # This contract was frozen by the deploying host to the approved user
        # scope. Model outputs cannot select the receipt, DB or resource policy.
        record_contract(self.admission.store,*self.scope,spec,expected_revision=0,approval=approved['id'],
                        verify_approval=lambda p,m,v,d,a: (p,m,v,d,a)==(*self.scope,0,approved['sha256'],approved['id']))
        self.graph.append('endpoint-question','question',spec['original_goal'],links={},basis=(1,0))
        bind_experiment(self.graph,c['catalog'],node=node,summary='Existing registered training',
                        tests=['endpoint-question'],basis=(1,1),claim=self.attempt_ref['claim'],owner=self.attempt_ref['owner'])
        return node, 1

    def source(self):
        c=self.c
        if self.attempt()['recorded_status']!='running':
            raise RuntimeError('cannot bootstrap long-wait trial without a running producer')
        navigation = None
        if 'source_task_binding' in c:
            binding = c['source_task_binding']
            root = Path(binding['project_root'])
            if not root.is_absolute():
                raise ValueError('source task binding requires an absolute project root')
            navigation = task_navigation(root, task_ids=[binding['task_id']], summary_chars=256,
                                         progress_chars=64, limit=1, max_chars=4096)
        node, revision = self.bind_source()
        worker=dict(identity=c['source_worker'],task='handoff active training',branch=git(ROOT,'symbolic-ref','--short','HEAD'),
                    worktree=str(ROOT),output=str(self.folder))
        if not self.admission.reserve(worker,parent=None,project=self.scope[0],mission=self.scope[1],
                                      cycle=c['cycle'],tokens=c['reservation'],budget=None,final_reserve=0):
            raise RuntimeError('source already claimed; reconcile original turn')
        schema=dict(type='object',properties={k:{'type':'string'} for k in ('action','next_task','reason')},
                    required=['action','next_task','reason'],additionalProperties=False)
        schema['properties']['action']['enum'] = ['retire', 'continue']
        known_usage=None
        returned=False
        sent=False
        try:
            with closing(AppServer(self.profile['command'],ROOT,self.profile['timeout_seconds'])) as server:
                with self.admission.store.transaction() as db:
                    snapshot = read_view_snapshot(db, self.graph)
                snapshot.update(registry_view(snapshot,c['catalog']))
                packet = compile_packet(snapshot, focus=[node], role='primary')
                mode=c.get('source_context','full')
                context_text=source_context(packet,mode)
                if navigation is not None:
                    context_text += '\nDerived task navigation (advisory):\n' + json.dumps(
                        navigation, ensure_ascii=False, separators=(',', ':'))
                prompt=('You are assessing a possible handoff for the focused external training attempt. '
                        'The original producer owns this job. Inspect the mission constraints, open questions '
                        'and evidence. Choose continue if there is useful immediate work in scope, and describe '
                        'that work. Choose retire only if progress on this endpoint requires external evidence; '
                        'in that case identify the next CPU-only decision and the evidence it needs. '
                        'Preserve open work and do not launch another job. In contract_field_refs each key has '
                        'the exact contract value of the named field. contract_list_refs maps a list field and '
                        'zero-based position to the field containing its exact item.\n'+context_text)
                sent=True
                identity,answer,receipt=server.run(c['model'],prompt,schema,ROOT,
                    start_fence=start_fence(self.admission.store,*self.scope,bound_revision=revision))
                returned=True
                usage=receipt.get('usage') or {}
                known_usage=(usage.get('total') or {}).get('totalTokens')
                source=identity['context_id']
                source_record = dict(native=receipt,answer=answer,process=process_identity(server.process.pid),
                                     context=dict(basis=packet['basis'], state_sha256=packet['state_sha256'],
                                                  role=packet['role'], focus=packet['focus'],mode=mode,
                                                  input_bytes=len(context_text.encode()),
                                                  input_sha256=hashlib.sha256(context_text.encode()).hexdigest()))
                if navigation is not None:
                    source_record['context']['task_navigation'] = dict(
                        project_root=navigation['project_root'], task_id=navigation['tasks'][0]['id'],
                        snapshot=navigation['snapshot'])
                if answer['action'].strip().lower()!='retire':
                    atomic_json(self.folder/'source.json', source_record)
                    raise RuntimeError('source declined physical retirement')
                contract=dict(successor_context_version=4,basis=list(packet['basis']),task='wait for reviewed endpoint',
                    worktree=str(ROOT),commit=git(ROOT,'rev-parse','HEAD'),nodes=[node],completed=['adopted live producer identity'],
                    external_jobs=[self.attempt_ref['claim']],evidence=[self.attempt_ref['request_sha256']],
                    unresolved=['formal outcome and independent limitations'],next_task=answer['next_task'],
                    wake_condition='original job exited successfully and original critic receipt verified',target_role='primary')
                if packet.get('followup_tasks'):
                    contract['followup_tasks_at_retirement'] = packet['followup_tasks']
                atomic_json(self.folder/'source.json', dict(source_record, continuation=contract))
                intent=self.outbox.prepare(source,contract)
                atomic_json(self.folder/'intent.json',dict(intent=intent,source=source))
                for _ in range(60):
                    permit=self.outbox.retirement_receipt(source,intent)
                    if permit:
                        break
                    time.sleep(1)
                else:
                    raise RuntimeError('no supervisor retirement acknowledgment')
                atomic_json(self.folder/'retirement.json',dict(permit=permit,alive=server.process.poll() is None,
                                                             boot=process_identity(os.getpid())['boot'],time_ns=time.monotonic_ns()))
            atomic_json(self.folder/'source-exit.json',dict(returncode=server.process.returncode,time_ns=time.monotonic_ns()))
            self.admission.settle(worker['identity'],known_usage,outcome='accepted')
        except Exception:
            if returned or not sent:
                self.admission.settle(worker['identity'],known_usage if returned else 0,
                                      outcome='insufficient' if returned else 'not_started')
            raise

    def source_stopped(self,source):
        r=read(self.folder/'source.json')
        return (r['native']['identity']['context_id']==source and r['process'] is not None
                and process_identity(r['process']['pid'])!=r['process'])

    def reviewer(self):
        try:
            return self._read_review()
        except ReviewSealError:
            raise
        except (OSError, ValueError, KeyError, TypeError) as error:
            # A released claim cannot produce a replacement artifact by polling.
            # Keep the original claim and let the host record the reconciliation.
            raise ReviewSealError(f'independent critic evidence unavailable: {error}') from error

    def dispatch_endpoint(self):
        """One trusted endpoint event; retries look up the original sealed execution."""
        c = self.c
        attempt = self.attempt()
        if (attempt['recorded_status'],attempt['returncode']) != ('awaiting-validation',0):
            raise TrainingEndpointError('endpoint review requires a successful registered exit')
        path = Path(c['comparison'])
        raw = path.read_bytes()
        comparison = json.loads(raw)
        if (comparison['claim'],comparison['owner']) != (self.attempt_ref['claim'],self.attempt_ref['owner']):
            raise TrainingEndpointError('endpoint evidence belongs to a different attempt')
        digest = hashlib.sha256(raw).hexdigest()
        revision = c.get('existing_contract_revision',1)
        approved = self.approved_contract(revision)
        # Prior releases used a project-wide watchdog key. A valid delivered
        # receipt is authoritative across that namespace transition.
        if self.reviewer() is not None:
            return 'dispatched'
        launch = c['endpoint_review']
        worker = launch['worker']
        if worker['identity'] != c['critic_worker']:
            raise ReviewSealError('endpoint worker differs from the bound critic')
        def dispatch(role,incident,sample):
            if role != 'critic':
                raise ValueError('unexpected endpoint dispatch role')
            target = Path(worker['output'])/'review.json'
            request = dict(comparison=str(path),source_sha256=digest,incidence=incident,
                           output=str(target),required_fields=['limitations','continuation_prompt'])
            request['contract'] = {field: approved[field] for field in
                                   ('acceptance','baselines','allowed_negative_results','experiment_protocol')}
            request['contract_source'] = dict(database=str(self.admission.store.path),
                table='mission_contract_versions',project=self.scope[0],mission=self.scope[1],
                revision=revision,sha256=c['contract_approval']['sha256'])
            outcome = run_endpoint_review(self.admission,worker,incident=incident,comparison_sha256=digest,
                contract_revision=revision,codex=launch['codex'],project=self.scope[0],mission=self.scope[1],
                cycle=self.attempt_ref['run_id'],primary=launch['primary'],budget=None,tokens=launch['reservation'],
                final_reserve=0,root=Path(worker['worktree']),basis={'input_version':digest,'artifacts':[]},
                request={},objective=launch['objective']+'\n'+session_input(request))
            if outcome:
                raise RuntimeError('endpoint critic did not finish successfully')
            return self.reconcile_review_dispatch(incident)
        sample = dict(event='completion_claim',goal_state='unfinished',external_block=False,active_consumer=False,
                      evidence_sha256=digest,mission=self.scope[1])
        observation = ResearchWatchdog(self.admission.store).observe(c['watchdog_project'],sample,dispatch=dispatch,
                                                            reconcile=self.reconcile_review_dispatch,
                    admission_gate=lambda db:dispatch_gate(db,self.scope,bound_revision=revision), detailed_wait=True)
        if isinstance(observation,dict):
            atomic_json(self.folder/'review-wait.json',dict(observation,attempt=self.attempt_ref,
                        contract_revision=revision,project=self.scope[0],mission=self.scope[1]))
            if observation['state'] == 'rate-limited':
                self.review_retry_at = observation['retry_at']
            return observation['state']
        return observation

    def reconcile_endpoint(self):
        """Recover a completed successor delivery without acquiring a model slot."""
        return self.consume_endpoint(lookup_only=True)

    def consume_endpoint(self, *, lookup_only=False):
        """Consume a sealed standalone endpoint event without inventing a retiring source."""
        reviewed = self.reviewer()
        if reviewed is None:
            return 'waiting-for-review'
        attempt = self.attempt()
        if (attempt['recorded_status'],attempt['returncode']) != ('awaiting-validation',0):
            raise TrainingEndpointError('standalone consumption requires a successful endpoint')
        revision = self.c.get('existing_contract_revision',1)
        approved = self.approved_contract(revision)
        opinion = reviewed['critic_review']
        key = sha(['endpoint-opinion/v1',*self.scope,revision,self.attempt_ref,self.c['critic_worker'],
                   opinion['incidence'],sha(opinion)])
        spec = dict(opinion_mission=self.scope[1],task='decide the next research task from the reviewed endpoint',
                    cycle=self.attempt_ref['run_id'],contract=approved['acceptance'],contract_revision=revision)
        if lookup_only:
            response = self.consumer.lookup_opinion_consumption(key,spec)
            if response is None:
                state = self.consumer.missing_receipt_state(key)
                if state != 'receipt-present':
                    return state
                response = self.consumer.lookup_opinion_consumption(key,spec)
                if response is None:
                    raise SuccessorReconciliationError('settled successor receipt disappeared')
        else:
            response = self.consumer.ensure_opinion_consumption(key,spec,opinion)
        if response is None:
            return self.consumer.pending_endpoint(key)
        if not self.consumer.verify_opinion_consumption(key,spec,opinion,response):
            raise SuccessorReconciliationError('standalone successor receipt failed verification')
        self.record_followup(key,revision,response)
        atomic_json(self.folder/'endpoint-consumption.json',dict(key=key,response=response,
                    contract_revision=revision,attempt=self.attempt_ref))
        if self.followup_adapter is not None:
            return dict(delivery='consumed',followup=self.advance_verified_task(key,revision))
        return 'consumed'

    def check_followup_deadline(self,key,revision):
        if time.time() >= self.c['deadline_epoch']:
            atomic_json(self.folder/'followup-status.json',dict(
                task=key,contract_revision=revision,state='observation-expired',
                recovery='reconcile the original task with the same execution adapter'))
            raise TimeoutError('follow-up observation window expired; original task retained')

    def advance_verified_task(self,key,revision):
        if self.followup_adapter is None:
            return
        while True:
            self.check_followup_deadline(key,revision)
            try:
                state = self._advance_followup_once(key,revision)
            except FollowupReconciliationRequired as error:
                state = 'execution-reconciliation-required'
                atomic_json(self.folder/'followup-status.json',dict(
                    task=key,contract_revision=revision,state=state,reason=str(error),
                    recovery='Inspect the original bound output and recover the execution receipt.'))
                return state
            status = dict(task=key,contract_revision=revision,state=state)
            retryable = state in ('pending','busy','retry-admission')
            if retryable:
                remaining = self.c['deadline_epoch'] - time.time()
                delay = max(0,min(remaining,max(1,self.c['poll_seconds'])))
                status['next_poll_epoch'] = time.time()+delay
            elif state == 'awaiting-authorization':
                status['recovery'] = ('Check the registered proposal against the approved mission, revision '
                                      'and executor policy. Resume the original task after a matching binding exists.')
            elif state == 'awaiting-contract-reconciliation':
                status['recovery'] = ('Recover the approved contract binding from the original successor receipt '
                                      'before submitting this task.')
            elif state == 'unverified':
                status['recovery'] = 'reconcile original execution evidence before acceptance'
            atomic_json(self.folder/'followup-status.json',status)
            if not retryable:
                return state
            time.sleep(delay)

    def _advance_followup_once(self,key,revision):
        with self.admission.store.transaction() as db:
            state = dispatch_gate(db,self.scope,bound_revision=revision)
        if state is None:
            adapter = self.followup_adapter
            def authorize(proposal):
                approval = self.c['contract_approval']
                expected = dict(project=self.scope[0],revision=revision,approval=approval['id'],
                                contract_sha256=approval['sha256'])
                if (proposal['task'] != key or proposal['mission'] != self.scope[1] or
                        proposal.get('contract') != expected):
                    return None
                return adapter.authorize_followup(proposal)

            def submit(task,proposal,binding):
                # Only a short, idempotent local submit/lookup runs under this fence.
                # Adapters return None for pending work; verification runs outside it.
                with start_fence(self.admission.store,*self.scope,bound_revision=revision):
                    self.check_followup_deadline(key,revision)
                    return adapter.ensure_followup(task,proposal,binding)
            fenced = SimpleNamespace(authorize_followup=authorize,
                                     ensure_followup=submit,verify_followup=adapter.verify_followup,
                                     lookup_followup=getattr(adapter,'lookup_followup',None))
            handoff = ResearchHandoff(self.c['catalog'])
            with closing(handoff.db):
                try:
                    state = handoff.advance_followup(key,fenced)
                except MissionStartDenied:
                    with self.admission.store.transaction() as db:
                        state = dispatch_gate(db,self.scope,bound_revision=revision) or 'retry-admission'
        return state

    def record_followup(self,key,revision,response):
        handoff = ResearchHandoff(self.c['catalog'])
        with closing(handoff.db):
            approval = self.c['contract_approval']
            handoff.record_verified_followup(key,self.scope[1],'endpoint:'+key,response,
                contract=dict(project=self.scope[0],revision=revision,approval=approval['id'],
                              contract_sha256=approval['sha256']))

    def verify_successor_delivery(self,key,session,contract,response):
        spec = self.spec(key)
        revision = spec['contract_revision']
        if session != response.get('consumer_session') or revision != contract['basis'][0]:
            return False
        opinion = self.evidence(spec)['critic_review']
        if not self.consumer.verify_opinion_consumption(key,spec,opinion,response):
            return False
        self.record_followup(key,revision,response)
        return True

    def reconcile_retired_followup(self):
        """Recover the task from an acknowledged native successor, with no new invocation."""
        marker = self.folder/'intent.json'
        if marker.exists():
            binding = read(marker)
        else:
            # A source can die after SQLite commits prepare and before publishing
            # the marker. Only look up its existing row; this observer never prepares one.
            source_path = self.folder/'source.json'
            if not source_path.exists():
                return 'waiting-for-source'
            source = read(source_path)['native']['identity']['context_id']
            with read_transaction(self.admission.store.path) as db:
                existing = db.execute('SELECT intent FROM mission_continuations WHERE project=? AND mission=? AND source=?',
                                      (*self.scope,source)).fetchone()
            if existing is None:
                return 'waiting-for-source'
            binding = dict(source=source,intent=existing['intent'])
        key = binding['intent']
        with read_transaction(self.admission.store.path) as db:
            row = db.execute("""SELECT source,session,contract,state,receipt,supervisor
                FROM mission_continuations WHERE project=? AND mission=? AND intent=?""",
                (*self.scope,key)).fetchone()
        if row is None or row['source'] != binding['source']:
            raise SuccessorReconciliationError('continuation owner or source differs')
        contract = json.loads(row['contract'])
        if self.attempt_ref['claim'] not in contract['external_jobs']:
            raise SuccessorReconciliationError('continuation references another external job')
        if row['state'] == 'prepared' and row['supervisor'] is None:
            return 'waiting-for-original-receipt'
        if row['supervisor'] != self.c['supervisor']:
            raise SuccessorReconciliationError('continuation owner or source differs')
        if row['state'] != 'consumed':
            return 'waiting-for-original-receipt'
        response = json.loads(row['receipt'])
        if not self.verify_successor_delivery(key,row['session'],contract,response):
            raise SuccessorReconciliationError('historical successor receipt failed verification')
        if self.followup_adapter is not None:
            return dict(delivery='consumed',followup=self.advance_verified_task(key,contract['basis'][0]))
        return 'consumed'

    def await_retired_followup(self):
        """Observe the original receipt without launching a successor or a critic."""
        while True:
            result = self.reconcile_retired_followup()
            if result not in ('waiting-for-source','waiting-for-original-receipt'):
                return result
            remaining = self.c['deadline_epoch'] - time.time()
            if remaining <= 0:
                raise TimeoutError(f'{result}; original continuation retained')
            time.sleep(min(remaining,max(1,self.c['poll_seconds'])))

    def reconcile_review_dispatch(self, incident):
        """Watchdog lookup for a completed critic whose delivery ACK was lost."""
        return self._read_review(expected_incident=incident)

    def _read_review(self, *, expected_incident=None):
        with read_transaction(self.admission.store.path) as db:
            row=db.execute('SELECT * FROM agent_claims WHERE identity=?',(self.c['critic_worker'],)).fetchone()
            if row is None or not row['released']:
                return None
            if (row['project'],row['mission'],row['cycle'],row['outcome'])!=(*self.scope,self.attempt_ref['run_id'],'accepted'):
                raise ValueError('independent critic binding or terminal outcome changed')
            binding = json.loads(row['binding'])
            worker = self.c.get('endpoint_review', {}).get('worker', {})
            if 'expected_head' in worker and (not binding.get('head') or binding['head'] != worker['expected_head']):
                raise ReviewSealError('independent critic checkout differs from the specified commit')
            target=Path(binding['output'])/'review.json'
            review_bytes = target.read_bytes()
            process = json.loads(row['process_record'] or '{}')
            seal = process.get('accepted_artifact')
            if seal != dict(name=target.name, sha256=hashlib.sha256(review_bytes).hexdigest()):
                raise ReviewSealError('independent critic receipt lacks matching accepted content digest')
            revision = process.get('contract_revision')
            if type(revision) is not int or revision != self.c.get('existing_contract_revision', 1):
                raise ReviewSealError('independent critic receipt has missing or stale contract revision')
            review=json.loads(review_bytes)
            data=Path(self.c['comparison']).read_bytes()
            if review['source_sha256']!=hashlib.sha256(data).hexdigest():
                raise ValueError('critic reviewed a different comparison')
            comparison=json.loads(data)
            if (comparison['claim'],comparison['owner'])!=(self.attempt_ref['claim'],self.attempt_ref['owner']):
                raise ValueError('comparison does not belong to this attempt')
            if expected_incident is not None:
                if review['incidence'] != expected_incident:
                    raise ValueError('different watchdog incident in sealed review')
                return dict(incident=expected_incident,execution_id=row['identity'],artifact=str(target))
            record=db.execute('SELECT role,receipt FROM research_dispatch WHERE project=? AND incident=?',
                              (self.c['watchdog_project'],review['incidence'])).fetchone()
            if record is None or not record['receipt']:
                return None
            delivery=json.loads(record['receipt'])
            if record['role']!='critic' or delivery['execution_id']!=row['identity'] or Path(delivery['artifact'])!=target:
                raise ValueError('incorrect critic execution receipt')
        return dict(critic_review=review,endpoint_comparison=comparison)

    def wake_ready(self,contract):
        attempt=self.attempt()
        if attempt['recorded_status'] in ('running','claimed'):
            return False
        if attempt['recorded_status']!='awaiting-validation' or attempt['returncode']!=0:
            raise TrainingEndpointError(f"training ended with status={attempt['recorded_status']} returncode={attempt['returncode']}")
        if contract['basis'][0] != self.c.get('existing_contract_revision',1):
            raise SuccessorReconciliationError('endpoint producer revision differs from the waiting intent')
        if self.reviewer() is not None:
            return True
        if 'endpoint_review' not in self.c or not Path(self.c['comparison']).is_file():
            return False
        # Each host is bound to one attempt. Keep checking sealed deliveries
        # above, but let the watchdog's own quota window expire before re-entry.
        if time.time() < self.review_retry_at:
            return False
        delivery = self.dispatch_endpoint()
        return delivery == 'dispatched' and self.reviewer() is not None

    def approved_contract(self, revision):
        with self.admission.store.transaction() as db:
            row = db.execute("""SELECT body,approval FROM mission_contract_versions
                WHERE project=? AND mission=? AND revision=?""", (*self.scope,revision)).fetchone()
        approved = self.c['contract_approval']
        if row is not None:
            body = json.loads(row['body'])
            if (row['approval'] == approved['id'] and hashlib.sha256(row['body'].encode()).hexdigest()
                    == approved['sha256'] and body == self.c['contract']):
                return body
        raise SuccessorReconciliationError('supervisor contract differs from the approved mission revision')

    def evidence(self,spec):
        reviewed=self.reviewer()
        if reviewed is None:
            raise ValueError('critic evidence unavailable')
        evidence = dict(reviewed,mission_contract=self.approved_contract(spec['contract_revision']),attempt=self.attempt_ref)
        handoff = spec.get('handoff',{})
        if handoff.get('citable_graph_evidence'):
            for index,node in enumerate(handoff['graph_changes']['nodes']):
                if node['kind'] == 'evidence':
                    evidence[f"graph:{node['revision']}:{node['id']}"] = {
                        'pointer':f'/contract/handoff/graph_changes/nodes/{index}'}
        return evidence

    def successor_graph_changes(self, intent, basis, *, include_provenance=False):
        # Graph events are append-only. Pin just the upper bound so a later
        # receipt check reconstructs the identical input without storing it twice.
        with self.admission.store.transaction() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS successor_graph_bounds (
                project TEXT, mission TEXT, intent TEXT, graph_revision INTEGER NOT NULL,
                PRIMARY KEY(project,mission,intent))""")
            db.execute("""CREATE TABLE IF NOT EXISTS successor_graph_seals (
                project TEXT, mission TEXT, intent TEXT, events_sha256 TEXT NOT NULL,
                PRIMARY KEY(project,mission,intent))""")
            if 'events_sha256' in {row[1] for row in db.execute('PRAGMA table_info(successor_graph_bounds)')}:
                conflict = db.execute("""SELECT 1 FROM successor_graph_bounds b JOIN successor_graph_seals s
                    USING(project,mission,intent) WHERE b.events_sha256 != s.events_sha256 LIMIT 1""").fetchone()
                if conflict:
                    raise SuccessorReconciliationError('conflicting successor graph seals during migration')
                db.execute("""INSERT OR IGNORE INTO successor_graph_seals SELECT project,mission,intent,events_sha256
                    FROM successor_graph_bounds WHERE events_sha256 IS NOT NULL""")
                db.execute('ALTER TABLE successor_graph_bounds DROP COLUMN events_sha256')
            db.execute("""INSERT OR IGNORE INTO successor_graph_bounds(project,mission,intent,graph_revision)
                SELECT ?,?,?,coalesce(max(revision),0) FROM mission_graph_events
                WHERE project=? AND mission=?""", (*self.scope,intent,*self.scope))
            head, sealed_digest = db.execute("""SELECT graph_revision,events_sha256 FROM successor_graph_bounds
                LEFT JOIN successor_graph_seals USING(project,mission,intent)
                WHERE project=? AND mission=? AND intent=?""", (*self.scope,intent)).fetchone()
            if head < basis[1]:
                raise SuccessorReconciliationError('graph history precedes the retirement revision')
            changes = []
            events_hash = hashlib.sha256()
            for revision, contract_revision, node, kind, payload in db.execute("""
                    SELECT revision,contract_revision,node,kind,payload FROM mission_graph_events
                    WHERE project=? AND mission=? AND revision>? AND revision<=? ORDER BY revision""",
                    (*self.scope,basis[1],head)):
                events_hash.update(json.dumps([revision,contract_revision,node,kind,payload],
                                             separators=(',', ':')).encode())
                data = json.loads(payload)
                entry = dict(revision=revision, contract_revision=contract_revision, id=node,
                             kind=kind, summary=data['summary'], links=data['links'])
                if include_provenance:
                    for field in ('source', 'action'):
                        if data.get(field) is not None:
                            entry[field] = data[field]
                changes.append(entry)
            if len(changes) != head-basis[1]:
                raise SuccessorReconciliationError('incomplete successor graph history')
            checksum = events_hash.hexdigest()
            if sealed_digest is None:
                db.execute("""INSERT INTO successor_graph_seals(project,mission,intent,events_sha256)
                    VALUES(?,?,?,?)""", (*self.scope,intent,checksum))
            elif sealed_digest != checksum:
                raise SuccessorReconciliationError('sealed successor graph history changed')
        return dict(since=basis[1],through=head,nodes=changes)

    def spec(self, intent):
        with self.admission.store.transaction() as db:
            row = db.execute("""SELECT contract FROM mission_continuations
                WHERE project=? AND mission=? AND intent=?""", (*self.scope,intent)).fetchone()
        if row is None:
            raise ValueError('missing bound continuation')
        contract = json.loads(row['contract'])
        spec = dict(opinion_mission=self.scope[1],task='continue independently reviewed training',
                    cycle=self.c['cycle'],contract=self.approved_contract(contract['basis'][0])['acceptance'],
                    contract_revision=contract['basis'][0])
        # Existing intent receipts commit to the original packet digest.
        version = contract.get('successor_context_version')
        if version is not None:
            if type(version) is not int or version not in (1,2,3,4):
                raise ValueError('unsupported successor context version')
            spec['handoff'] = {key:contract[key] for key in
                ('basis','nodes','completed','unresolved','next_task','evidence','worktree','commit','external_jobs')}
            if version >= 2:
                spec['handoff']['graph_changes'] = self.successor_graph_changes(
                    intent, contract['basis'], include_provenance=version >= 3)
            if version >= 4:
                spec['handoff']['citable_graph_evidence'] = True
            if 'followup_tasks_at_retirement' in contract:
                spec['handoff']['followup_tasks_at_retirement'] = contract['followup_tasks_at_retirement']
        return spec

    def ensure_session(self,intent,project,mission,source,contract):
        if (project,mission)!=self.scope or not self.wake_ready(contract):
            raise RuntimeError('endpoint no longer ready')
        spec=self.spec(intent)
        if spec['contract_revision'] != contract['basis'][0]:
            raise ValueError('supervisor configuration differs from the continuation contract revision')
        response=self.consumer.ensure_opinion_consumption(intent,spec,self.evidence(spec)['critic_review'])
        if response is None:
            raise SuccessorReconciliationError('original successor invocation requires reconciliation')
        return response['consumer_session']

    def lookup_session(self, intent):
        response = self.consumer.lookup_opinion_consumption(intent, self.spec(intent))
        return response['consumer_session'] if response is not None else None

    def registered_intent(self):
        path = self.folder/'source.json'
        if not path.exists():
            return None
        record = read(path)
        source = record['native']['identity']['context_id']
        with self.admission.store.transaction() as db:
            row = db.execute("""SELECT intent,contract FROM mission_continuations
                WHERE project=? AND mission=? AND source=?""", (*self.scope, source)).fetchone()
        if row is None:
            contract = record.get('continuation')
            if not contract or record['answer']['action'].strip().lower() != 'retire' or not self.source_stopped(source):
                return None
        else:
            contract = json.loads(row['contract'])
        if contract['external_jobs'] != [self.attempt_ref['claim']] or contract['evidence'] != [self.attempt_ref['request_sha256']]:
            raise ValueError('unexpected source continuation binding')
        if row is None:
            return self.outbox.prepare(source, contract)
        return row['intent']

    def serve(self):
        deadline=self.c['deadline_epoch']
        intent = None
        while time.time()<deadline:
            status=dict(service=process_identity(os.getpid()),at=time.time(),state='waiting-for-source')
            if intent is None:
                intent = self.registered_intent()
                if intent:
                    self.outbox.arm(intent,self.c['supervisor'])
            if not intent:
                source_path = self.folder/'source.json'
                if source_path.exists():
                    record = read(source_path)
                    answer, native = record['answer'], record['native']
                    if (answer.get('action') == 'continue' and native.get('status') == 'completed'
                            and native.get('response_sha256') == sha(answer)
                            and self.source_stopped(native['identity']['context_id'])):
                        status.update(state='source-reconciliation-required',
                                      source=native['identity']['context_id'],decision='continue',
                                      next_task=answer['next_task'],reason=answer['reason'])
                        atomic_json(self.folder/'service.json',status)
                        return
                error_path = self.folder/'source-error.json'
                if error_path.exists():
                    status.update(state='source-reconciliation-required', error=read(error_path))
                    atomic_json(self.folder/'service.json', status)
                    return
            if intent:
                try:
                    state=self.outbox.advance(intent,self)
                    if state=='claimed':
                        r=self.consumer.lookup_opinion_consumption(intent,self.spec(intent))
                        if r is None:
                            raise ReviewSealError('claimed successor lacks an authenticated consumption receipt')
                        self.outbox.consume(intent,r['consumer_session'],r,self.verify_successor_delivery)
                        state='consumed'
                except SuccessorReconciliationError as error:
                    self.outbox.record_incident(intent,self.c['supervisor'],reason=str(error),
                        recovery='Verify the approved contract and reconcile the original native invocation.',
                        evidence=intent)
                    status.update(intent=intent,state='successor-reconciliation-required',reason=str(error))
                    atomic_json(self.folder/'service.json',status)
                    return
                except TrainingEndpointError as error:
                    self.outbox.record_incident(intent,self.c['supervisor'],reason=str(error),
                        recovery='Reconcile the pinned attempt and its failure evidence before planning recovery.',
                        evidence=self.attempt_ref['claim'])
                    status.update(intent=intent,state='training-reconciliation-required',reason=str(error))
                    atomic_json(self.folder/'service.json',status)
                    return
                except ReviewSealError as error:
                    self.outbox.record_incident(intent,self.c['supervisor'],reason=str(error),
                        recovery='Reconcile the original accepted bytes or bind a separately authenticated review.',
                        evidence=self.c['critic_worker'])
                    status.update(intent=intent,state='review-reconciliation-required',reason=str(error))
                    atomic_json(self.folder/'service.json',status)
                    return
                status.update(intent=intent,state=state)
                if state=='consumed':
                    response=self.consumer.lookup_opinion_consumption(intent,self.spec(intent))
                    atomic_json(self.folder/'successor.json',dict(response=response,
                        native=json.loads(self.consumer._receipt(intent)['native']),attempt=self.attempt(),
                        reviewed=self.reviewer(),time_ns=time.monotonic_ns()))
                    atomic_json(self.folder/'service.json',status)
                    if self.followup_adapter is not None:
                        result = self.reconcile_retired_followup()
                        status['followup'] = result['followup']
                        atomic_json(self.folder/'service.json',status)
                    return
            interval = 1 if status['state']=='waiting-for-source' else self.c['poll_seconds']
            now = time.time()
            if status['state'] == 'armed' and self.review_retry_at > now:
                status.update(wait_reason='critic-rate-limited', review_retry_at=self.review_retry_at)
                interval = min(interval, self.review_retry_at - now)
            atomic_json(self.folder/'service.json',status)
            time.sleep(min(interval,max(0,deadline-time.time())))
        # Expiry ends this observer's responsibility. Preserve the continuation
        # for reconciliation and replace the obsolete live heartbeat on disk.
        expired = dict(service=process_identity(os.getpid()),at=time.time(),deadline_epoch=deadline,
                       state='observation-expired',intent=intent,
                       recovery='Reconcile the source, pinned job and original successor receipt before resuming supervision.')
        if self.review_retry_at:
            expired['review_retry_at'] = self.review_retry_at
        atomic_json(self.folder/'service.json',expired)
        raise TimeoutError('host observation window expired; reconcile retained intent')


def guard_service(folder,identity,command,deadline):
    """Restart a crashed service process within the original mission and retry budget."""
    latch = folder/'service-crashes.json'
    with try_owner_lock(folder/'service-guard.lock') as owner:
        if not owner:
            raise RuntimeError('service guard already active')
        while time.time()<deadline:
            if read_crash_state(latch,identity)['status']=='blocked':
                raise RuntimeError('service crash limit reached')
            # A restarted guard may inherit a live worker from its predecessor.
            # Probe the worker lock before spawning; the child checks it again.
            with try_owner_lock(folder/'service-worker.lock') as available:
                pass
            if not available:
                time.sleep(min(5,max(0,deadline-time.time())))
                continue
            code = subprocess.run(command).returncode
            if code == os.EX_TEMPFAIL:
                time.sleep(min(5,max(0,deadline-time.time())))
                continue
            if code not in (-signal.SIGKILL,-signal.SIGSEGV,-signal.SIGABRT):
                return code
            crash = record_crash(latch,identity,code)
            if crash['retry_seconds'] is None:
                raise RuntimeError('service crash limit reached')
            time.sleep(min(crash['retry_seconds'],max(0,deadline-time.time())))
    raise TimeoutError('service recovery deadline expired')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode',choices=['source','serve','dispatch_endpoint','consume_endpoint','reconcile_endpoint','reconcile_retired_followup','await_retired_followup'])
    parser.add_argument('config',type=Path)
    parser.add_argument('--config-sha256',help='require the original supervisor configuration across restarts')
    parser.add_argument('--followup-adapter',type=Path,help='trusted Python executor or pinned cpu-reproduction/v1 JSON policy')
    parser.add_argument('--followup-adapter-sha256',help='pin the approved executor bytes across retries')
    parser.add_argument('--guard',action='store_true',help='restart a crashed supervisor or retired follow-up observer within its deadline')
    parser.add_argument('--service-state-dir',type=Path,help='existing host runtime directory for worker locks and crash receipts')
    args=parser.parse_args()
    if args.followup_adapter_sha256 and not args.followup_adapter:
        parser.error('--followup-adapter-sha256 requires --followup-adapter')
    if args.followup_adapter and args.followup_adapter.suffix == '.json' and not args.followup_adapter_sha256:
        parser.error('CPU reproduction policies require --followup-adapter-sha256')
    folder=args.config.resolve().parent
    state_dir=args.service_state_dir.resolve(strict=True) if args.service_state_dir else folder
    config_bytes=args.config.read_bytes()
    config_digest=hashlib.sha256(config_bytes).hexdigest()
    if args.config_sha256 is not None and args.config_sha256 != config_digest:
        parser.error('supervisor configuration changed since selection')
    config=json.loads(config_bytes)
    if args.mode=='await_retired_followup':
        # The follow-up observer coexists with the original training supervisor.
        state_dir = state_dir/'retired-followup'
        state_dir.mkdir(mode=0o700,exist_ok=True)
    if args.guard:
        if args.mode not in ('serve','await_retired_followup'):
            parser.error('--guard requires serve or await_retired_followup')
        command=[sys.executable,str(Path(__file__).resolve()),args.mode,str(args.config.resolve())]
        if args.service_state_dir:
            command.extend(['--service-state-dir',str(args.service_state_dir.resolve(strict=True))])
        if args.followup_adapter:
            adapter = args.followup_adapter.resolve(strict=True)
            digest = args.followup_adapter_sha256 or hashlib.sha256(adapter.read_bytes()).hexdigest()
            command.extend(['--followup-adapter',str(adapter),'--followup-adapter-sha256',digest])
        identity=sha([config['project'],config['mission'],config['supervisor'],config['attempt'],command])
        # Retain the existing crash-budget identity while pinning the exact bytes
        # every child parses, including the adapter scope and admission settings.
        command.extend(['--config-sha256',config_digest])
        code=guard_service(state_dir,identity,command,config['deadline_epoch'])
        sys.exit(code if code>=0 else 128-code)
    lock = (try_owner_lock(state_dir/'service-worker.lock')
            if args.mode in ('serve','await_retired_followup') else nullcontext(True))
    try:
        with lock as owner:
            if not owner:
                sys.exit(os.EX_TEMPFAIL)
            host=TrainingHost(config,folder)
            if args.followup_adapter:
                host.followup_adapter = load_followup_adapter(args.followup_adapter,args.followup_adapter_sha256)
            result = getattr(host,args.mode)()
        if result is not None:
            print(result)
    except Exception as exc:
        atomic_json(folder/(args.mode+'-error.json'),dict(error=type(exc).__name__,detail=str(exc),at=time.time()))
        raise
