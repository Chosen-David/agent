"""Replay a real terminal critic binding against a selected training host checkout."""
import argparse
from contextlib import closing, contextmanager
import json
from pathlib import Path
import sqlite3
import sys
from types import SimpleNamespace

class ReadOnlyLedger:
    def __init__(self, path):
        self.path = path.resolve(strict=True)

    @contextmanager
    def transaction(self):
        with closing(sqlite3.connect(self.path.as_uri()+'?mode=ro',uri=True)) as db:
            db.row_factory = sqlite3.Row
            db.execute('BEGIN')
            yield db

def replay(checkout, ledger, config):
    sys.path.insert(0,str(checkout.resolve(strict=True)))
    from scripts.supervise_training_continuation import TrainingHost
    host = TrainingHost.__new__(TrainingHost)
    host.c = json.loads(config.read_bytes())
    host.scope = (host.c['project'],host.c['mission'])
    host.attempt_ref = host.c['attempt']
    host.admission = SimpleNamespace(store=ReadOnlyLedger(ledger))
    reviewed = host.reviewer()
    if reviewed is None:
        raise ValueError('review not delivered')
    return reviewed['endpoint_comparison']['claim']

if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ('checkout','ledger','config'):
        parser.add_argument(field,type=Path)
    args = parser.parse_args()
    print(replay(args.checkout,args.ledger,args.config))
