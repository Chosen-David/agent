"""Resolve mission experiment references against the host-selected training registry.

The registry owns mutable process and exit state. The graph retains immutable
attempt identities. Archived attempts never acquire a replacement's live status.
"""
import hashlib
import json
from pathlib import Path

from .core import read_transaction
from .experiment_catalog import fingerprint
from .research_handoff import retained_receipt


def read_attempt(database, claim, owner):
    with read_transaction(database) as db:
        return _resolve(db, claim, owner)


def _resolve(db, claim, owner):
    row = db.execute('SELECT * FROM training_claims WHERE claim=?', (claim,)).fetchone()
    if row is None:
        raise KeyError('training claim absent')
    current = row['owner'] == owner
    if not current:
        rows = db.execute("""SELECT previous FROM training_attempt_history WHERE claim=?
            AND json_extract(previous,'$.owner')=? LIMIT 2""", (claim,owner)).fetchall()
        if len(rows) != 1:
            raise ValueError('historical owner missing or ambiguous')
        row = json.loads(rows[0][0])
    if (row['claim'],row['owner']) != (claim,owner):
        raise ValueError('attempt identity differs from registry key')
    request = json.loads(row['request'])
    ref = dict(type='training-attempt/v1',claim=claim,owner=owner,run_id=request['run_id'],
               request_sha256=fingerprint(request))
    return dict(reference=ref,current=current,recorded_status=row['status'],returncode=row['rc'],
                host=row['host'],pid=row['pid'],child=row['child'],heartbeat=row['heartbeat'])


def bind_experiment(graph, database, *, node, summary, tests, basis, claim, owner):
    attempt = read_attempt(database,claim,owner)
    return graph.append(node,'experiment',summary,links={'tests':tests},basis=basis,
                        source=attempt['reference'])


def reconcile(snapshot, database):
    """Resolve only pinned references; any changed request invalidates the view."""
    with read_transaction(database) as db:
        return _observations(snapshot, db)


def registry_view(snapshot, database):
    """Project experiment observations and bound follow-ups from one catalog snapshot."""
    with read_transaction(database) as db:
        result = dict(experiment_observations=_observations(snapshot,db))
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='research_followup_contracts'").fetchone():
            rows = db.execute("""SELECT f.task,f.instruction,f.state,c.revision,r.receipt
                FROM research_followup_tasks f JOIN research_followup_contracts c ON f.task=c.task
                LEFT JOIN research_followup_results r ON r.task=f.task
                WHERE c.project=? AND f.mission=? ORDER BY f.rowid""",
                (snapshot['project'],snapshot['mission']))
            proposals = []
            for row in rows:
                task = dict(row)
                receipt = task.pop('receipt')
                result_ref = retained_receipt(receipt)
                if task['state'] == 'dispatched' and result_ref is None:
                    # The catalog commits the binding before the external submit.
                    # A lost acknowledgement and an unstarted job look identical here.
                    task.update(state='dispatch-intent',recorded_state='dispatched')
                if task['state'] == 'completed' and result_ref is None:
                    task.update(state='unverified', recorded_state='completed')
                if isinstance(receipt,str):
                    task['receipt_sha256'] = hashlib.sha256(receipt.encode()).hexdigest()
                    if isinstance(result_ref, dict):
                        reference = {k:result_ref[k] for k in ('path','sha256','scope','verifier',
                                     'json_sha256','binding_sha256','boot_id') if isinstance(result_ref.get(k),str)}
                        reference.update({k:result_ref[k] for k in ('producer_pid','host_pid','returncode')
                                          if type(result_ref.get(k)) is int})
                        task['result_reference'] = reference
                proposals.append(task)
            if proposals:
                result['followup_tasks'] = proposals
        return result


def _observations(snapshot, db):
    observations = {}
    for node in snapshot['nodes']:
        ref = node['source']
        if node['kind'] != 'experiment' or not isinstance(ref,dict) or ref.get('type') != 'training-attempt/v1':
            continue
        observed = _resolve(db,ref['claim'],ref['owner'])
        if observed['reference'] != ref:
            raise ValueError('training attempt no longer matches pinned request')
        observations[node['id']] = observed
    return observations


def exit_observation_id(reference):
    return 'exit-' + fingerprint(reference)


