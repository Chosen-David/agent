"""Inspect two host-assigned research worktrees before admitting parallel writes."""
from contextlib import contextmanager, nullcontext
import argparse
import hashlib
import json
import os
import shutil
from pathlib import Path
import subprocess
from . import resource_governor
from .mission_outcomes import start_fence


@contextmanager
def reserved_native_turn(admission, identity, start_permission):
    """Release an unused claim only for failures before the transport may send."""
    attempted = False

    @contextmanager
    def send_fence():
        nonlocal attempted
        with start_permission:
            attempted = True
            yield

    try:
        yield send_fence()
    except Exception:
        if not attempted:
            admission.settle(identity,0,outcome='not_started')
        raise


def git(tree, *args):
    return subprocess.check_output(['git','-C',str(tree),*args],text=True).strip()


def inspect_workers(workers):
    if len(workers) not in (1,2):
        raise ValueError('expected one or two active production slots')
    records=[]
    for worker in workers:
        tree=Path(worker['worktree']).resolve(strict=True)
        output=Path(worker['output']).resolve()
        branch=git(tree,'symbolic-ref','--short','HEAD')
        if tree!=Path(git(tree,'rev-parse','--show-toplevel')).resolve() or branch!=worker['branch']:
            raise ValueError('worktree root or branch differs from task assignment')
        head = git(tree,'rev-parse','HEAD')
        if worker.get('expected_head',head) != head:
            raise ValueError('assigned worktree commit differs from expected revision')
        record=dict(worker,worktree=str(tree),output=str(output),head=head)
        for prior in records:
            if any(prior[k]==record[k] for k in ('identity','task','branch')):
                raise ValueError('duplicate worker, task or branch')
            for a in (tree,output):
                for b in (Path(prior['worktree']),Path(prior['output'])):
                    if a.is_relative_to(b) or b.is_relative_to(a):
                        raise ValueError('overlapping producer worktree or output ownership')
        records.append(record)
    return records


def _host_store_path():
    return Path.home() / ".local/share/chosen-agent-experiments/research.sqlite"


