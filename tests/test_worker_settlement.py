import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from agent_runtime.research_workers import run_native_worker


class Settlement(unittest.TestCase):
    def run_child(self, root, binary, **options):
        worker = dict(identity='one', task='fixture', worktree=str(root), output=str(root/'out'))
        with patch('agent_runtime.handoff_basis.basis_context', return_value={'payload':'{}'}), \
             patch('agent_runtime.research_workers.inspect_workers'), \
             patch('agent_runtime.research_workers.shutil.which', side_effect=lambda path: path), \
             patch('agent_runtime.worker_preflight.check', return_value='workspace-write'):
            return run_native_worker(self.host, worker, codex=binary, project='test', cycle='a',
                    primary='primary', budget=50, tokens=10, final_reserve=5, root=root,
                    basis={}, request={}, objective='fixture', validate_output=options.pop("validate_output", lambda p: False), **options)

    def test_process_boundaries(self):
        for binary, reconciled, expected in [('/bin/false', True, 'failed'),
                                              ('/bin/false', False, None),
                                              
                                              ('/bin/true', False, 'insufficient')]:
            with self.subTest(binary=binary, reconciled=reconciled), tempfile.TemporaryDirectory() as tmp:
                self.host = Mock()
                try:
                    self.run_child(Path(tmp), binary, reconcile_failure=lambda *args: reconciled)
                except (FileNotFoundError, ValueError):
                    if expected not in ('not_started', 'insufficient'):
                        raise
                if expected:
                    self.host.settle.assert_called_once_with('one', 0 if expected=='not_started' else None,
                                                            outcome=expected)
                else:
                    self.host.settle.assert_not_called()

    def test_validator_seals_exact_bytes_even_if_path_changes(self):
        import hashlib
        self.host = Mock()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/'out').mkdir()
            path = root/'out'/'review.json'
            child = root/'child'
            child.write_text("#!/bin/sh\ncat >/dev/null\nprintf original >out/review.json\n")
            child.chmod(0o700)
            def validate(body):
                path.write_bytes(b'replaced')
                return body == b'original'
            self.run_child(root, child, artifact_name='review.json', validate_output=validate)
            record = self.host.record_process.call_args.args[1]
            self.assertEqual(record['accepted_artifact'],
                {'name':'review.json', 'sha256':hashlib.sha256(b'original').hexdigest()})

    def test_existing_review_cannot_be_sealed_by_a_noop_worker(self):
        self.host = Mock()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/'out').mkdir()
            artifact = root/'out/review.json'
            artifact.write_text('prior evidence')
            with self.assertRaisesRegex(FileExistsError,'reconciliation'):
                self.run_child(root,'/bin/true',artifact_name='review.json',validate_output=lambda _:True)
            self.assertEqual(artifact.read_text(),'prior evidence')
            self.host.record_process.assert_not_called()
            self.host.settle.assert_called_once_with('one',0,outcome='not_started')

    def test_amend_before_spawn_releases_slot_without_running_old_task(self):
        from agent_runtime.core import Store
        from agent_runtime.resource_governor import CONTRACT_FIELDS, authorize, record_contract
        from agent_runtime.mission_outcomes import MissionStartDenied
        from agent_runtime.research_workers import Admission
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            store = Store(root/'ledger')
            Admission(store)
            authorize(store, 'test', 'mission', 'goal-driven', 'ticket')
            contract = dict.fromkeys(CONTRACT_FIELDS, 'ticket')
            def revision(previous):
                record_contract(store, 'test', 'mission', dict(contract, scope=str(previous)),
                                expected_revision=previous, approval='approval-'+str(previous),
                                verify_approval=lambda *args: True)
            revision(0)
            self.host = Mock(store=store)
            self.host.reserve.side_effect = lambda *args, **kwargs: (revision(1) or True)
            with patch('agent_runtime.research_workers.subprocess.Popen') as spawn:
                with self.assertRaisesRegex(MissionStartDenied, 'stale-contract'):
                    self.run_child(root, '/bin/true', mission='mission')
                spawn.assert_not_called()
            self.host.settle.assert_called_once_with('one', 0, outcome='not_started')

    def test_endpoint_review_binds_validated_bytes_to_revision_and_incident(self):
        import json
        from agent_runtime.research_workers import run_endpoint_review
        digest = 'a'*64
        body = dict(source_sha256=digest,incidence='incident',limitations=['single seed'],continuation_prompt='compare')
        with patch('agent_runtime.research_workers.run_native_worker',return_value=0) as launch:
            self.assertEqual(run_endpoint_review(Mock(),{},incident='incident',comparison_sha256=digest,
                                                contract_revision=3,mission='m'),0)
        options = launch.call_args.kwargs
        self.assertEqual((options['artifact_name'],options['contract_revision']),('review.json',3))
        validate = options['validate_output']
        self.assertTrue(validate(json.dumps(body).encode()))
        for change in (dict(incidence='other'),dict(source_sha256='b'*64),dict(limitations=[' ']),
                       dict(continuation_prompt=[])):
            self.assertFalse(validate(json.dumps(dict(body,**change)).encode()))

    def test_output_collision_before_process_creation(self):
        self.host = Mock()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/'out').mkdir()
            (root/'out/codex-events.jsonl').write_text('old evidence')
            with self.assertRaises(FileExistsError):
                self.run_child(root, '/bin/true')
            self.host.settle.assert_called_once_with('one', 0, outcome='not_started')
            self.assertEqual((root/'out/codex-events.jsonl').read_text(), 'old evidence')

    def test_execve_failure_after_claim(self):
        self.host = Mock()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            binary = root/'unstartable'
            binary.write_text('#!/nonexistent-worker-interpreter\n')
            binary.chmod(0o700)
            with self.assertRaises(FileNotFoundError):
                self.run_child(root, str(binary))
            self.host.settle.assert_called_once_with('one', 0, outcome='not_started')

    def test_nonempty_rejection_record_cannot_accept_artifact(self):
        self.host = Mock()
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, 'without an accepted artifact'):
                self.run_child(Path(tmp), '/bin/true',
                               validate_output=lambda path: {'status': 'insufficient'})
            self.host.settle.assert_called_once_with('one', None, outcome='insufficient')
