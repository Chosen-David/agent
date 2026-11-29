"""Check that the disconnect regression detects loss of event reconciliation."""
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

root=Path(__file__).resolve().parents[1]
with TemporaryDirectory() as directory:
    clone=Path(directory)
    shutil.copytree(root/'agent_runtime',clone/'agent_runtime',ignore=shutil.ignore_patterns('__pycache__'))
    (clone/'tests').mkdir()
    (clone/'tests/__init__.py').touch()
    shutil.copy(root/'tests/test_research_watchdog.py',clone/'tests')
    target=clone/'agent_runtime/research_watchdog.py'
    original=target.read_text()
    needle='receipt = reconcile(key) if reconcile else None'
    if original.count(needle)!=1:
        raise ValueError('mutation no longer matches reconciliation path')
    test='tests.test_research_watchdog.LivenessTests.test_ambiguous_submission_recovers_original_execution'
    cmd=[sys.executable,'-B','-m','unittest',test]
    subprocess.run(cmd,cwd=clone,check=True)
    target.write_text(original.replace(needle,'receipt = None'))
    run=subprocess.run(cmd,cwd=clone,capture_output=True,text=True)
    if run.returncode!=1 or 'AssertionError' not in run.stderr or 'reconcile-dispatch' not in run.stderr:
        raise RuntimeError('mutation failed to expose the intended behavioral difference')
    print('Reconciliation mutation detected by ambiguous-submission regression.')
