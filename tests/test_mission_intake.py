import tempfile
import unittest
from pathlib import Path

from agent_runtime.core import Store
from agent_runtime.mission_intake import receive, defer_after, status


class Intake(unittest.TestCase):
    def test_replay_and_cycle_rejection_preserve_original_requests(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'ledger'
            receipt=receive(Store(path),'p','one','验收并推送后推进下一轮','host')
            bind=('p','one',receipt['sha256'],'2.1','2.0',['acceptance','push'])
            self.assertEqual(defer_after(Store(path),*bind),defer_after(Store(path),*bind))
            self.assertEqual(receive(Store(path),'p','one','验收并推送后推进下一轮','host')['state'],'WAITING_DEPENDENCY')
            with self.assertRaisesRegex(ValueError,'another request'):
                receive(Store(path),'p','one','立即运行','host')
            second=receive(Store(path),'p','two','补充前置条件','host')
            with self.assertRaisesRegex(ValueError,'cyclic'):
                defer_after(Store(path),'p','two',second['sha256'],'2.0','2.1',['done'])
            self.assertEqual(receive(Store(path),'p','two','补充前置条件','host')['state'],'RECEIVED')
            summary=status(path,'p','one')
            self.assertNotIn('prompt',summary)
            self.assertEqual(summary['all_of'],['acceptance','push'])
            with self.assertRaises(KeyError):
                status(path,'unrelated','one')
            with self.assertRaises(FileNotFoundError):
                status(path.parent/'missing','p','one')
            self.assertFalse((path.parent/'missing').exists())

    def test_concurrent_indirect_cycle_keeps_one_edge_and_both_requests(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'ledger'
            store=Store(path)
            bindings={}
            for mission,parent in [('B','A'),('C','B'),('A','C')]:
                receipt=receive(store,'p',mission,f'{parent}验收后推进{mission}','host')
                bindings[mission]=('p',mission,receipt['sha256'],mission,parent,['验收'])
            defer_after(store,*bindings['B'])
            barrier=Barrier(2)
            def submit(mission):
                barrier.wait(timeout=5)
                try:
                    defer_after(Store(path),*bindings[mission])
                    return 'accepted'
                except ValueError as error:
                    return str(error)
            with ThreadPoolExecutor(max_workers=2) as pool:
                outcomes=list(pool.map(submit,['C','A']))
            self.assertCountEqual(outcomes,['accepted','cyclic mission dependency'])
            self.assertCountEqual([status(path,'p',m)['state'] for m in ('C','A')],
                                  ['WAITING_DEPENDENCY','RECEIVED'])
            with store.transaction() as db:
                self.assertEqual(db.execute('SELECT count(*) FROM mission_intake_after').fetchone()[0],2)
            rejected=('C','A')[outcomes.index('cyclic mission dependency')]
            with self.assertRaisesRegex(ValueError,'milestone'):
                defer_after(store,*bindings[rejected][:-1],'验收')
            self.assertEqual(status(path,'p',rejected)['state'],'RECEIVED')

    def test_release_readiness_requires_current_verified_acceptance_and_matching_ref(self):
        import json
        from unittest.mock import patch
        from agent_runtime.mission_intake import release_readiness
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'ledger'
            store=Store(path)
            request=receive(store,'p','one','验收并推送后继续','host')
            defer_after(store,'p','one',request['sha256'],'next','prior',
                        ['acceptance_passed','accepted_revision_remote_push_verified'])
            ref='refs/heads/candidate'
            def check():
                return release_readiness(path,'p','one',tmp,'origin',ref)
            with patch('agent_runtime.mission_intake.subprocess.check_output') as remote:
                self.assertFalse(check()['release_ready'])
                remote.assert_not_called()
                with store.transaction() as db:
                    from agent_runtime.mission_outcomes import migrate
                    migrate(db)
                    db.execute('CREATE TABLE IF NOT EXISTS mission_contract_versions(project,mission,revision)')
                    db.execute("INSERT INTO mission_contract_versions(project,mission,revision) VALUES('p','prior',1)")
                    body=json.dumps(dict(release=dict(commit='a'*40,remote='origin',ref=ref)))
                    db.execute("INSERT INTO mission_outcomes VALUES('p','prior',1,1,0,'ACHIEVED','accepted',?,?)",
                               (body,'digest'))
                remote.return_value='b'*40+'\t'+ref+'\n'
                self.assertFalse(check()['release_ready'])
                remote.return_value='a'*40+'\t'+ref+'\n'
                self.assertTrue(check()['release_ready'])

                for _ in range(2):
                    ready=release_readiness(path,'p','one',tmp,'origin',ref,enqueue=True)
                    self.assertEqual(ready['state'],'READY')
                with store.transaction() as db:
                    self.assertEqual(db.execute('SELECT count(*) FROM mission_release_dispatch').fetchone()[0],1)
                def amend(*args,**kwargs):
                    with store.transaction() as db:
                        db.execute("INSERT INTO mission_contract_versions VALUES('p','prior',2)")
                    return 'a'*40+'\t'+ref+'\n'
                remote.side_effect=amend
                self.assertFalse(release_readiness(path,'p','one',tmp,'origin',ref,enqueue=True)['release_ready'])
                summary=status(path,'p','one')
                self.assertEqual((summary['predecessor_status'],summary['predecessor_contract_revision']),('IN_PROGRESS',2))
                self.assertEqual((summary['state'],summary['recorded_state']),('WAITING_DEPENDENCY','READY'))

                with store.transaction() as db:
                    body=json.dumps(dict(release=dict(commit='b'*40,remote='origin',ref=ref)))
                    db.execute("INSERT INTO mission_outcomes VALUES('p','prior',2,2,0,'ACHIEVED','accepted-again',?,?)",
                               (body,'second-digest'))
                remote.side_effect=None
                remote.return_value='b'*40+'\t'+ref+'\n'
                for _ in range(2):
                    renewed=release_readiness(path,'p','one',tmp,'origin',ref,enqueue=True)
                    self.assertEqual(renewed['accepted_commit'],'b'*40)
                    self.assertNotIn('waiting_for',renewed)
                with store.transaction() as db:
                    self.assertEqual(tuple(db.execute('SELECT acceptance_digest,replaced_by FROM mission_release_supersessions').fetchone()),
                                     ('digest','second-digest'))
                    self.assertEqual(db.execute('SELECT count(*) FROM mission_release_dispatch').fetchone()[0],1)

                with store.transaction() as db:
                    db.execute("INSERT INTO mission_contract_versions VALUES('p','next',1)")
                    db.execute("INSERT INTO mission_contract_versions VALUES('p','prior',3)")
                    body=json.dumps(dict(release=dict(commit='c'*40,remote='origin',ref=ref)))
                    db.execute("INSERT INTO mission_outcomes VALUES('p','prior',3,3,0,'ACHIEVED','third',?,?)",
                               (body,'third-digest'))
                remote.reset_mock()
                for enqueue in (False,True):
                    blocked=release_readiness(path,'p','one',tmp,'origin',ref,enqueue=enqueue)
                    self.assertFalse(blocked['release_ready'])
                    self.assertEqual(blocked['waiting_for'],'successor_contract_reconciliation')
                remote.assert_not_called()
                with store.transaction() as db:
                    self.assertEqual(tuple(db.execute('SELECT acceptance_digest,commit_sha FROM mission_release_dispatch').fetchone()),
                                     ('second-digest','b'*40))
                    self.assertEqual(db.execute('SELECT count(*) FROM mission_release_supersessions').fetchone()[0],1)

    def test_rejected_git_push_keeps_successor_waiting_until_remote_accepts(self):
        import json
        import subprocess
        from agent_runtime.mission_intake import release_readiness
        from agent_runtime.mission_outcomes import migrate
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bare, tree = root/'remote.git', root/'checkout'
            subprocess.run(['git','init','--bare','-q',str(bare)],check=True)
            subprocess.run(['git','init','-q','-b','candidate',str(tree)],check=True)
            def git(*args,check=True):
                return subprocess.run(['git','-C',str(tree),*args],capture_output=True,text=True,check=check)
            git('remote','add','origin',str(bare))
            git('-c','user.name=fixture','-c','user.email=test@localhost','commit','--allow-empty','-qm','accepted')
            commit = git('rev-parse','HEAD').stdout.strip()
            ref = 'refs/heads/candidate'
            store = Store(root/'ledger')
            request = receive(store,'project','request','验收和推送都成功后执行','host')
            defer_after(store,'project','request',request['sha256'],'next','prior',
                        ['acceptance_passed','accepted_revision_remote_push_verified'])
            with store.transaction() as db:
                migrate(db)
                db.execute('CREATE TABLE mission_contract_versions(project,mission,revision)')
                db.execute("INSERT INTO mission_contract_versions VALUES('project','prior',1)")
                report = json.dumps(dict(release=dict(commit=commit,remote='origin',ref=ref)))
                db.execute("INSERT INTO mission_outcomes VALUES('project','prior',1,1,0,'ACHIEVED','accepted',?,?)",
                           (report,'fixture-acceptance'))
            def enqueue():
                return release_readiness(store.path,'project','request',tree,'origin',ref,enqueue=True)
            hook = bare/'hooks/pre-receive'
            hook.write_text('#!/bin/sh\nexit 1\n')
            hook.chmod(0o700)
            self.assertNotEqual(git('push','origin',ref,check=False).returncode,0)
            self.assertEqual(enqueue()['waiting_for'],'accepted_revision_remote_push_verified')
            self.assertEqual(status(store.path,'project','request')['state'],'WAITING_DEPENDENCY')
            hook.unlink()
            git('push','origin',ref)
            self.assertEqual(enqueue()['accepted_commit'],commit)
            self.assertEqual(enqueue()['state'],'READY')
            binding=(store,'project','request',request['sha256'],'next','prior',
                     ['accepted_revision_remote_push_verified','acceptance_passed'])
            self.assertEqual(defer_after(*binding)['state'],'READY')
            with self.assertRaisesRegex(ValueError,'conflicting interpretation'):
                defer_after(*binding[:-1],['other'])
            with store.transaction() as db:
                db.execute("INSERT INTO mission_contract_versions VALUES('project','prior',2)")
            replay=defer_after(*binding)
            self.assertEqual((replay['state'],replay['recorded_state']),('WAITING_DEPENDENCY','READY'))
            redelivery=receive(store,'project','request','验收和推送都成功后执行','host')
            self.assertEqual(redelivery,replay)
            self.assertNotIn('prompt',redelivery)
            with store.transaction() as db:
                self.assertEqual(db.execute('SELECT count(*) FROM mission_release_dispatch').fetchone()[0],1)
