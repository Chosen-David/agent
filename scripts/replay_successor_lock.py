"""Replay the reviewed SQLite successor deadlock against two pinned revisions."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

ROOT = Path(__file__).resolve().parents[1]
TEST = 'test_mission_continuation.ContinuationCrashTests.test_supervisor_ack_precedes_retirement_and_verified_consumption'


def git(*args):
    return subprocess.check_output(['git', '-C', str(ROOT), *args])


def replay(revision, test_bytes):
    commit = git('rev-parse', '--verify', revision + '^{commit}').decode().strip()
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        files = git('ls-tree', '-r', '--name-only', commit, 'agent_runtime').decode().splitlines()
        for name in files:
            if name.endswith('.py'):
                target = folder/name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(git('show', f'{commit}:{name}'))
        (folder/'test_mission_continuation.py').write_bytes(test_bytes)
        started = time.monotonic()
        result = subprocess.run([sys.executable, '-E', '-B', '-m', 'unittest', TEST],
                                cwd=folder, capture_output=True, text=True, timeout=90)
        deadlock = "{'error': 'OperationalError', 'detail': 'database is locked'} != 'consumed'" in result.stderr
        return dict(commit=commit, seconds=round(time.monotonic()-started, 3),
                    returncode=result.returncode, reproduced=bool(result.returncode and deadlock),
                    stderr=result.stderr)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baseline', default='5384b5dc')
    parser.add_argument('--candidate', default='HEAD')
    parser.add_argument('--register', nargs=3, metavar=('LEDGER','PROJECT','ARTIFACT_DIR'),
                        help='archive this replay by digest and register a reproduced baseline')
    args = parser.parse_args()
    test = git('show', '863e679e:tests/test_mission_continuation.py')
    before = replay(args.baseline, test)
    after = replay(args.candidate, test)
    report = json.dumps(dict(signature='successor-receipt-nested-sqlite-writer', test=TEST,
                          fixture_sha256=hashlib.sha256(test).hexdigest(),
                          baseline=before, candidate=after), indent=2)
    print(report)
    if args.register:
        from tempfile import NamedTemporaryFile
        import os
        sys.path.insert(0, str(ROOT))
        from agent_runtime.core import Store
        from agent_runtime.regression_intake import ingest
        ledger, project, directory = args.register
        folder = Path(directory)
        folder.mkdir(parents=True, exist_ok=True)
        body = (report+'\n').encode()
        dest = folder/(hashlib.sha256(body).hexdigest()+'.json')
        with NamedTemporaryFile(dir=folder) as tmp:
            tmp.write(body)
            tmp.flush()
            os.fsync(tmp.fileno())
            try:
                os.link(tmp.name, dest)
            except FileExistsError:
                if dest.read_bytes() != body:
                    raise ValueError('archive digest mismatch')
        if before['reproduced']:
            print(json.dumps(ingest(Store(ledger),project,dest)), file=sys.stderr)
    sys.exit(0 if before['reproduced'] and after['returncode'] == 0 else 1)
