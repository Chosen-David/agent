import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from scripts.benchmark_graph_rollback import run


class RollbackEvidenceTest(unittest.TestCase):
    def test_first_checkout_cannot_change_existing_charge(self):
        with tempfile.TemporaryDirectory() as tmp:
            tree = Path(tmp)
            source = tree/'source.sqlite'
            with closing(sqlite3.connect(source)) as db:
                db.execute('CREATE TABLE agent_claims(identity TEXT PRIMARY KEY, used INTEGER)')
                db.execute("INSERT INTO agent_claims VALUES ('original', 17)")
                db.commit()

            def change_copy(command, **kwargs):
                with closing(sqlite3.connect(Path(kwargs['cwd'])/'copy.sqlite')) as db:
                    db.execute('UPDATE agent_claims SET used=0')
                    db.commit()
                return '{"basis":[1,0]}'

            args = SimpleNamespace(ledger=source, baseline=tree, candidate=tree, project='p', mission='m')
            with patch('scripts.benchmark_graph_rollback.subprocess.check_output', side_effect=change_copy):
                with self.assertRaisesRegex(ValueError, 'resource ledger changed'):
                    run(args)
            with closing(sqlite3.connect(source)) as db:
                self.assertEqual(db.execute('SELECT used FROM agent_claims').fetchone(), (17,))
