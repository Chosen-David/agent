"""Exercise two Harness versions against a private online backup of a mission."""
import argparse
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def resource_snapshot(database):
    tables = {}
    with closing(sqlite3.connect(database.as_uri()+'?mode=ro', uri=True)) as db:
        db.execute('BEGIN')
        for table, key in (('agent_claims', 'identity'), ('usage_reconciliations', 'identity'),
                           ('project_resource_limits', 'project')):
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone():
                cursor = db.execute(f'SELECT * FROM {table} ORDER BY {key}')
                columns = [column[0] for column in cursor.description]
                rows = cursor.fetchall()
                tables[table] = dict(rows=len(rows), sha256=digest([columns, rows]))
    return tables


def stage(tree, database, project, mission, offset, initial):
    from agent_runtime import core, mission_state, research_workers

    for module in (core, mission_state, research_workers):
        if Path(module.__file__).resolve().parents[1] != tree:
            raise RuntimeError(f'unexpected import path for {module.__name__}')
    store = research_workers.Admission(core.Store(database)).store
    graph = mission_state.MissionGraph(store, project, mission)
    snap = graph.snapshot()
    contract, revision = snap['basis']
    base = revision if initial is None else initial
    if revision != base + offset:
        raise ValueError('unexpected graph revision')
    if offset and snap['nodes'][-1]['id'] != f'rollback-drill-{offset}':
        raise ValueError('previous writer is missing')
    if offset < 3:
        graph.append(f'rollback-drill-{offset+1}', 'question', 'Isolated schema round trip',
                     links={}, basis=snap['basis'])
    with store.transaction() as db:
        if db.execute('pragma integrity_check').fetchall()[0][0] != 'ok' or db.execute('pragma foreign_key_check').fetchone():
            raise ValueError('copy failed database integrity checks')
    return dict(basis=[contract, revision], contract=digest(snap['contract']),
                original_nodes=digest(snap['nodes'][:base]),
                checkout=subprocess.check_output(['git', '-C', tree, 'rev-parse', 'HEAD'], text=True).strip())


def run(args):
    with TemporaryDirectory() as tmp:
        database = Path(tmp) / 'copy.sqlite'
        uri = args.ledger.resolve(strict=True).as_uri() + '?mode=ro'
        with closing(sqlite3.connect(uri, uri=True)) as source, closing(sqlite3.connect(database)) as target:
            source.backup(target)
        resources = resource_snapshot(database)
        rows = []
        for offset, tree in enumerate((args.baseline, args.candidate, args.baseline, args.candidate)):
            tree = tree.resolve(strict=True)
            command = [sys.executable, str(Path(__file__).resolve()), '--stage', str(tree),
                       str(database), args.project, args.mission, str(offset)]
            if rows:
                command.append(str(rows[0]['basis'][1]))
            row = json.loads(subprocess.check_output(command, cwd=tmp, env=dict(os.environ, PYTHONPATH=str(tree))))
            if rows and any(row[key] != rows[0][key] for key in ('contract', 'original_nodes')):
                raise ValueError('original contract or graph changed')
            observed = resource_snapshot(database)
            if any(observed.get(table) != value for table, value in resources.items()):
                raise ValueError('existing resource ledger changed across checkout switch')
            row['resource_tables'] = observed
            rows.append(row)
        return rows


if __name__ == '__main__':
    if sys.argv[1:2] == ['--stage']:
        tree, database, project, mission, offset, *initial = sys.argv[2:]
        # Only the parent process creates the copied database in its temporary cwd.
        if Path(database) != Path.cwd() / 'copy.sqlite' or not Path(database).is_file():
            raise ValueError('expected isolated graph copy')
        result = stage(Path(tree), Path(database), project, mission, int(offset), int(initial[0]) if initial else None)
    else:
        parser = argparse.ArgumentParser(description=__doc__)
        for name in ('ledger', 'baseline', 'candidate'):
            parser.add_argument(name, type=Path)
        parser.add_argument('project')
        parser.add_argument('mission')
        result = run(parser.parse_args())
    print(json.dumps(result, indent=2))
