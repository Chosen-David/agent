"""tmux-managed TASK.md supervision. Start is detached even inside another tmux.

Trusted host adapters are explicit Python files, never commands in TASK.md.
The generic backend verifies artifacts; it cannot invent a main AI/model backend.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from . import file_lock as fcntl
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import shlex
import shutil
import signal
import stat
import subprocess
import sys
import time
import uuid

from .core import ArtifactHandler, Engine, Store
from .scheduler import LocalScheduler, arm
from .crash_restart import read_crash_state, record_crash
from .external_json import ExternalJSONError, load_json
from .project_docs import (DocumentError, assert_ai_writable, guard_write_path,
                           regular_bytes)
from .task_manifest import (ReportingHandler, atomic_json, prepare, review,
                            TASK_SOURCE_LIMIT, validate_contract)

CODE_ROOT = Path(__file__).resolve().parents[1]
TMUX_SOCKET = 'agent-supervisors'
PLAN_INPUT_LIMIT = 16 * 1024 * 1024
CONFIG_INPUT_LIMIT = 1024 * 1024


class SupervisorInputError(ValueError):
    pass


@contextmanager
def _lock_file(path):
    """Keep a stable regular lock inode; reject special files before flock."""
    path = guard_write_path(path)
    if path.exists() and (path.is_symlink() or getattr(path.lstat(), 'st_file_attributes', 0) &
                          getattr(stat, 'FILE_ATTRIBUTE_REPARSE_POINT', 1024)):
        raise SupervisorInputError('supervisor lock must not be redirected')
    flags = os.O_CREAT | os.O_RDWR | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0)
    fd = os.open(path, flags, 0o666)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise SupervisorInputError('supervisor lock must be a regular file')
        opened, named = os.fstat(fd), path.lstat()
        if (opened.st_dev, opened.st_ino) != (named.st_dev, named.st_ino):
            raise SupervisorInputError('supervisor lock changed while opening')
        yield fd
    finally:
        # Closing also releases flock on body/locking errors and normal exit.
        # Never unlink/replace: other participating processes use this inode.
        os.close(fd)


def load_plan_input(path, root):
    try:
        plan = load_json(path, max_bytes=PLAN_INPUT_LIMIT)
        from .plan_review import current_inputs
        current_inputs(root, plan)
        return plan
    except (DocumentError, ExternalJSONError, OSError, ValueError) as exc:
        raise SupervisorInputError(str(exc)) from exc


def load_config_input(path, *, required=None):
    try:
        config = load_json(path, max_bytes=CONFIG_INPUT_LIMIT)
    except ExternalJSONError as exc:
        raise SupervisorInputError(str(exc)) from exc
    fields = {'run_id', 'project_root', 'state_dir', 'adapter', 'allow_legacy', 'session'}
    required = fields if required is None else set(required)
    if (not isinstance(config, dict) or not required <= set(config) <= fields
            or any(not isinstance(config[key], str) or not config[key]
                   for key in ('run_id', 'project_root', 'state_dir', 'session') if key in config)
            or ('adapter' in config and config['adapter'] is not None
                and (not isinstance(config['adapter'], str) or not config['adapter']))
            or ('allow_legacy' in config and type(config['allow_legacy']) is not bool)):
        raise SupervisorInputError('supervisor config has invalid structure')
    return config


def read_process_starttime(pid):
    """Return a process's start ticks from /proc/<pid>/stat, or None.

    Field 22 (starttime) is stable for the lifetime of a process, so a matching
    value disambiguates the live worker from a recycled PID that merely shares
    the number after a crash. Ticks are never converted: writer and reader store
    and compare the same raw field, so clock resolution cannot skew the check.
    """
    try:
        with open(f'/proc/{pid}/stat', 'rb') as handle:
            raw = handle.read()
    except (OSError, ValueError):
        return None
    # comm may contain arbitrary bytes, ')' and spaces. Only field 22 is ASCII.
    fields = raw.rsplit(b')', 1)[-1].split()
    if len(fields) < 20 or not fields[19].isdigit():
        return None
    return fields[19].decode('ascii')


def _proc_pid_namespace_matches():
    # NStgid lists PIDs from the procfs mount's namespace through nested ones.
    try:
        with open('/proc/self/status', 'rb') as handle:
            rows = [line.split()[1:] for line in handle if line.startswith(b'NStgid:')]
        return rows == [[str(os.getpid()).encode('ascii')]]
    except (OSError, ValueError):
        return False


def validate_live_snapshot(live):
    """Validate the worker-owned heartbeat before status code uses its fields."""
    if (not isinstance(live, dict)
            or not isinstance(live.get('run_id'), str) or not live['run_id']
            or not isinstance(live.get('session'), str) or not live['session']
            or type(live.get('pid')) is not int or live['pid'] <= 0
            or type(live.get('heartbeat_at')) not in (int, float)
            or not math.isfinite(live['heartbeat_at'])
            or not isinstance(live.get('starttime'), str) or not live['starttime']):
        raise SupervisorInputError('supervisor live snapshot has invalid structure')
    return live


TMUX_CONF = Path(__file__).parent / 'tmux.conf'


def tmux(*args, check=True):
    # Load bundled tmux.conf (mouse, vi copy-pipe, 256color) if present;
    # fall back to /dev/null when running into an environment without the conf.
    conf = str(TMUX_CONF) if TMUX_CONF.is_file() else '/dev/null'
    return subprocess.run(['tmux', '-L', TMUX_SOCKET, '-f', conf, *args],
                          capture_output=True, text=True, check=check, timeout=10)


def load_backend(config, store, *, timer_hooks=None):
    root = config['project_root']
    if config.get('adapter'):
        spec = importlib.util.spec_from_file_location('agent_host_adapter', config['adapter'])
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        backend = module.build(root, store, config['run_id'])
    else:
        handler = ArtifactHandler(root)
        backend = {'handlers': {'verify_artifacts': handler},
                   'authorize': lambda plan, task, candidate: candidate is handler}
    if timer_hooks is not None:
        callbacks = {key: backend[key] for key in ('review_on_tick', 'research_on_tick') if key in backend}
        if 'observe_research' in backend:
            from .research_watchdog import ResearchWatchdog
            watchdog = ResearchWatchdog(backend['research_admission'].store)
            dispatch = backend['dispatch_research']
            def research_tick(run_id, event_id):
                observed = backend['observe_research'](run_id)
                return watchdog.observe(root, observed, dispatch=dispatch, reconcile=backend.get('lookup_research_dispatch'))
            callbacks['research_watchdog'] = research_tick
        if len(callbacks) == 1:
            timer_hooks.extend(callbacks.values())
        elif callbacks:
            def on_due(run_id, event_id):
                return {name: callback(run_id, event_id) for name, callback in callbacks.items()}
            timer_hooks.append(on_due)
    handlers = {name: ReportingHandler(h, root, backend.get('result_verifier')) for name, h in backend['handlers'].items()}
    authorize = backend['authorize']
    return (handlers, lambda plan, task, wrapper: authorize(plan, task, wrapper.handler),
            backend.get('maintain'), backend.get('result_verifier'), backend.get('plan_review_verifier'))



def submit_review(plan_path, project_root, state_dir, adapter, out):
    """Explicit host adapter submits one review, preserving revise/reject feedback.

    The adapter exposes build(root, store, run_id)['plan_review_session']; its
    ReviewSession authenticates callbacks for its declared same-main, independent or dual-model mode.
    No callable, model identity or module path is obtained from plan JSON.
    """
    from .plan_review import ReviewSession
    root = Path(project_root).resolve()
    state_dir = assert_ai_writable(root, state_dir)
    out = assert_ai_writable(root, out)
    plan = load_plan_input(plan_path, root)
    if not adapter:
        raise ValueError('explicit trusted host adapter required for plan review')
    spec = importlib.util.spec_from_file_location('agent_review_adapter', str(Path(adapter).resolve()))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    backend = module.build(str(root), Store(state_dir / 'review-host.sqlite'), plan['run_id'])
    session = backend.get('plan_review_session')
    if not isinstance(session, ReviewSession) or session.root != root:
        raise ValueError('host must supply an authenticated plan_review_session for its review mode')
    plan.pop('plan_review_receipt', None)
    receipt = session.submit(plan)
    plan['plan_review_receipt'] = receipt
    atomic_json(out, plan)
    single = receipt['schema_version'] == 'single-main-plan-review/v1'
    decision = receipt['review']['verdict']['decision']
    return {'status': 'self-checked' if single and decision == 'approve' else decision,
            **({'independent': False} if single else {}), 'plan': str(out),
            'request_id': receipt['request']['request_id'], 'cycle': receipt['request']['cycle'],
            'full_review': receipt['review']['full_review'], 'verdict': receipt['review']['verdict'],
            'authority': 'plan review only; not tool authorization or data acceptance'}


def publish(config, store, *, result_verifier=None, plan_review_verifier=None, **extra):
    report = review(store.snapshot(config['run_id']), config['project_root'], result_verifier, plan_review_verifier,
                    allow_legacy=config.get('allow_legacy') is True)
    report.update(updated_at=time.time(), **extra)
    atomic_json(Path(config['state_dir']) / 'progress.json', report)
    return report


class ManagedEngine(Engine):
    def __init__(self, config, *args, result_verifier=None, **kwargs):
        super().__init__(*args, project_root=config['project_root'],
                         allow_legacy=kwargs.pop('allow_legacy', config.get('allow_legacy') is True), **kwargs)
        self.config = config
        self.result_verifier = result_verifier

    def tick(self, run_id, event_id):
        # Re-read requirements before each dispatch; edits require explicit replan.
        snap = self.store.snapshot(run_id)
        validate_contract(snap['plan'], self.config['project_root'], check_adopted_advice=False)
        state = super().tick(run_id, event_id)
        publish(self.config, self.store, result_verifier=self.result_verifier,
                plan_review_verifier=self.plan_review_verifier, last_event=event_id)
        return state


def worker(config):
    if not os.environ.get('TMUX'):
        raise RuntimeError('managed supervisor must run inside tmux; use start')
    state_dir = assert_ai_writable(config['project_root'], config['state_dir'])
    # A DB has exactly one managed worker; duplicate starts cannot duplicate agents.
    with _lock_file(state_dir / 'worker.lock') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return 0
        if not _proc_pid_namespace_matches():
            raise RuntimeError('managed supervisor requires /proc in its PID namespace')
        store = Store(state_dir / 'state.sqlite')
        timer_hooks = []
        handlers, authorize, maintain, result_verifier, plan_review_verifier = load_backend(config, store, timer_hooks=timer_hooks)
        scheduler = LocalScheduler(store, wait_first_interval=bool(timer_hooks))
        engine = ManagedEngine(config, store, handlers, authorize, result_verifier=result_verifier,
                               plan_review_verifier=plan_review_verifier)
        service_id = 'tmux:' + uuid.uuid4().hex
        stopped = []
        signal.signal(signal.SIGTERM, lambda *_: stopped.append(True))
        signal.signal(signal.SIGINT, lambda *_: stopped.append(True))
        next_maintenance = 0
        monitor_id = 'local:' + config['run_id']
        try:
            while not stopped:
                scheduler.heartbeat(service_id)
                atomic_json(state_dir / 'live.json', {
                    'run_id': config['run_id'], 'session': config['session'],
                    'pid': os.getpid(), 'heartbeat_at': time.time(), 'service_id': service_id,
                    'starttime': read_process_starttime(os.getpid())})
                report = publish(config, store, result_verifier=result_verifier, plan_review_verifier=plan_review_verifier)
                if report['runtime_status'] == 'cancelled':
                    return 0
                if report['runtime_status'] == 'done' and not report['source_error']:
                    # Fresh artifact verification after restart and before final delivery.
                    with store.transaction() as db:
                        plan, state = store.load(db, config['run_id'])
                        engine._recheck_done(plan, state)
                        engine._summary(plan, state)
                        store.save(db, config['run_id'], state)
                    report = publish(config, store, result_verifier=result_verifier, plan_review_verifier=plan_review_verifier)
                    if report['all_reportable']:
                        scheduler.stop(monitor_id)
                        # Report validation does not recheck handler evidence changed
                        # across the monitor-stop boundary.
                        with store.transaction() as db:
                            plan, state = store.load(db, config['run_id'])
                            engine._recheck_done(plan, state)
                            engine._summary(plan, state)
                            store.save(db, config['run_id'], state)
                        monitor = store.snapshot(config['run_id'])['monitor']
                        report = publish(config, store, result_verifier=result_verifier, plan_review_verifier=plan_review_verifier, monitor=scheduler.read(monitor_id) if monitor else None)
                        if report['all_reportable']:
                            atomic_json(state_dir / 'final-report.json', report)
                            return 0
                try:
                    if time.monotonic() >= next_maintenance:
                        snap = store.snapshot(config['run_id'])
                        next_maintenance = time.monotonic() + snap['state'].get(
                            'next_check_seconds', snap['plan']['supervision']['min_seconds'])
                        # Trusted main-AI adapter submits/polls maintenance, must not block.
                        # It may diagnose failed nodes, reconcile evidence or version a new
                        # recovery chain within existing authorization, never reset budgets.
                        if maintain:
                            maintain(report)
                    snap = store.snapshot(config['run_id'])
                    if not report['source_error'] and snap['state']['status'] not in ('done', 'failed', 'cancelled'):
                        if not snap['monitor']:
                            receipt = arm(scheduler, config['run_id'])
                            atomic_json(state_dir / 'monitor.json', receipt)
                            if receipt['status'] != 'started':
                                raise RuntimeError(receipt['reason'])
                        scheduler.drain_once(engine, config['run_id'], on_due=timer_hooks[0] if timer_hooks else None)
                    # Failed/source-changed chains keep the owner alive for recovery;
                    # they never produce a success report or repeatedly run failed work.
                    publish(config, store, result_verifier=result_verifier, plan_review_verifier=plan_review_verifier, maintenance_available=maintain is not None)
                except Exception as exc:
                    publish(config, store, result_verifier=result_verifier, plan_review_verifier=plan_review_verifier, supervisor_error=f'{type(exc).__name__}: {exc}')
                    print(f'supervision error: {type(exc).__name__}: {exc}', flush=True)
                time.sleep(1)
            return 0
        finally:
            with store.transaction() as db:
                db.execute('DELETE FROM services WHERE id=?', (service_id,))
            guard_write_path(state_dir / 'live.json').unlink(missing_ok=True)


def guard(config_path):
    """Bound crashed-worker retries in the owned pane; keep all durable state."""
    if not os.environ.get('TMUX'):
        raise RuntimeError('guard requires tmux; use start')
    config = load_config_input(
        config_path, required={'run_id', 'project_root', 'state_dir'})
    assert_ai_writable(config['project_root'], config['state_dir'])
    crash_path=guard_write_path(Path(config['state_dir'])/'guard-failure.json')
    with guard_write_path(Path(config['state_dir']) / 'supervisor.log').open('a', buffering=1) as log:
        while True:
            if Store(Path(config['state_dir']) / 'state.sqlite').snapshot(config['run_id'])['state']['status'] == 'cancelled':
                return
            if read_crash_state(crash_path,config['run_id'])['status']=='blocked':
                # Remain locally observable without rebuilding potentially paid adapters.
                time.sleep(30)
                continue
            result = subprocess.run([sys.executable, '-m', 'agent_runtime.task_supervisor',
                                     '_worker', '--config', str(config_path)], cwd=CODE_ROOT,
                                    stdout=log, stderr=subprocess.STDOUT)
            if result.returncode == 0:
                return
            crash=record_crash(crash_path,config['run_id'],result.returncode)
            action=(f"restart in {crash['retry_seconds']} seconds" if crash['retry_seconds'] is not None else 'restart blocked')
            log.write(f"worker exit={result.returncode}; {action}; crash policy={crash['status']}\n")
            log.flush()
            if crash['retry_seconds'] is not None:time.sleep(crash['retry_seconds'])


def status(config):
    state_dir = Path(config['state_dir'])
    store = Store(state_dir / 'state.sqlite')
    snap = store.snapshot(config['run_id'])
    pane = tmux('list-panes', '-t', '=' + config['session'], '-F', '#{pane_dead}', check=False)
    live = {}
    try:
        live = validate_live_snapshot(
            load_json(state_dir / 'live.json', max_bytes=CONFIG_INPUT_LIMIT))
    except (OSError, ValueError):
        pass
    alive = (_proc_pid_namespace_matches()
             and pane.returncode == 0 and '0' in pane.stdout.splitlines()
             and live.get('run_id') == config['run_id']
             and live.get('session') == config['session']
             and 0 <= time.time() - live.get('heartbeat_at', 0) < 10
             and live.get('starttime') == read_process_starttime(live.get('pid')))
    monitor = snap['monitor']
    if monitor:
        monitor = LocalScheduler(store).read(monitor['id'])
    crash=read_crash_state(state_dir/'guard-failure.json',config['run_id'])
    return {'run_id': config['run_id'], 'session': config['session'],
            'live': alive, 'runtime_status': snap['state']['status'], 'monitor': monitor,
            'guard_blocked':crash['status']=='blocked','guard_crash_state':crash,
            'progress': str(state_dir / 'progress.json'),
            'final_report': str(state_dir / 'final-report.json') if (state_dir / 'final-report.json').exists() else None}


def _terminal_receipt(config, store, engine):
    """Revalidate a historical completion marker without dispatching any work."""
    receipt = status(config)
    if receipt['runtime_status'] == 'cancelled':
        receipt['status'] = 'cancelled'
        return receipt
    if not receipt['final_report']:
        return None
    with store.transaction() as db:
        plan, state = store.load(db, config['run_id'])
        if state['status'] != 'cancelled':
            engine._recheck_done(plan, state)
            engine._summary(plan, state)
            store.save(db, config['run_id'], state)
    report = publish(config, store, result_verifier=engine.result_verifier,
                     plan_review_verifier=engine.plan_review_verifier)
    # Verification callbacks/publication may have observed a cancellation.
    receipt = status(config)
    if receipt['runtime_status'] == 'cancelled':
        receipt['status'] = 'cancelled'
    elif report['all_reportable'] and receipt['runtime_status'] == 'done':
        report['monitor'] = receipt['monitor']
        atomic_json(Path(config['state_dir']) / 'final-report.json', report)
        receipt['status'] = 'completed'
    else:
        receipt['status'] = 'blocked'
        receipt['reason'] = 'previous final report failed fresh terminal verification; inspect progress.json'
    return receipt


def start(plan_path, project_root, state_dir, adapter=None, *, allow_legacy=False):
    if not shutil.which('tmux'):
        raise RuntimeError('tmux unavailable; supervisor was NOT started (no foreground fallback)')
    root = Path(project_root).resolve()
    state_dir = assert_ai_writable(root, state_dir)
    plan = load_plan_input(plan_path, root)
    if any(t['action'] == 'configure_host_action' or t['done_when'].get('configure_acceptance') for t in plan['tasks']):
        raise ValueError('draft only: main AI must configure actions, dependencies and acceptance first')
    state_dir.mkdir(parents=True, exist_ok=True)
    # Serialize start/configuration changes, separate from the lifetime worker lock.
    with _lock_file(state_dir / 'launch.lock') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        config = {'run_id': plan['run_id'], 'project_root': str(root), 'state_dir': str(state_dir),
                  'adapter': str(Path(adapter).resolve()) if adapter else None,
                  'allow_legacy': allow_legacy is True,
                  'session': 'agent-' + hashlib.sha256(str(state_dir).encode()).hexdigest()[:16]}
        config_path = state_dir / 'launch.json'
        if config_path.exists() and load_config_input(config_path) != config:
            raise ValueError('state directory bound to different configuration; use a new version')
        # Recheck every external snapshot that startup will consume before the
        # database, adapter, durable snapshots, or tmux session can be created.
        try:
            read_crash_state(state_dir / 'guard-failure.json', plan['run_id'])
        except ValueError as exc:
            if isinstance(exc, ExternalJSONError):
                raise
            raise SupervisorInputError(str(exc)) from exc
        source_bytes = regular_bytes(root, plan['task_source']['path'],
                                     max_bytes=TASK_SOURCE_LIMIT)
        if hashlib.sha256(source_bytes).hexdigest() != plan['task_source']['sha256']:
            raise ValueError('TASK.md changed during startup; reconcile before dispatch')
        # Keep an explicit revalidation hook at the mutation boundary, then let
        # current_inputs re-read and bind every file. A replacement immediately
        # after this check is therefore still observed before Store creation.
        validate_contract(plan, root)
        from .plan_review import current_inputs
        current_inputs(root, plan)
        store = Store(state_dir / 'state.sqlite')
        store.create(plan, project_root=root)
        # Backend code is selected only by this explicit host argument.
        handlers, authorize, _, result_verifier, plan_verifier = load_backend(config, store)
        from .plan_review import check_plan_review
        check_plan_review(plan, root, plan_verifier, allow_legacy=allow_legacy)
        atomic_json(state_dir / 'source-snapshot.json', {
            'sha256': plan['task_source']['sha256'], 'content': source_bytes.decode('utf-8'),
            'project_documents': plan.get('project_documents'),
            'guide_reviews': plan.get('guide_reviews'), 'advice_assessments': plan.get('advice_assessments')})
        atomic_json(config_path, config)
        existing = tmux('has-session', '-t', '=' + config['session'], check=False).returncode == 0
        engine = ManagedEngine(config, store, handlers, authorize, result_verifier=result_verifier,
                               plan_review_verifier=plan_verifier)
        receipt = _terminal_receipt(config, store, engine)
        if receipt is not None:
            atomic_json(state_dir / 'receipt.json', receipt)
            return receipt
        if not existing:
            guard_write_path(state_dir / 'final-report.json').unlink(missing_ok=True)
            guard_write_path(state_dir / 'live.json').unlink(missing_ok=True)
            command = 'exec ' + shlex.join([sys.executable, '-m', 'agent_runtime.task_supervisor',
                                           '_guard', '--config', str(config_path)])
            tmux('new-session', '-d', '-s', config['session'], '-c', str(CODE_ROOT), command)
        for _ in range(50):
            receipt = status(config)
            if receipt['runtime_status'] == 'cancelled' or receipt['final_report']:
                terminal = _terminal_receipt(config, store, engine)
                if terminal is not None:
                    receipt = terminal
                    break
            if receipt.get('guard_blocked'):
                receipt['status'] = 'blocked'
                receipt['reason'] = 'worker crash retry limit reached; explicit recovery required'
                break
            if (receipt['live'] and receipt['monitor'] and receipt['monitor']['live']
                    and receipt['monitor']['status'] == 'active'):
                receipt['status'] = 'started' if not existing else 'already_running'
                break
            time.sleep(.1)
        else:
            receipt['status'] = 'blocked'
            receipt['reason'] = 'no matching live monitor readback; inspect supervisor.log'
        atomic_json(state_dir / 'receipt.json', receipt)
        return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    p = sub.add_parser('prepare')
    p.add_argument('--task-file', help='canonical index or legacy TASK; defaults to project resolver')
    p.add_argument('--project-root', default='.')
    p.add_argument('--run-id', required=True)
    p.add_argument('--mode', choices=('auto', 'manual'), default='auto')
    p.add_argument('--authorization-reference', required=True)
    p.add_argument('--out', required=True)
    p.add_argument('--collaboration-mode', choices=('human', 'dual-ai'), default='human',
                   help='draft review protocol; human mode remains self-check, not human approval')
    p.add_argument('--lineage-id', help='stable logical requirement lineage across revisions')
    p.add_argument('--legacy-unprotected', action='store_true', help='explicit compatibility only; no main-review protection')
    p = sub.add_parser('start')
    p.add_argument('--plan', required=True)
    p.add_argument('--project-root', required=True)
    p.add_argument('--state-dir', required=True)
    p.add_argument('--adapter', help='explicit trusted Python host adapter with build(root, store, run_id)')
    p.add_argument('--legacy-unprotected', action='store_true', help='trusted compatibility opt-in; never for protected requirements')
    p = sub.add_parser('review')
    p.add_argument('--plan', required=True)
    p.add_argument('--project-root', required=True)
    p.add_argument('--state-dir', required=True)
    p.add_argument('--adapter', required=True, help='explicit trusted host build with plan_review_session')
    p.add_argument('--out', required=True)
    for command in ('status', 'cancel', '_guard', '_worker'):
        p = sub.add_parser(command)
        p.add_argument('--config', required=True)
        if command == 'cancel':
            p.add_argument('--reference', required=True)
    args = parser.parse_args()
    if args.command == 'prepare':
        plan = prepare(args.task_file or args.project_root, args.run_id, args.mode, args.authorization_reference,
                       review_required=not args.legacy_unprotected, lineage_id=args.lineage_id,
                       project_root=args.project_root,
                       review_schema=('dual-model-plan-review/v1' if args.collaboration_mode == 'dual-ai'
                                      else 'single-main-plan-review/v1'))
        atomic_json(args.out, plan)
        result = {'status': 'draft', 'plan': str(Path(args.out).resolve()), 'tasks': len(plan['tasks'])}
    elif args.command == 'review':
        result = submit_review(args.plan, args.project_root, args.state_dir, args.adapter, args.out)
    elif args.command == 'start':
        # CLI input errors must remain structured even on hosts without tmux.
        # start() repeats this check at the mutation boundary.
        load_plan_input(args.plan, Path(args.project_root).resolve())
        result = start(args.plan, args.project_root, args.state_dir, args.adapter, allow_legacy=args.legacy_unprotected)
    elif args.command == '_guard':
        guard(args.config)
        return
    else:
        config = load_config_input(args.config)
        if args.command == '_worker':
            sys.exit(worker(config))
        if args.command == 'cancel':
            Store(Path(config['state_dir']) / 'state.sqlite').cancel(config['run_id'], args.reference)
        result = status(config)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if result.get('status') == 'blocked':
        sys.exit(2)


if __name__ == '__main__':
    try:
        main()
    except (DocumentError, ExternalJSONError, OSError, SupervisorInputError, ValueError) as exc:
        print(json.dumps({'status': 'error', 'error': str(exc)}, ensure_ascii=False),
              file=sys.stderr)
        raise SystemExit(2)
