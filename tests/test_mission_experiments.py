import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from agent_runtime.mission_experiments import read_attempt, reconcile


class RegistryTests(unittest.TestCase):
    def test_replacement_keeps_original_attempt_and_detects_rewritten_request(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)/'registry'
            with sqlite3.connect(path) as db:
                db.execute('CREATE TABLE training_claims(claim PRIMARY KEY,owner,request,status,rc,host,pid,child,heartbeat)')
                db.execute('CREATE TABLE training_attempt_history(claim,previous)')
                db.execute('INSERT INTO training_claims VALUES(?,?,?,?,?,?,?,?,?)',
                           ('c','old',json.dumps({'run_id':'a'}),'running',None,'local',8,9,1))
            old = read_attempt(path,'c','old')
            snapshot = {'nodes':[dict(id='test',kind='experiment',source=old['reference'])]}
            with sqlite3.connect(path) as db:
                db.row_factory = sqlite3.Row
                prior = dict(db.execute('SELECT * FROM training_claims').fetchone())
                db.execute('INSERT INTO training_attempt_history VALUES(?,?)',('c',json.dumps(prior)))
                db.execute("UPDATE training_claims SET owner='new',status='awaiting-validation',rc=0")
            archived = reconcile(snapshot,path)['test']
            self.assertFalse(archived['current'])
            self.assertIsNone(archived['returncode'])
            self.assertEqual(archived['recorded_status'],'running')
            self.assertEqual(read_attempt(path,'c','new')['recorded_status'],'awaiting-validation')
            with sqlite3.connect(path) as db:
                prior['request'] = json.dumps({'run_id':'wrong'})
                db.execute('UPDATE training_attempt_history SET previous=?',(json.dumps(prior),))
            with self.assertRaisesRegex(ValueError,'pinned request'):
                reconcile(snapshot,path)
