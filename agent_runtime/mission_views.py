"""Compile agent and human research views from the same immutable read snapshot."""
import hashlib
import html
import json


def _encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def compile_packet(snapshot, *, focus, role):
    if role not in {'primary', 'executor', 'critic'}:
        raise ValueError('unknown mission role')
    nodes = {node['id']: node for node in snapshot['nodes']}
    if any(node not in nodes for node in focus):
        raise ValueError('focus references an unknown node')
    selected = set(focus)
    if role == 'primary':
        selected.update(snapshot['frontier'])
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
    experiments = snapshot.get('experiment_observations', {})
    if experiments:
        packet['experiment_observations'] = {k:v for k,v in experiments.items() if k in selected}
    if 'outcome' in snapshot:
        packet['outcome'] = snapshot['outcome']
    decisions = snapshot.get('decision_history', [])
    if decisions and decisions[-1]['event'] == snapshot.get('outcome', {}).get('event'):
        packet['latest_decision'] = decisions[-1]
    return packet


def session_input(packet):
    """Serialize a compiled packet with exact duplicate contract fields referenced by name."""
    original = _encoded(packet)
    if 'contract_field_refs' in packet:
        return original
    kept, references, owners = {}, {}, {}
    for name, value in packet['contract'].items():
        encoded = _encoded(value)
        if encoded in owners:
            references[name] = owners[encoded]
        else:
            owners[encoded] = name
            kept[name] = value
    if references:
        compact = _encoded(dict(packet, contract=kept, contract_field_refs=references))
        if len(compact.encode()) < len(original.encode()):
            return compact
    return original


def evidence_index(packet):
    """Expose scoped node identities, relationships and known counterevidence up front."""
    index = {k:v for k,v in packet.items() if k not in ('nodes','experiment_observations')}
    index['catalog'] = []
    for node in packet['nodes']:
        entry = dict(id=node['id'],kind=node['kind'],links=node['links'])
        if node['kind'] in ('decision','question') or node['links'].get('contradicts'):
            entry['summary'] = node['summary']
        observation = packet.get('experiment_observations',{}).get(node['id'])
        if observation:
            entry['recorded_status'] = observation['recorded_status']
            entry['current_attempt'] = observation['current']
        index['catalog'].append(entry)
    return index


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
    title = escape(snapshot['mission'])
    document = f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{title}</title>
<style>body{{max-width:60rem;margin:4vw auto;padding:1rem;font:1rem/1.55 system-ui;color:#193233}}
summary{{cursor:pointer;font-weight:600}}details{{border-top:1px solid #bdcbc7;padding:.8rem 0}}
dt{{font-weight:600}}dd{{margin:0 0 .5rem}}footer{{overflow-wrap:anywhere}}</style>
<main><h1>{title}</h1><p>{escape(snapshot.get('outcome', {}).get('status','IN_PROGRESS'))}</p>{details('Mission contract','<dl>'+contract+'</dl>')}
<h2>Research frontier</h2><p>{escape(', '.join(snapshot['frontier']))}</p>
<h2>Research graph</h2>{''.join(articles)}{details('Decision history',decision_view) if decisions else ''}</main>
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
    parser.add_argument('--format', choices=('packet', 'html', 'both', 'index', 'evidence'), default='packet')
    parser.add_argument('--id', action='append', default=[])
    parser.add_argument('--state-sha256')
    args = parser.parse_args()
    uri = args.database.resolve(strict=True).as_uri() + '?mode=ro'
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.execute('BEGIN')
        snapshot = MissionGraph(None, args.project, args.mission).read_snapshot(db)
    if args.training_registry:
        from .mission_experiments import reconcile
        snapshot['experiment_observations'] = reconcile(snapshot, args.training_registry)
    packet = compile_packet(snapshot, focus=args.focus, role=args.role)
    if args.format == 'evidence':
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
