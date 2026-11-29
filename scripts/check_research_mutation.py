"""Exercise recovery invariants in isolated copies on a CPU-only runner."""
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory


CASES = [
    ('mission_views','test_mission_graph',
     'MissionGraphTests.test_late_exit_preserves_latest_focused_scientific_summary',
     'if experiment not in focused_experiments or _is_attempt_exit(focused_experiments[experiment], node):',
     'if experiment not in focused_experiments:', "None != 'Length 12 reverses at the endpoint.'"),
    ('scripts/supervise_training_continuation','test_training_continuation_recovery',
     'SourceRecovery.test_terminal_wakeup_dispatches_configured_review_only_when_evidence_exists',
     "if contract['basis'][0] != self.c.get('existing_contract_revision',1):",
     "if self.reviewer() is None and contract['basis'][0] != self.c.get('existing_contract_revision',1):",
     'SuccessorReconciliationError not raised'),
    ('mission_intake','test_mission_intake',
     'Intake.test_release_readiness_requires_current_verified_acceptance_and_matching_ref',
     "if output.splitlines() != [release['commit']+'\\t'+ref]:",
     'if False:', 'True is not false'),
    ('mission_intake','test_mission_intake',
     'Intake.test_release_readiness_requires_current_verified_acceptance_and_matching_ref',
     'if current_acceptance(db,scope) != accepted:',
     'if False:', 'True is not false'),
    ('native_opinion', 'test_opinion_context',
     'OpinionContext.test_bound_digest_does_not_excuse_invalid_successor_reply',
     "if response['disposition'] not in SCHEMA['properties']['disposition']['enum']:",
     'if False:', 'True is not false'),
    ('native_opinion', 'test_opinion_context',
     'OpinionContext.test_receipt_recovery_preserves_unknown_model_usage',
     "self.admission.settle('opinion-'+key,used,outcome='released')",
     "self.admission.settle('opinion-'+key,used or 0,outcome='released')", 'expected call not found'),

    ('scripts/supervise_training_continuation','test_training_continuation_recovery',
     'SourceRecovery.test_restart_after_catalog_commit_before_continuation_ack',
     'self.record_followup(key,revision,response)\n        return True',
     'return True', 'RuntimeError not raised'),
    ('mission_outcomes','test_mission_graph',
     'MissionGraphTests.test_forked_graph_with_same_numeric_revision_cannot_reuse_approval',
     'state_sha256=sha(snap)', "state_sha256='omitted'", 'PermissionError not raised'),
    ('mission_outcomes','test_mission_graph',
     'MissionGraphTests.test_exhaustion_requires_negative_target_and_complete_research',
     "elif row.get('finding')!='satisfied':", "elif False:", 'ValueError not raised'),
    ('research_handoff','test_research_handoff',
     'OpinionDeliveryTests.test_crash_before_primary_creation_can_use_host_atomic_ensure',
     'if response is None and callable(ensure):', 'if False:', 'awaiting-opinion-receipt'),
    ('research_watchdog', 'test_research_watchdog',
     'LivenessTests.test_ambiguous_submission_recovers_original_execution',
     'receipt = reconcile(key) if reconcile else None', 'receipt = None', 'reconcile-dispatch'),
    ('mission_continuation', 'test_mission_continuation',
     'ContinuationCrashTests.test_supervisor_ack_precedes_retirement_and_verified_consumption',
     "if not host.source_stopped(row['source']) or not host.wake_ready(contract):",
     'if not host.wake_ready(contract):', "'claimed' != 'armed'"),
    ('mission_continuation', 'test_mission_continuation',
     'ContinuationCrashTests.test_restart_after_external_creation_and_duplicate_wake',
     'if verify(intent, session, json.loads(contract), json.loads(packed)) is not True:',
     'if False:', 'PermissionError not raised'),
    ('mission_state', 'test_mission_graph',
     'MissionGraphTests.test_counterevidence_survives_prune_restart_and_retry',
     "if kind == 'decision' and version != contract_revision:", 'if False:',
     "'h1' not found"),
]


def main():
    root = Path(__file__).resolve().parents[1]
    with TemporaryDirectory() as directory:
        clone = Path(directory)
        shutil.copytree(root/'agent_runtime', clone/'agent_runtime', ignore=shutil.ignore_patterns('__pycache__'))
        (clone/'scripts').mkdir()
        shutil.copy(root/'scripts/supervise_training_continuation.py',clone/'scripts')
        (clone/'tests').mkdir()
        (clone/'tests/__init__.py').touch()
        for module, suite, test, needle, replacement, signature in CASES:
            shutil.copy(root/f'tests/{suite}.py', clone/'tests')
            target = clone/(module+'.py') if '/' in module else clone/f'agent_runtime/{module}.py'
            original = target.read_text()
            if original.count(needle) != 1:
                raise ValueError(f'mutation no longer matches {module}: {needle}')
            command = [sys.executable, '-B', '-m', 'unittest', f'tests.{suite}.{test}']
            subprocess.run(command, cwd=clone, check=True)
            target.write_text(original.replace(needle, replacement))
            run = subprocess.run(command, cwd=clone, capture_output=True, text=True)
            target.write_text(original)
            if run.returncode != 1 or 'AssertionError' not in run.stderr or signature not in run.stderr:
                raise RuntimeError(f'unexpected mutation outcome for {test}: {run.stderr}')
            print(f'Detected {module}: {signature}')


if __name__ == '__main__':
    main()
