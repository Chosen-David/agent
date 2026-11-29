"""CPU-only producer/consumer integration with a deterministic review-writing child."""
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from agent_runtime.core import Store
from agent_runtime.research_workers import Admission, run_endpoint_review
from agent_runtime.research_watchdog import ResearchWatchdog
from agent_runtime.resource_governor import CONTRACT_FIELDS, authorize, record_contract
from scripts.supervise_training_continuation import ReviewSealError, TrainingHost


class EndpointDelivery(unittest.TestCase):
    def test_sealed_child_result_survives_reopen_and_rejects_replacement(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            admission = Admission(Store(root/'ledger'))
            scope = ('project','mission')
            authorize(admission.store,*scope,'goal-driven','grant')
            record_contract(admission.store,*scope,dict.fromkeys(CONTRACT_FIELDS,'grant'),
                            expected_revision=0,approval='grant',verify_approval=lambda *_:True)
            def worker(name):
                tree = root/name
                subprocess.run(['git','init','-q','-b','test-'+name,str(tree)],check=True)
                subprocess.run(['git','-C',str(tree),'-c','user.name=test','-c','user.email=test@localhost',
                                'commit','-q','--allow-empty','-m','fixture'],check=True)
                return dict(identity=name,task=name,worktree=str(tree),branch='test-'+name,output=str(tree/'out'))
            primary,critic = worker('primary'),worker('critic')
            from agent_runtime.research_workers import git,inspect_workers
            critic['expected_head'] = git(Path(critic['worktree']),'rev-parse','HEAD')
            with self.assertRaisesRegex(ValueError,'expected revision'):
                inspect_workers([dict(critic,expected_head='0'*40)])
            admission.reserve(primary,parent=None,project=scope[0],mission=scope[1],cycle='training',
                              budget=None,tokens=10,final_reserve=0)
            comparison = root/'comparison.json'
            comparison.write_text(json.dumps(dict(claim='job',owner='owner')))
            digest = hashlib.sha256(comparison.read_bytes()).hexdigest()
            target = Path(critic['output'])/'review.json'
            review = dict(source_sha256=digest,limitations=['one trial'],continuation_prompt='audit')
            def dispatch(role, incident, sample):
                self.assertEqual(role,'critic')
                review['incidence'] = incident
                child = root/'child'
                child.write_text("#!/usr/bin/env python3\nimport sys\nfrom pathlib import Path\nPath('out/prompt.bin').write_bytes(sys.stdin.buffer.read())\n"
                                 +"Path('out/review.json').write_text("+repr(json.dumps(review))+")\n")
                child.chmod(0o700)
                with patch('agent_runtime.worker_preflight.check',return_value='workspace-write'), \
                     patch('agent_runtime.handoff_basis.basis_context',return_value={'payload':'{}'}):
                    result = run_endpoint_review(admission,critic,incident=incident,comparison_sha256=digest,
                        contract_revision=1,codex=child,project=scope[0],mission=scope[1],cycle='training',
                        primary='primary',budget=None,tokens=10,final_reserve=0,root=root,basis={},request={},objective='fixture')
                self.assertEqual(result,0)
                received = (Path(critic['output'])/'prompt.bin').read_bytes()
                with admission.store.transaction() as db:
                    record = json.loads(db.execute('SELECT process_record FROM agent_claims WHERE identity=?',
                                                   (critic['identity'],)).fetchone()[0])
                self.assertEqual(record['prompt_utf8_bytes'],len(received))
                self.assertEqual(record['prompt_sha256'],hashlib.sha256(received).hexdigest())
                raise ConnectionError('lost watchdog acknowledgement')
            sample = dict(event='completion_claim',goal_state='unfinished',external_block=False,
                          active_consumer=False,evidence_sha256=digest,mission=scope[1])
            watchdog = ResearchWatchdog(admission.store)
            with self.assertRaisesRegex(ConnectionError,'lost watchdog'):
                watchdog.observe(root,sample,dispatch=dispatch)
            restarted = ResearchWatchdog(Store(root/'ledger'))
            host = TrainingHost.__new__(TrainingHost)
            host.admission = Admission(Store(root/'ledger'))
            host.scope = scope
            host.c = dict(critic_worker='critic',comparison=str(comparison),watchdog_project=str(root.resolve()))
            host.attempt_ref = dict(run_id='training',claim='job',owner='owner')
            self.assertIsNone(host.reviewer())
            # An unrelated stale revision must not consume a watchdog incident.
            from agent_runtime.mission_outcomes import dispatch_gate
            stale_sample = dict(sample,evidence_sha256='0'*64)
            self.assertEqual(restarted.observe(root,stale_sample,dispatch=lambda *_:self.fail('stale launch'),
                admission_gate=lambda db:dispatch_gate(db,scope,bound_revision=2)), 'stale-contract')
            with admission.store.transaction() as db:
                self.assertEqual(db.execute('SELECT count(*) FROM research_dispatch').fetchone()[0],1)
            with self.assertRaisesRegex(ValueError,'different watchdog incident'):
                host.reconcile_review_dispatch('unrelated')
            def duplicate(*args):
                self.fail('duplicate critic')
            self.assertEqual(restarted.observe(root,sample,dispatch=duplicate,
                             reconcile=host.reconcile_review_dispatch),'dispatched')
            self.assertEqual(restarted.observe(root,sample,dispatch=duplicate),'dispatched')
            self.assertEqual(host.reviewer()['critic_review'],review)
            host.c.update(contract=dict.fromkeys(CONTRACT_FIELDS,'grant'),contract_approval=dict(id='grant',
                sha256=hashlib.sha256(json.dumps(dict.fromkeys(CONTRACT_FIELDS,'grant'),sort_keys=True).encode()).hexdigest()))
            with patch.object(host,'attempt',return_value=dict(recorded_status='awaiting-validation',returncode=0)):
                self.assertEqual(host.dispatch_endpoint(),'dispatched')
            target.write_text(json.dumps(dict(review,continuation_prompt='different')))
            with patch.object(host,'attempt',return_value=dict(recorded_status='awaiting-validation',returncode=0)):
                with self.assertRaisesRegex(ReviewSealError,'digest'):
                    host.dispatch_endpoint()
            with self.assertRaisesRegex(ReviewSealError,'digest'):
                host.reviewer()
