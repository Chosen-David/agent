"""Register reproducible harness regressions from host-selected replay artifacts."""
import argparse
import hashlib
import json
from pathlib import Path
import re

from .core import Store


def ingest(store, project, path):
    path = Path(path).resolve(strict=True)
    raw = path.read_bytes()
    replay = json.loads(raw)
    baseline, candidate = replay['baseline'], replay['candidate']
    if not project.strip() or not re.fullmatch(r'[a-z0-9][a-z0-9-]{0,127}', replay['signature']):
        raise ValueError('missing project or invalid failure signature')
    if not isinstance(replay['test'], str) or not replay['test'].strip():
        raise ValueError('missing regression test identity')
    if (not re.fullmatch('[a-f0-9]{64}', replay['fixture_sha256']) or
            not all(re.fullmatch('[a-f0-9]{40}', arm['commit']) for arm in (baseline,candidate)) or
            baseline['commit'] == candidate['commit']):
        raise ValueError('require pinned fixture and distinct baseline and candidate commits')
    if (type(baseline['returncode']) is not int or baseline['returncode'] == 0 or
            baseline['reproduced'] is not True or type(candidate['returncode']) is not int):
        raise ValueError('require observed baseline reproduction and candidate exit')
    if 'fixture_path' in replay:
        fixture_path = (path.parent / replay['fixture_path']).resolve(strict=True)
        with fixture_path.open('rb') as stream:
            if hashlib.file_digest(stream,'sha256').hexdigest() != replay['fixture_sha256']:
                raise ValueError('replay input differs from the pinned fixture')
    digest = hashlib.sha256(raw).hexdigest()
    key = project, replay['signature']
    fixture = replay['test'], replay['fixture_sha256']
    with store.transaction() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS harness_regressions(
            project TEXT, signature TEXT, test TEXT NOT NULL, fixture TEXT NOT NULL,
            PRIMARY KEY(project,signature))""")
        db.execute("""CREATE TABLE IF NOT EXISTS harness_regression_replays(
            project TEXT, signature TEXT, digest TEXT, path TEXT NOT NULL,
            baseline TEXT NOT NULL, candidate TEXT NOT NULL, candidate_rc INTEGER NOT NULL,
            PRIMARY KEY(project,signature,digest))""")
        db.execute('INSERT OR IGNORE INTO harness_regressions VALUES(?,?,?,?)', (*key,*fixture))
        bound = db.execute('SELECT test,fixture FROM harness_regressions WHERE project=? AND signature=?',key).fetchone()
        if tuple(bound) != fixture:
            raise ValueError('regression fixture changed; adjudicate before regrading')
        inserted = db.execute('INSERT OR IGNORE INTO harness_regression_replays VALUES(?,?,?,?,?,?,?)',
                              (*key,digest,str(path),baseline['commit'],candidate['commit'],candidate['returncode']))
        return dict(project=project, signature=key[1], evidence_sha256=digest, new_replay=bool(inserted.rowcount),
                    candidate_exit=candidate['returncode'])


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('ledger',type=Path)
    parser.add_argument('project')
    parser.add_argument('replay',type=Path)
    args = parser.parse_args()
    print(json.dumps(ingest(Store(args.ledger),args.project,args.replay)))
