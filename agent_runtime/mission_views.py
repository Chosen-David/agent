"""Compile agent and human research views from the same immutable read snapshot."""
import hashlib
import html
import json

from .mission_experiments import exit_observation_id


def _encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def read_view_snapshot(db, graph):
    """Read scientific state and the handoff registry in one caller-owned snapshot."""
    snapshot = graph.read_snapshot(db)
    tables = {r[0] for r in db.execute("""SELECT name FROM sqlite_master WHERE name IN
        ('mission_continuations','mission_continuation_incidents','native_opinion_receipts','native_opinion_pending','agent_claims')""")}
    if 'agent_claims' in tables:
        claims = [dict(identity=identity,cycle=cycle,reserved=reserved,settled=used,
                       state=outcome if released else 'active')
                  for identity,cycle,reserved,used,released,outcome in db.execute(
                      """SELECT identity,cycle,reserved,used,released,outcome FROM agent_claims
                         WHERE project=? AND mission=? ORDER BY rowid""",graph.scope)]
        if claims:
            snapshot['model_claims'] = claims
    if {'native_opinion_receipts','agent_claims'} <= tables:
        sessions = []
        for key, session, usage, reserved, settled in db.execute("""
                SELECT n.intent,json_extract(n.native,'$.identity.context_id'),
                       json_extract(n.native,'$.usage.total'),a.reserved,a.used
                FROM native_opinion_receipts n JOIN agent_claims a
                  ON a.identity='opinion-' || n.intent AND a.project=n.project AND a.mission=n.mission
                WHERE n.project=? AND n.mission=? ORDER BY n.rowid""",graph.scope):
            sessions.append(dict(intent=key,session=session,usage=json.loads(usage) if usage else None,
                                 reserved=reserved,settled=settled))
        if sessions:
            snapshot['opinion_sessions'] = sessions
    if {'native_opinion_receipts','native_opinion_pending'} <= tables:
        observations = [dict(intent=key,first_seen=at,state='receipt-present' if present else 'awaiting-receipt')
            for key,at,present in db.execute("""SELECT p.intent,p.first_seen,r.intent IS NOT NULL
                FROM native_opinion_pending p LEFT JOIN native_opinion_receipts r
                  ON (r.project,r.mission,r.intent)=(p.project,p.mission,p.intent)
                WHERE p.project=? AND p.mission=? ORDER BY p.first_seen,p.intent""",graph.scope)]
        if observations:
            snapshot['opinion_reconciliation'] = observations
    if 'mission_continuations' not in tables:
        return snapshot
    incidents = {}
    if 'mission_continuation_incidents' in tables:
        for intent, stage, at, detail in db.execute("""SELECT i.intent,i.stage,i.at,i.detail
                FROM mission_continuation_incidents i JOIN mission_continuations c ON i.intent=c.intent
                WHERE c.project=? AND c.mission=? ORDER BY i.rowid""", graph.scope):
            incidents.setdefault(intent, []).append(dict(stage=stage,at=at,**json.loads(detail)))
    handoffs = []
    for intent, source, state, supervisor, session, packed in db.execute("""
            SELECT intent,source,state,supervisor,session,contract FROM mission_continuations
            WHERE project=? AND mission=? ORDER BY rowid""", graph.scope):
        contract = json.loads(packed)
        handoffs.append(dict(intent=intent,source=source,state=state,supervisor=supervisor,
                             successor=session,basis=contract['basis'],nodes=contract['nodes'],
                             wake_condition=contract['wake_condition'],next_task=contract['next_task'],
                             incidents=incidents.get(intent,[])))
    if handoffs:
        snapshot['continuations'] = handoffs
    return snapshot


def _is_attempt_exit(experiment, evidence):
    ref = experiment.get('source')
    return (isinstance(ref, dict) and ref.get('type') == 'training-attempt/v1'
            and evidence['id'] == exit_observation_id(ref))


