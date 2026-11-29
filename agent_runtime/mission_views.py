"""Compile agent and human research views from the same immutable read snapshot."""
import hashlib
import html
import json


def _encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def compile_views(snapshot, *, focus, role):
    if role not in {'primary', 'executor', 'critic'}:
        raise ValueError('unknown mission role')
    nodes = {node['id']: node for node in snapshot['nodes']}
    if any(node not in nodes for node in focus):
        raise ValueError('focus references an unknown node')
    selected = set(focus)
    if role == 'primary':
        selected.update(snapshot['frontier'])
    # Include each focused node's provenance, and incoming evidence or decisions
    # that would invalidate a stale conclusion. Do not follow every sibling
    # experiment of a question merely because it shares a parent.
    pending = list(selected)
    incoming = {}
    for item in nodes.values():
        for relation in ('supports', 'contradicts', 'about', 'revises'):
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
                  frontier=snapshot['frontier'], nodes=[n for k, n in nodes.items() if k in selected])
    def escape(value):
        return html.escape(str(value), quote=True)
    def details(title, body):
        return f'<details><summary>{escape(title)}</summary>{body}</details>'
    contract = ''.join(f'<dt>{escape(k)}</dt><dd>{escape(v)}</dd>' for k,v in snapshot['contract'].items())
    articles = []
    for n in nodes.values():
        refs = ' · '.join(f'{escape(r)} → {escape(t)}' for r, targets in n['links'].items() for t in targets)
        articles.append(details(f"{n['kind']} · {n['id']}", f"<p>{escape(n['summary'])}</p><p>{refs}</p>"
                                f"<p>{escape(n['source'] or '')} {escape(n['action'] or '')}</p>"))
    title = escape(snapshot['mission'])
    document = f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{title}</title>
<style>body{{max-width:60rem;margin:4vw auto;padding:1rem;font:1rem/1.55 system-ui;color:#193233}}
summary{{cursor:pointer;font-weight:600}}details{{border-top:1px solid #bdcbc7;padding:.8rem 0}}
dt{{font-weight:600}}dd{{margin:0 0 .5rem}}footer{{overflow-wrap:anywhere}}</style>
<main><h1>{title}</h1>{details('Mission contract','<dl>'+contract+'</dl>')}
<h2>Research frontier</h2><p>{escape(', '.join(snapshot['frontier']))}</p>
<h2>Research graph</h2>{''.join(articles)}</main>
<footer>State revision {escape(snapshot['basis'])} · SHA-256 {state_hash}</footer></html>"""
    return packet, document