def observe_exit(graph, database, node):
    """Record one operational terminal observation; scientific validation stays separate."""
    snapshot = graph.snapshot()
    experiment = next((item for item in snapshot['nodes'] if item['id'] == node), None)
    if not experiment or experiment['kind'] != 'experiment':
        raise ValueError('unknown experiment')
    ref = experiment['source']
    attempt = read_attempt(database, ref['claim'], ref['owner'])
    if attempt['reference'] != ref:
        raise ValueError('registered experiment identity changed')
    if not attempt['current'] and attempt['returncode'] is None:
        raise ValueError('superseded attempt lacks a confirmed exit')
    if attempt['recorded_status'] in ('running', 'claimed') or attempt['returncode'] is None:
        return None
    identity = exit_observation_id(ref)
    observation = dict(reference=ref, returncode=attempt['returncode'])
    source = json.dumps(observation, sort_keys=True)
    existing = next((item for item in snapshot['nodes'] if item['id'] == identity), None)
    if existing:
        if existing['links'] != {'observed_in': [node]} or existing['source'] != source:
            raise ValueError('conflicting recorded terminal observation')
        return existing['revision']
    summary = f"Registered attempt exited with code {attempt['returncode']}. Scientific validation pending."
    return graph.append(identity, 'evidence', summary, links={'observed_in': [node]},
                        basis=snapshot['basis'], source=source)


def late_exit_fixture(graph, node, revision):
    """Project only immutable graph events needed to replay this exit's index ordering."""
    snapshot = graph.snapshot()
    nodes = {item['id']: item for item in snapshot['nodes'] if item['revision'] <= revision}
    experiment = nodes[node]
    exit_event = nodes[exit_observation_id(experiment['source'])]
    if exit_event['revision'] != revision or exit_event['links'] != {'observed_in':[node]}:
        raise ValueError('exit event differs from observer receipt')
    prior = [item for item in nodes.values() if item['kind'] == 'evidence'
             and item['revision'] < revision and node in item['links'].get('observed_in', ())]
    if not prior:
        return None
    latest = max(prior, key=lambda item:item['revision'])
    return dict(schema='focused-exit-replay-input/v1', project=graph.scope[0], mission=graph.scope[1],
                basis=[exit_event['contract_revision'],revision], focus=[node],
                nodes=[experiment,latest,exit_event])


if __name__ == '__main__':
    import argparse
    import time
    from .core import Store
    from .mission_state import MissionGraph

    parser = argparse.ArgumentParser(description='Observe an existing bound attempt and persist its exit in the research graph.')
    for arg in ('ledger', 'catalog', 'project', 'mission', 'node'):
        parser.add_argument(arg)
    parser.add_argument('--late-exit-fixture-dir', type=Path,
                        help='existing directory for scoped CPU replay inputs when evidence predates exit')
    parser.add_argument('--replay-commits', nargs=2, metavar=('BASELINE','CANDIDATE'),
                        help='run CPU replay using these two trusted host-selected full Git commit IDs')
    args = parser.parse_args()
    if args.replay_commits:
        import re
        if (not args.late_exit_fixture_dir or len(set(args.replay_commits)) != 2 or
                not all(re.fullmatch('[0-9a-f]{40}', commit) for commit in args.replay_commits)):
            parser.error('replay requires a fixture directory and distinct full commit IDs')
    ledger = Path(args.ledger).resolve(strict=True)
    graph = MissionGraph(Store(ledger), args.project, args.mission)
    while True:
        try:
            revision = observe_exit(graph, args.catalog, args.node)
        except ValueError as error:
            if str(error) != 'stale mission basis':
                raise
        else:
            if revision is not None:
                receipt = dict(node=args.node, revision=revision)
                if args.late_exit_fixture_dir:
                    from .documents import atomic_json
                    fixture = late_exit_fixture(graph,args.node,revision)
                    if fixture is not None:
                        target = args.late_exit_fixture_dir / (fingerprint(fixture)+'.json')
                        atomic_json(target,fixture)
                        receipt['replay_input'] = str(target)
                        if args.replay_commits:
                            from scripts.replay_focused_exit import replay_packet
                            run_key = fingerprint([fingerprint(fixture), *args.replay_commits])
                            output = args.late_exit_fixture_dir / ('replay-'+run_key+'.json')
                            result = replay_packet(target,output,*args.replay_commits)
                            receipt.update(replay_output=str(output),baseline_exit=result['baseline']['returncode'],
                                           candidate_exit=result['candidate']['returncode'])
                print(json.dumps(receipt), flush=True)
                break
        time.sleep(30)
