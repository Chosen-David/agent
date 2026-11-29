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
            path.write_bytes(b'original')
            def validate(body):
                path.write_bytes(b'replaced')
                return body == b'original'
            self.run_child(root, '/bin/true', artifact_name='review.json', validate_output=validate)
            record = self.host.record_process.call_args.args[1]
            self.assertEqual(record['accepted_artifact'],
                {'name':'review.json', 'sha256':hashlib.sha256(b'original').hexdigest()})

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