def compile_packet(snapshot, *, focus, role):
    if role not in {'primary', 'executor', 'critic'}:
        raise ValueError('unknown mission role')
    nodes = {node['id']: node for node in snapshot['nodes']}
    if any(node not in nodes for node in focus):
        raise ValueError('focus references an unknown node')
    selected = set(focus)
    if role == 'primary':
        frontier = set(snapshot['frontier'])
        selected.update(frontier)
        # Each open question needs its most recent experimental observation,
        # including evidence that has no supports/contradicts judgment yet.
        latest = {}
        for evidence in nodes.values():
            for trial in evidence['links'].get('observed_in', ()):
                experiment = nodes[trial]
                is_exit = _is_attempt_exit(experiment, evidence)
                for target in frontier.intersection(experiment['links'].get('tests', ())):
                    latest[target, is_exit] = evidence['id']
        selected.update(latest.values())
        selected.update(k for k,v in snapshot.get('experiment_observations', {}).items()
                        if v['current'] and v['recorded_status'] in ('running','claimed'))
    # A targeted review must see pending or failed experiments even when there is
    # no evidence node yet. Limit this expansion to the explicitly selected focus.
    direct_focus = set(focus)
    selected.update(item['id'] for item in nodes.values()
                    if direct_focus.intersection(item['links'].get('tests', [])))
    # Include each focused node's provenance, and incoming evidence or decisions
    # that would invalidate a stale conclusion. Do not follow every sibling
    # experiment of a question merely because it shares a parent.
    pending = list(selected)
    incoming = {}
    for item in nodes.values():
        for relation in ('supports', 'contradicts', 'about', 'revises', 'observed_in'):
            for target in item['links'].get(relation, []):
                incoming.setdefault(target, []).append(item['id'])
    while pending:
        key = pending.pop()
        links = nodes[key]['links'].values()
        related = set(incoming.get(key, ())).union(*links)
        new = related - selected
        selected.update(new)
        pending.extend(new)
    state_hash = hashlib.sha256(_encoded(snapshot).encode()).hexdigest()
    identity = dict(project=snapshot['project'], mission=snapshot['mission'],
                    basis=snapshot['basis'], state_sha256=state_hash)
    packet = dict(identity, role=role, contract=snapshot['contract'], focus=list(focus),
                  frontier=snapshot['frontier'], prior_contract_decisions=snapshot['prior_contract_decisions'],
                  nodes=[n for k, n in nodes.items() if k in selected])
    if role == 'primary':
        tasks = [task for task in snapshot.get('followup_tasks', [])
                 if task['state'] != 'completed' and task['revision'] == snapshot['basis'][0]]
        if tasks:
            packet['followup_tasks'] = tasks
    experiments = snapshot.get('experiment_observations', {})
    if experiments:
        packet['experiment_observations'] = {k:v for k,v in experiments.items() if k in selected}
    active = [h for h in snapshot.get('continuations', []) if h['state'] != 'consumed'
              and (not focus or selected.intersection(h['nodes']) or (role == 'primary' and not h['nodes']))]
    if active:
        packet['continuations'] = active
    if 'outcome' in snapshot:
        packet['outcome'] = snapshot['outcome']
    decisions = snapshot.get('decision_history', [])
    if decisions and decisions[-1]['event'] == snapshot.get('outcome', {}).get('event'):
        packet['latest_decision'] = decisions[-1]
    return packet


def session_input(packet):
    """Serialize a compiled packet with exact duplicate contract fields referenced by name."""
    original = _encoded(packet)
    if 'contract_field_refs' in packet or 'contract_list_refs' in packet:
        return original
    kept, references, owners = {}, {}, {}
    for name, value in packet['contract'].items():
        encoded = _encoded(value)
        if encoded in owners:
            references[name] = owners[encoded]
        else:
            owners[encoded] = name
            kept[name] = value
    compact = dict(packet,contract=kept)
    if references:
        compact['contract_field_refs'] = references
    best = min((original,_encoded(compact)),key=lambda value:len(value.encode()))
    list_refs = {}
    for name, value in kept.items():
        if not isinstance(value,list):
            continue
        items = list(value)
        for position, item in enumerate(value):
            owner = owners.get(_encoded(item))
            if owner is not None and isinstance(item,str) and len(item.encode()) > len(owner.encode())+32:
                list_refs.setdefault(name,{})[str(position)] = owner
                items[position] = None
        if name in list_refs:
            kept[name] = items
    if list_refs:
        compact['contract_list_refs'] = list_refs
        best = min((best,_encoded(compact)),key=lambda value:len(value.encode()))
    return best


