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
                self.assertEqual((summary['state'],summary['recorded_state']),('WAITING_DEPENDENCY','READY'))
