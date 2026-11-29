"""Host adapter for reproducing a preapproved, deterministic JSON result on CPU.

The operator supplies a trusted Python producer and an independently validated
reference. The proposal never selects a program. A missing completion record
after submission requires reconciliation against the original directory.
"""
import fcntl
import hashlib
import json
import os
import re
import signal
from pathlib import Path
import subprocess
import sys
import threading


def digest(data):
    return hashlib.sha256(data).hexdigest()


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def sync_directory(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


class FollowupReconciliationRequired(RuntimeError):
    """An existing execution has evidence but no authenticated outcome."""


def read_receipt(target):
    try:
        data = (target/'receipt.json').read_bytes()
    except FileNotFoundError:
        return None
    try:
        receipt = json.loads(data)
    except ValueError as error:
        raise FollowupReconciliationRequired('CPU receipt contains unreadable JSON') from error
    if not isinstance(receipt, dict) or type(receipt.get('returncode')) is not int:
        raise FollowupReconciliationRequired('CPU receipt lacks a valid exit status')
    sync_directory(target)
    return receipt


class CPUReproduction:
    def __init__(self, directory, proposal, script, script_sha256, result_sha256, timeout, input_sha256=None):
        self.directory = Path(directory).resolve(strict=True)
        self.proposal_digest = digest(canonical(proposal))
        self.script = Path(script).resolve(strict=True)
        if type(timeout) != int or timeout < 1:
            raise ValueError('positive wall time required')
        self.binding = dict(proposal_sha256=self.proposal_digest, script=str(self.script),
                            script_sha256=script_sha256, expected_json_sha256=result_sha256,
                            timeout_seconds=timeout, output=str(self.directory))
        if input_sha256 is not None:
            if not isinstance(input_sha256,dict) or not all(
                    isinstance(path,str) and Path(path).is_absolute() and
                    isinstance(checksum,str) and re.fullmatch('[0-9a-f]{64}',checksum)
                    for path,checksum in input_sha256.items()):
                raise ValueError('CPU inputs require absolute paths and SHA-256 digests')
            self.binding['input_sha256'] = dict(input_sha256)

    def authorize_followup(self, proposal):
        if digest(canonical(proposal)) == self.proposal_digest:
            return dict(self.binding)

    def ensure_followup(self, key, proposal, binding):
        if binding is None or key != proposal['task'] or binding != self.authorize_followup(proposal):
            raise ValueError('unbound CPU calculation')
        target = self.directory / self.proposal_digest
        receipt = read_receipt(target)
        if receipt is not None:
            return receipt
        lease = target.with_suffix('.launch-lock')
        if target.exists() and not lease.exists():
            # Existing submissions by the pre-lock runner may still be live.
            return None
        with lease.open('a+b') as owner:
            try:
                fcntl.flock(owner,fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return None
            receipt = read_receipt(target)
            if receipt is not None:
                return receipt
            target.mkdir(mode=0o700,exist_ok=True)
            sync_directory(self.directory)
            if any(target.iterdir()):
                raise FollowupReconciliationRequired('CPU producer left artifacts without a receipt; reconcile original output')
            # The helper inherits the same locked file description before the
            # submitter can exit. Closing the parent descriptor transfers ownership.
            process = subprocess.Popen([sys.executable,'-I',__file__,str(target),canonical(binding).decode()],
                                       cwd=target, start_new_session=True, stdin=subprocess.DEVNULL,
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                       pass_fds=(owner.fileno(),),env=dict(PATH=os.defpath,CUDA_VISIBLE_DEVICES=''))
        threading.Thread(target=process.wait,daemon=True).start()
        return None

    def lookup_followup(self, key, proposal, binding):
        if binding is None or key != proposal['task'] or binding != self.authorize_followup(proposal):
            raise ValueError('unbound CPU calculation')
        target = self.directory/self.proposal_digest
        return read_receipt(target)

    def verify_followup(self, key, proposal, binding, receipt):
        if binding is None or key != proposal['task'] or binding != self.authorize_followup(proposal):
            return False
        target = self.directory/self.proposal_digest
        if not isinstance(receipt, dict) or receipt.get('returncode') != 0:
            return False
        try:
            stored = json.loads((target/'receipt.json').read_bytes())
            if stored != receipt or receipt.get('binding_sha256') != digest(canonical(binding)):
                return False
            value = json.loads((target/'result.json').read_bytes())
            return digest(canonical(value)) == receipt.get('json_sha256') == binding['expected_json_sha256']
        except (OSError, ValueError):
            return False


class CPUProposalSet:
    """Route exact approved proposals to their original CPU reproduction adapters."""

    def __init__(self, adapters):
        self.adapters = {adapter.proposal_digest:adapter for adapter in adapters}
        if not adapters or len(self.adapters) != len(adapters):
            raise ValueError('CPU policies require distinct, nonempty proposal choices')

    def select(self, proposal):
        return self.adapters.get(digest(canonical(proposal)))

    def authorize_followup(self, proposal):
        adapter = self.select(proposal)
        return adapter.authorize_followup(proposal) if adapter else None

    def ensure_followup(self, key, proposal, binding):
        adapter = self.select(proposal)
        if adapter is None:
            raise ValueError('unbound CPU calculation')
        return adapter.ensure_followup(key,proposal,binding)

    def lookup_followup(self, key, proposal, binding):
        adapter = self.select(proposal)
        return adapter.lookup_followup(key,proposal,binding) if adapter else None

    def verify_followup(self, key, proposal, binding, receipt):
        adapter = self.select(proposal)
        return bool(adapter and adapter.verify_followup(key,proposal,binding,receipt))


def calculate(target, binding):
    status = dict(binding_sha256=digest(canonical(binding)), host_pid=os.getpid(),
                  boot_id=Path('/proc/sys/kernel/random/boot_id').read_text().strip())
    try:
        run_producer(target, binding, status)
    except (OSError, ValueError) as error:
        status.update(returncode=1, error=str(error))
    tmp = target/'receipt.tmp'
    with tmp.open('wb') as stream:
        stream.write(canonical(status))
        stream.flush()
        os.fsync(stream.fileno())
    tmp.replace(target/'receipt.json')
    sync_directory(target)


def run_producer(target, binding, status):
    script = Path(binding['script'])
    source = script.read_bytes()
    if digest(source) != binding['script_sha256']:
        raise ValueError('producer changed since approval')
    verify_inputs(binding)
    # Execute the checked bytes while retaining __file__ for source-relative inputs.
    runner = "import sys;p=sys.argv[1];exec(compile(sys.stdin.buffer.read(),p,'exec'),{'__name__':'__main__','__file__':p})"
    with (target/'result.json').open('xb') as output, (target/'stderr').open('xb') as errors:
        # Persist launch evidence before the producer can cause any effects.
        sync_directory(target)
        with subprocess.Popen([sys.executable,'-I','-c',runner,str(script)],stdin=subprocess.PIPE,
                              stdout=output,stderr=errors,start_new_session=True) as child:
            status['producer_pid'] = child.pid
            try:
                child.communicate(source,timeout=binding['timeout_seconds'])
            except subprocess.TimeoutExpired:
                status['timed_out'] = True
                os.killpg(child.pid, signal.SIGKILL)
                child.communicate()
            status['returncode'] = 124 if status.get('timed_out') else child.returncode
        os.fsync(output.fileno())
        os.fsync(errors.fileno())
    if status['returncode']==0:
        verify_inputs(binding)
        status['json_sha256'] = digest(canonical(json.loads((target/'result.json').read_bytes())))


def verify_inputs(binding):
    for path, expected in binding.get('input_sha256',{}).items():
        with open(path,'rb') as stream:
            observed = hashlib.file_digest(stream,'sha256').hexdigest()
        if observed != expected:
            raise ValueError('CPU input digest mismatch: '+path)


if __name__=='__main__':
    calculate(Path(sys.argv[1]),json.loads(sys.argv[2]))