def evidence_index(packet):
    """Expose scoped node identities, relationships and known counterevidence up front."""
    index = {k:v for k,v in packet.items() if k not in ('nodes','experiment_observations')}
    index['packet_sha256'] = hashlib.sha256(_encoded(packet).encode()).hexdigest()
    index['catalog'] = []
    # Limitations such as unmatched batches may constrain a decision without
    # formally contradicting a hypothesis. Preserve the evidence behind the
    # latest decision for each target in the initial retrieval index.
    latest_basis = {}
    for node in packet['nodes']:
        if node['kind']=='decision':
            for target in node['links'].get('about', ()):
                latest_basis[target] = node['links'].get('based_on', ())
    focus = set(packet.get('focus', ()))
    visible_evidence = focus.union(*latest_basis.values())
    focused_experiments = {n['id']: n for n in packet['nodes'] if n['kind'] == 'experiment' and n['id'] in focus}
    latest_observation = {}
    for node in packet['nodes']:
        if node['kind'] == 'evidence':
            for experiment in node['links'].get('observed_in', ()):
                if experiment not in focused_experiments or _is_attempt_exit(focused_experiments[experiment], node):
                    continue
                if node['revision'] > latest_observation.get(experiment, (-1, None))[0]:
                    latest_observation[experiment] = (node['revision'], node['id'])
        if node['kind'] == 'decision' and node['id'] in focus:
            visible_evidence.update(node['links'].get('based_on', ()))
    visible_evidence.update(node_id for _, node_id in latest_observation.values())
    for node in packet['nodes']:
        entry = dict(id=node['id'],kind=node['kind'],links=node['links'])
        if (node['kind'] in ('decision','question') or node['links'].get('contradicts') or
                node['kind'] == 'evidence' and node['id'] in visible_evidence):
            entry['summary'] = node['summary']
        observation = packet.get('experiment_observations',{}).get(node['id'])
        if observation:
            entry['recorded_status'] = observation['recorded_status']
            entry['current_attempt'] = observation['current']
        index['catalog'].append(entry)
    return index


def graph_delta(packet, *, since, state_sha256):
    """Return appended in-scope nodes from the pinned destination snapshot."""
    if not state_sha256 or state_sha256 != packet['state_sha256']:
        raise ValueError('graph delta requires matching snapshot digest')
    head = packet['basis'][1]
    if type(since) is not int or not 0 <= since <= head:
        raise ValueError('invalid starting graph revision')
    return dict(project=packet['project'], mission=packet['mission'], role=packet['role'],
                focus=packet['focus'], basis=packet['basis'], state_sha256=state_sha256,
                since_graph_revision=since,
                nodes=[node for node in packet['nodes'] if node['revision'] > since])


def retrieve_nodes(packet, ids, *, state_sha256):
    if not state_sha256 or packet['state_sha256'] != state_sha256:
        raise ValueError('evidence lookup requires matching snapshot digest')
    nodes = {n['id']: n for n in packet['nodes']}
    if not ids or any(i not in nodes for i in ids):
        raise ValueError('unknown evidence ID in this scoped packet')
    observations = packet.get('experiment_observations',{})
    return dict(project=packet['project'],mission=packet['mission'],basis=packet['basis'],
                state_sha256=state_sha256,nodes=[nodes[i] for i in dict.fromkeys(ids)],
                experiment_observations={i:observations[i] for i in ids if i in observations})


