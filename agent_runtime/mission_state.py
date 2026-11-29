"""Append-only research graph, scoped to a host-approved mission.

Authoritative external jobs and artifacts are referenced by identity. Recording a
proposal does not launch a job, approve a result, or consume a resource lease.
"""
import json

from . import mission_outcomes


# Edges point from the newly recorded assertion to prior assertions.
RELATIONS = {
    'question': {},
    'hypothesis': {'addresses': {'question'}, 'revises': {'hypothesis'}},
    'experiment': {'tests': {'hypothesis', 'question'}},
    'evidence': {'observed_in': {'experiment'}, 'supports': {'hypothesis'},
                 'contradicts': {'hypothesis'}},
    'decision': {'about': {'hypothesis', 'question'}, 'based_on': {'evidence'},
                 'revises': {'decision'}},
}
REQUIRED = {
    'hypothesis': {'addresses'}, 'experiment': {'tests'},
    'evidence': {'observed_in'}, 'decision': {'about', 'based_on'},
}
ACTIONS = {'prune', 'expand', 'investigate'}


def migrate(db):
    mission_outcomes.migrate(db)
    db.execute("""CREATE TABLE IF NOT EXISTS mission_graph_events (
        project TEXT NOT NULL, mission TEXT NOT NULL, revision INTEGER NOT NULL,
        contract_revision INTEGER NOT NULL, node TEXT NOT NULL, kind TEXT NOT NULL,
        payload TEXT NOT NULL, PRIMARY KEY(project,mission,revision),
        UNIQUE(project,mission,node))""")


class MissionGraph:
    def __init__(self, store, project, mission):
        self.store = store
        self.scope = (project, mission)

    def _contract(self, db):
        row = db.execute("""SELECT revision, body FROM mission_contract_versions
            WHERE project=? AND mission=? ORDER BY revision DESC LIMIT 1""", self.scope).fetchone()
        if row is None:
            raise ValueError('mission requires a bound contract')
        return row

    def append(self, node, kind, summary, *, links, basis, source=None, action=None):
        """basis is (contract revision, graph revision) obtained from snapshot()."""
        if kind not in RELATIONS or any(not isinstance(x, str) or not x.strip() for x in (node, summary)):
            raise ValueError('invalid graph node')
        if len(basis) != 2 or any(type(v) is not int or v < 0 for v in basis):
            raise ValueError('invalid mission basis')
        if not isinstance(links, dict) or not REQUIRED.get(kind, set()) <= links.keys():
            raise ValueError('missing required graph relation')
        canonical = {}
        for relation, targets in links.items():
            if relation not in RELATIONS[kind] or not isinstance(targets, list) or not targets:
                raise ValueError('invalid graph relation')
            if any(not isinstance(t, str) or not t.strip() for t in targets) or len(set(targets)) != len(targets):
                raise ValueError('invalid graph targets')
            canonical[relation] = sorted(targets)
        if kind == 'evidence' and not (isinstance(source, str) and source.strip()):
            raise ValueError('evidence needs a source reference')
        if kind == 'decision' and action not in ACTIONS or kind != 'decision' and action is not None:
            raise ValueError('invalid decision action')
        payload = json.dumps(dict(summary=summary, links=canonical, source=source, action=action),
                             sort_keys=True, allow_nan=False)
        with self.store.transaction() as db:
            contract = self._contract(db)
            prior = db.execute("""SELECT revision,contract_revision,kind,payload FROM mission_graph_events
                WHERE project=? AND mission=? AND node=?""", (*self.scope, node)).fetchone()
            if prior:
                if tuple(prior) == (basis[1]+1, basis[0], kind, payload):
                    return prior[0]
                raise ValueError('node identity already bound')
            if mission_outcomes.current(db, self.scope, contract[0])['status'] in mission_outcomes.TERMINAL:
                raise ValueError('terminal mission requires an authorized contract revision')
            head = db.execute("""SELECT coalesce(max(revision),0) FROM mission_graph_events
                WHERE project=? AND mission=?""", self.scope).fetchone()[0]
            if tuple(basis) != (contract[0], head):
                raise ValueError('stale mission basis')
            for relation, targets in canonical.items():
                for target in targets:
                    row = db.execute("""SELECT kind FROM mission_graph_events
                        WHERE project=? AND mission=? AND node=?""", (*self.scope, target)).fetchone()
                    if row is None or row[0] not in RELATIONS[kind][relation]:
                        raise ValueError('missing or incompatible graph target')
            db.execute('INSERT INTO mission_graph_events VALUES(?,?,?,?,?,?,?)',
                       (*self.scope, head+1, contract[0], node, kind, payload))
            return head+1

    def snapshot(self):
        with self.store.transaction() as db:
            return self.read_snapshot(db)

    def read_snapshot(self, db):
        """Read from an existing transaction, including a mode=ro connection."""
        contract_revision, contract = self._contract(db)
        nodes = []
        frontier = {}
        prior_decisions = []
        for rev, version, node, kind, payload in db.execute("""SELECT revision,contract_revision,
                node,kind,payload FROM mission_graph_events WHERE project=? AND mission=?
                ORDER BY revision""", self.scope):
            entry = json.loads(payload)
            nodes.append(dict(entry, revision=rev, contract_revision=version, id=node, kind=kind))
            if kind in ('question', 'hypothesis'):
                frontier[node] = True
            if kind == 'decision' and version != contract_revision:
                prior_decisions.append(node)
            elif kind == 'decision':
                for target in entry['links']['about']:
                    frontier[target] = entry['action'] != 'prune'
        return dict(project=self.scope[0], mission=self.scope[1], contract=json.loads(contract),
                    outcome=mission_outcomes.current(db, self.scope, contract_revision),
                    decision_history=mission_outcomes.decision_history(db,self.scope),
                    basis=(contract_revision, len(nodes)), nodes=nodes, prior_contract_decisions=prior_decisions,
                    frontier=[key for key, active in frontier.items() if active])