class Admission:
    """Shared host Store for cooperating launchers. Ambiguous claims stay reserved."""

    def __init__(self, store=None):
        if store is None:
            from .core import Store
            store = Store(_host_store_path())
        self.store = store
        with store.transaction() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS agent_claims (
                identity TEXT PRIMARY KEY, parent TEXT, project TEXT NOT NULL,
                cycle TEXT NOT NULL, binding TEXT NOT NULL, reserved INTEGER NOT NULL,
                used INTEGER, released INTEGER NOT NULL DEFAULT 0)""")

            if 'outcome' not in {r['name'] for r in db.execute('PRAGMA table_info(agent_claims)')}:
                db.execute('ALTER TABLE agent_claims ADD COLUMN outcome TEXT')

            if 'process_record' not in {r['name'] for r in db.execute('PRAGMA table_info(agent_claims)')}:
                db.execute('ALTER TABLE agent_claims ADD COLUMN process_record TEXT')

            resource_governor.migrate(db)

    def record_process(self, identity, record):
        with self.store.transaction() as db:
            changed = db.execute('UPDATE agent_claims SET process_record=? WHERE identity=? AND released=0',
                                 (json.dumps(record, sort_keys=True), identity))
            if changed.rowcount != 1:
                raise ValueError('worker claim no longer active')

    def reserve(self, worker, *, parent, project, cycle, tokens, budget, final_reserve,
                max_agents=2, max_spawns=4, mode="adaptive", cycle_budget=None, final=False, mission=None):
        """Limits come from the trusted launcher, never from the worker packet."""
        limits = (tokens, final_reserve, max_agents, max_spawns)
        if budget is not None or mission is None:
            limits += (budget,)
        if any(type(n) is not int or n < 0 for n in limits) or not max_agents:
            raise ValueError('invalid admission limits')
        if mode not in ('single', 'adaptive', 'manual'):
            raise ValueError('unknown scheduling mode')
        if parent is not None and (mode == 'single' or final):
            raise ValueError('worker outside authorized scheduling policy')
        if cycle_budget is not None and (type(cycle_budget) is not int or cycle_budget < 0):
            raise ValueError('invalid cycle budget')
        record = inspect_workers([worker])[0]
        binding = json.dumps(record, sort_keys=True)
        identity = record['identity']
        with self.store.transaction() as db:
            if mission is not None:
                # Authorization is persisted by the host, never supplied in a worker prompt.
                resource_governor.check(db, project, mission, 0, 0)
            prior = db.execute('SELECT * FROM agent_claims WHERE identity=?', (identity,)).fetchone()
            if prior:
                if (prior['project'], prior['cycle'], prior['parent'], prior['binding'],
                    prior['reserved'], prior['released'], prior['mission']) != (project, cycle, parent, binding, tokens, 0, mission):
                    raise ValueError('identity already used with another claim')
                return False
            active = db.execute('SELECT * FROM agent_claims WHERE released=0').fetchall()
            if len(active) >= max_agents:
                raise ValueError('managed host agent limit reached')
            if parent is not None:
                if not any(r['identity'] == parent and r['parent'] is None and
                           r['project'] == project and r['mission'] == mission and r['cycle'] == cycle for r in active):
                    raise ValueError('active primary in this cycle required')
                count = db.execute('SELECT COUNT(*) FROM agent_claims WHERE project=? AND cycle=? AND parent IS NOT NULL',
                                   (project, cycle)).fetchone()[0]
                if count >= max_spawns:
                    raise ValueError('cycle worker dispatch limit reached')
            for row in active:
                inspect_workers([json.loads(row['binding']), record])
            committed = db.execute('SELECT COALESCE(SUM(COALESCE(used,reserved)),0) FROM agent_claims WHERE project=?',
                                   (project,)).fetchone()[0]
            if budget is not None and mission is None and parent is not None and committed >= budget * 0.8:
                raise ValueError('soft budget reached; finish active work')
            protected = 0 if final else final_reserve
            if mission is not None:
                resource_governor.check(db, project, mission, tokens, protected)
            resource_governor.enforce_project(db, project, committed, tokens + protected)
            if budget is not None and committed + tokens + protected > budget:
                raise ValueError('project budget or final reserve exhausted')
            if cycle_budget is not None:
                cycle_used = db.execute(
                    'SELECT COALESCE(SUM(COALESCE(used,reserved)),0) FROM agent_claims WHERE project=? AND cycle=?',
                    (project, cycle)).fetchone()[0]
                if cycle_used + tokens + protected > cycle_budget:
                    raise ValueError('cycle budget or final reserve exhausted')
            db.execute('INSERT INTO agent_claims(identity,parent,project,cycle,binding,reserved,mission) VALUES(?,?,?,?,?,?,?)',
                       (identity, parent, project, cycle, binding, tokens, mission))
            return True

    def settle(self, identity, used, *, outcome="released"):
        """Unknown final usage conservatively retains the full reservation."""
        if outcome not in ('released', 'accepted', 'insufficient', 'not_started', 'failed'):
            raise ValueError('invalid terminal outcome')
        if used is not None and (type(used) is not int or used < 0):
            raise ValueError('invalid usage')
        with self.store.transaction() as db:
            row = db.execute('SELECT released,used,outcome FROM agent_claims WHERE identity=?', (identity,)).fetchone()
            if not row or row['released'] and (row['used'] != used or (row['outcome'] or 'released') != outcome):
                raise ValueError('unknown or conflicting settlement')
            db.execute('UPDATE agent_claims SET released=1,used=?,outcome=? WHERE identity=?', (used, outcome, identity))


def run_native_worker(admission, worker, *, codex, project, cycle, primary,
                      budget, tokens, final_reserve, root, basis, request, objective, validate_output, reconcile_failure=None, mission=None, artifact_name=None, contract_revision=None):
    """Run from the durable host, with an already admitted primary and trusted bindings."""
    from .handoff_basis import basis_context

    if not callable(validate_output):
        raise ValueError('host artifact validator required')
    if artifact_name is not None and (not isinstance(artifact_name, str) or
            Path(artifact_name).name != artifact_name or artifact_name in ('', '.', '..')):
        raise ValueError('expected an artifact filename in the worker output directory')
    if mission is not None and contract_revision is None:
        # Legacy callers bind the revision visible before assembling their packet.
        with admission.store.transaction() as db:
            contract_revision = db.execute(
                'SELECT max(revision) FROM mission_contract_versions WHERE project=? AND mission=?',
                (project, mission)).fetchone()[0]
    if contract_revision is not None and (not mission or type(contract_revision) is not int or contract_revision < 1):
        raise ValueError('positive contract revision requires a mission')
    packet = basis_context(root, basis, request)
    prompt = json.dumps({'task': worker['task'], 'objective': objective,
                         'worktree': worker['worktree'], 'output': worker['output'],
                         'basis': json.loads(packet['payload'])}, ensure_ascii=False)
    prompt_bytes = prompt.encode('utf-8')
    output = Path(worker['output']).resolve()
    tree = Path(worker['worktree']).resolve(strict=True)
    if not output.is_relative_to(tree):
        raise ValueError('native worker output must be inside its authorized worktree')
    from . import worker_preflight
    inspect_workers([worker])
    executable = shutil.which(str(codex))
    if not executable:
        raise FileNotFoundError(str(codex))
    codex = Path(executable).resolve(strict=True)
    mode = worker_preflight.check(admission.store, codex, tree, output,
                           set(worker.get('required_capabilities', ())), project=project)
    if mode == 'danger-full-access' and Path(admission.store.path).resolve() != _host_store_path().resolve():
        raise ValueError('trusted native workers require shared host admission')
    if not admission.reserve(worker, parent=primary, project=project, cycle=cycle,
                             budget=budget, tokens=tokens, final_reserve=final_reserve, mission=mission):
        raise ValueError('existing invocation requires reconciliation')
    event_path = output / 'codex-events.jsonl'
    identity = worker['identity']
    config = worker_preflight.CONFIG if mode == worker_preflight.MODE else []
    argv = [str(codex), *config, '-a', 'never', 'exec', '--json', '--sandbox', mode,
            '--disable', 'multi_agent', '--disable', 'multi_agent_v2', '-C', str(tree), '-']
    process = None
    try:
        output.mkdir(parents=True, exist_ok=True)
        if artifact_name is not None and os.path.lexists(output / artifact_name):
            raise FileExistsError('existing worker artifact requires reconciliation')
        with event_path.open('x') as events:
            fence = start_fence(admission.store,project,mission,bound_revision=contract_revision) if mission else nullcontext()
            with fence:
                if 'expected_head' in worker and git(tree,'rev-parse','HEAD') != worker['expected_head']:
                    raise PermissionError('worktree commit changed after admission')
                process = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=events, cwd=tree)
    except Exception:
        if process is None:
            admission.settle(identity, 0, outcome='not_started')
        raise
    # Interruption after spawn may leave external work running. Preserve its claim.
    record = {'prompt_utf8_bytes': len(prompt_bytes), 'prompt_sha256': hashlib.sha256(prompt_bytes).hexdigest(),
              'contract_revision': contract_revision, 'pid': process.pid, 'event_path': str(event_path), 'mode': mode,
              'boot': Path('/proc/sys/kernel/random/boot_id').read_text().strip()}
    # Keep the original PID incarnation for restart reconciliation.
    try:
        record['start_ticks'] = Path(f'/proc/{process.pid}/stat').read_text().rsplit(')', 1)[1].split()[19]
    except FileNotFoundError:
        pass
    admission.record_process(identity, record.copy())
    process.communicate(prompt_bytes)
    record['returncode'] = process.returncode
    from .token_usage import worker_turn_usage
    try:
        with event_path.open() as evidence:
            record['usage'] = worker_turn_usage(evidence)
            used = record['usage']['total_tokens']
    except (ValueError, OSError):
        used = None
    admission.record_process(identity, record.copy())
    if process.returncode:
        if reconcile_failure is not None and reconcile_failure(output, process.returncode) is True:
            admission.settle(identity, used, outcome='failed')
        return process.returncode
    try:
        if artifact_name is None:
            accepted = validate_output(output) is True
        else:
            artifact = output / artifact_name
            if artifact.resolve(strict=True).parent != output or artifact.is_symlink():
                raise ValueError('artifact outside bound output')
            body = artifact.read_bytes()
            accepted = validate_output(body) is True
            if accepted:
                admission.record_process(identity, dict(record, returncode=process.returncode,
                    accepted_artifact=dict(name=artifact_name, sha256=hashlib.sha256(body).hexdigest())))

    except Exception:
        admission.settle(identity, used, outcome='insufficient')
        raise
    admission.settle(identity, used, outcome='accepted' if accepted else 'insufficient')
    if not accepted:
        raise ValueError('native turn completed without an accepted artifact')
    return 0


def run_endpoint_review(admission, worker, *, incident, comparison_sha256, contract_revision, **launch):
    """Validate one comparison-bound endpoint review and seal the accepted bytes at production."""
    import re
    if not isinstance(incident, str) or not incident.strip():
        raise ValueError('endpoint review requires a watchdog incident')
    if not isinstance(comparison_sha256, str) or not re.fullmatch('[a-f0-9]{64}', comparison_sha256):
        raise ValueError('endpoint review requires a comparison digest')
    if type(contract_revision) is not int or contract_revision < 1 or not launch.get('mission'):
        raise ValueError('endpoint review requires a pinned mission contract')
    def valid(body):
        review = json.loads(body)
        limitations = review.get('limitations')
        next_task = review.get('continuation_prompt')
        return (review.get('source_sha256') == comparison_sha256 and review.get('incidence') == incident
                and isinstance(limitations, list) and bool(limitations)
                and all(isinstance(item, str) and item.strip() for item in limitations)
                and isinstance(next_task, str) and bool(next_task.strip()))
    return run_native_worker(admission, worker, artifact_name='review.json', validate_output=valid,
                             contract_revision=contract_revision, **launch)


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('assignments',type=Path)
    args=p.parse_args()
    print(json.dumps(inspect_workers(json.loads(args.assignments.read_bytes())),ensure_ascii=False,indent=2))