def archived_evidence(path, *, digest, project, mission, role, focus, ids, state_sha256, since=None):
    """Retrieve from the exact role-scoped packet previously delivered by the host."""
    with path.open(encoding='utf-8') as stream:
        packet = json.load(stream)
    if hashlib.sha256(_encoded(packet).encode()).hexdigest() != digest:
        raise ValueError('archived packet digest mismatch')
    if (packet['project'],packet['mission'],packet['role'],packet['focus']) != (project,mission,role,focus):
        raise ValueError('archived packet scope mismatch')
    if since is not None:
        if ids:
            raise ValueError('graph delta does not accept explicit node IDs')
        return graph_delta(packet, since=since, state_sha256=state_sha256)
    return retrieve_nodes(packet,ids,state_sha256=state_sha256)


def render_human(snapshot, state_hash):
    decisions = snapshot.get('decision_history', [])
    experiments = snapshot.get('experiment_observations', {})
    def escape(value):
        return html.escape(str(value), quote=True)
    def details(title, body):
        return f'<details><summary>{escape(title)}</summary>{body}</details>'
    contract = ''.join(f'<dt>{escape(k)}</dt><dd>{escape(v)}</dd>' for k,v in snapshot['contract'].items())
    articles = []
    for n in snapshot['nodes']:
        refs = ' · '.join(f'{escape(r)} → {escape(t)}' for r, targets in n['links'].items() for t in targets)
        observation = experiments.get(n['id'])
        status = ''
        if observation:
            scope = 'Current attempt' if observation['current'] else 'Archived attempt'
            status = f"<p>{scope} · {escape(observation['recorded_status'])} · rc {escape(observation['returncode'])}</p>"
        articles.append(details(f"{n['kind']} · {n['id']}", f"<p>{escape(n['summary'])}</p><p>{refs}</p>"
                                f"{status}<p>{escape(n['source'] or '')} {escape(n['action'] or '')}</p>"))
    decision_view = ''.join(details(entry['status']+' · '+entry['event'],
                                    '<pre>'+escape(_encoded(entry['report']))+'</pre>') for entry in decisions)
    handoffs = ''.join(details(h['state']+' · '+h['source'], '<pre>'+escape(
        json.dumps(h, ensure_ascii=False, indent=2))+'</pre>') for h in snapshot.get('continuations', []))
    costs = ''.join(details(entry['session'] or entry['intent'], '<pre>'+escape(
        json.dumps(entry,ensure_ascii=False,indent=2))+'</pre>') for entry in snapshot.get('opinion_sessions', []))
    claim_rows = []
    for claim in snapshot.get('model_claims', []):
        values = [claim['identity'],claim['cycle'],claim['state'],claim['reserved'],claim['settled']]
        claim_rows.append('<tr>'+''.join('<td>'+escape('—' if v is None else v)+'</td>' for v in values)+'</tr>')
    ledger = ('<div style="overflow-x:auto"><table><thead><tr><th>Worker</th><th>Cycle</th>'
              '<th>State</th><th>Reserved tokens</th><th>Settled tokens</th></tr></thead><tbody>'
              +''.join(claim_rows)+'</tbody></table></div>')
    reconciliation = ''.join(details(entry['state'],escape(entry['intent'])+' · '+escape(entry['first_seen']))
                             for entry in snapshot.get('opinion_reconciliation',[]))
    followups = ''.join(details(f"{t['state']} · revision {t['revision']}",
        f"<p>{escape(t['instruction'])}</p><p>{escape(t['task'])}</p>"
        + (f"<p>Receipt SHA-256 <code>{escape(t['receipt_sha256'])}</code></p>"
           f"<p>{escape(t.get('result_reference', {}))}</p>" if 'receipt_sha256' in t else '')) for t in snapshot.get('followup_tasks', []))
    title = escape(snapshot['mission'])
    document = f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{title}</title>
