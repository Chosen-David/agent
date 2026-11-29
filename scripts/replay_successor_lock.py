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
    args = parser.parse_args()
    test = git('show', '863e679e:tests/test_mission_continuation.py')
    before = replay(args.baseline, test)
    after = replay(args.candidate, test)
    print(json.dumps(dict(signature='successor-receipt-nested-sqlite-writer', test=TEST,
                          fixture_sha256=hashlib.sha256(test).hexdigest(),
                          baseline=before, candidate=after), indent=2))
    sys.exit(0 if before['reproduced'] and after['returncode'] == 0 else 1)
