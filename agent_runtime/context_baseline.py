"""Offline accounting for a fresh worker with a matching native rollout.

Emits counters and input digests only. Raw prompts, responses and tool data
stay in the host trace store. A single observation does not grade the mission.
"""
import argparse
import hashlib
import json
from pathlib import Path

from .token_usage import worker_turn_usage


def summarize(events_path, rollout_path):
    events = Path(events_path).read_bytes()
    usage = worker_turn_usage(events.splitlines())
    digest = hashlib.sha256()
    session_ids = []
    fields = ('input_tokens', 'cached_input_tokens', 'output_tokens', 'total_tokens')
    previous = dict.fromkeys(fields, 0)
    first_input = None
    calls = 0
    with Path(rollout_path).open('rb') as stream:
        for line in stream:
            digest.update(line)
            event = json.loads(line)
            payload = event['payload']
            if event['type'] == 'session_meta':
                session_ids.append(payload['id'])
            if event['type'] != 'event_msg' or payload.get('type') != 'token_count':
                continue
            info = payload.get('info')
            if info is None:
                continue
            current = {key: info['total_token_usage'][key] for key in fields}
            last = {key: info['last_token_usage'][key] for key in fields}
            if any(type(n) is not int or n < 0 for n in (*current.values(), *last.values())):
                raise ValueError('invalid rollout counters')
            if current == previous:
                continue
            if any(current[k] != previous[k] + last[k] for k in fields):
                raise ValueError('incomplete or inconsistent rollout')
            if last['total_tokens'] != last['input_tokens'] + last['output_tokens'] or last['cached_input_tokens'] > last['input_tokens']:
                raise ValueError('inconsistent rollout token arithmetic')
            if first_input is None:
                first_input = last['input_tokens']
            previous = current
            calls += 1
    if session_ids != [usage['thread_id']] or not calls or any(previous[k] != usage[k] for k in fields):
        raise ValueError('terminal counters or thread identity differ from native worker')
    return dict(usage, initial_input_tokens=first_input, counted_inferences=calls,
                uncached_input_tokens=usage['input_tokens'] - usage['cached_input_tokens'],
                events_sha256=hashlib.sha256(events).hexdigest(), rollout_sha256=digest.hexdigest())


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('events')
    parser.add_argument('rollout')
    args = parser.parse_args()
    print(json.dumps(summarize(args.events, args.rollout), indent=2))