<style>body{{max-width:60rem;margin:4vw auto;padding:1rem;font:1rem/1.55 system-ui;color:#193233}}
summary{{cursor:pointer;font-weight:600}}details{{border-top:1px solid #bdcbc7;padding:.8rem 0}}
dt{{font-weight:600}}dd{{margin:0 0 .5rem}}footer{{overflow-wrap:anywhere}}</style>
<main><h1>{title}</h1><p>{escape(snapshot.get('outcome', {}).get('status','IN_PROGRESS'))}</p>{details('Mission contract','<dl>'+contract+'</dl>')}
<h2>Research frontier</h2><p>{escape(', '.join(snapshot['frontier']))}</p>
<h2>Research graph</h2>{''.join(articles)}{details('Follow-up tasks',followups) if followups else ''}{details('Session handoffs',handoffs) if handoffs else ''}{details('Decision history',decision_view) if decisions else ''}{details('Model resource ledger',ledger) if claim_rows else ''}{details('Native opinion session usage',costs) if costs else ''}{details('Opinion receipt reconciliation',reconciliation) if reconciliation else ''}</main>
<footer>State revision {escape(snapshot['basis'])} · SHA-256 {state_hash}</footer></html>"""
    return document


def compile_views(snapshot, *, focus, role):
    packet = compile_packet(snapshot,focus=focus,role=role)
    return packet, render_human(snapshot,packet['state_sha256'])


def main():
    """Read an existing ledger without creating or migrating any host tables."""
    import argparse
    from contextlib import closing
    from pathlib import Path
    import sqlite3
    from .mission_state import MissionGraph

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('database', type=Path)
    parser.add_argument('project')
    parser.add_argument('mission')
    parser.add_argument('--role', required=True, choices=('primary', 'executor', 'critic'))
    parser.add_argument('--training-registry', type=Path)
    parser.add_argument('--focus', action='append', default=[])
    parser.add_argument('--format', choices=('packet', 'html', 'both', 'index', 'evidence', 'graph-delta'), default='packet')
    parser.add_argument('--id', action='append', default=[])
    parser.add_argument('--state-sha256')
    parser.add_argument('--since-graph-revision', type=int)
    parser.add_argument('--from-packet', type=Path, help='retrieve from the archived role-scoped packet')
    parser.add_argument('--packet-sha256', help='packet digest from the original evidence index')
    args = parser.parse_args()
    if (args.format == 'graph-delta') != (args.since_graph_revision is not None):
        parser.error('graph-delta requires --since-graph-revision')
    if args.format == 'graph-delta' and args.id:
        parser.error('graph delta does not accept explicit node IDs')
    if args.from_packet is not None or args.packet_sha256 is not None:
        if (args.format not in ('evidence','graph-delta') or args.training_registry or not args.from_packet or
                not args.packet_sha256 or not args.state_sha256):
            parser.error('archived retrieval requires evidence or graph-delta format, packet path, packet and state digests')
        print(_encoded(archived_evidence(args.from_packet,digest=args.packet_sha256,project=args.project,
              mission=args.mission,role=args.role,focus=args.focus,ids=args.id,state_sha256=args.state_sha256,
              since=args.since_graph_revision)))
        return
    uri = args.database.resolve(strict=True).as_uri() + '?mode=ro'
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.execute('BEGIN')
        snapshot = read_view_snapshot(db, MissionGraph(None, args.project, args.mission))
    if args.training_registry:
        from .mission_experiments import registry_view
        snapshot.update(registry_view(snapshot, args.training_registry))
    packet = compile_packet(snapshot, focus=args.focus, role=args.role)
    if args.format == 'graph-delta':
        print(_encoded(graph_delta(packet,since=args.since_graph_revision,state_sha256=args.state_sha256)))
    elif args.format == 'evidence':
        print(_encoded(retrieve_nodes(packet,args.id,state_sha256=args.state_sha256)))
    elif args.format == 'index':
        print(_encoded(evidence_index(packet)))
    elif args.format == 'packet':
        print(_encoded(packet))
    else:
        document = render_human(snapshot,packet['state_sha256'])
        print(document if args.format=='html' else _encoded(dict(packet=packet,html=document)))


if __name__ == '__main__':
    main()
