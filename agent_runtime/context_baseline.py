"""Offline accounting for a fresh worker with a matching native rollout.

Emits counters and input digests only. Raw prompts, responses and tool data
stay in the host trace store. A single observation does not grade the mission.
"""
import argparse
import hashlib
import json
from pathlib import Path

from .token_usage import worker_turn_usage


def summarize(events_path, rollout_path, *, details=False):
    events = Path(events_path).read_bytes()
    usage = worker_turn_usage(events.splitlines())
    digest = hashlib.sha256()
    session_ids = []
    fields = ('input_tokens', 'cached_input_tokens', 'output_tokens', 'total_tokens')
    previous = dict.fromkeys(fields, 0)
    first_input = None
    calls = 0
    model_ids = set()
    measurements = []
    with Path(rollout_path).open('rb') as stream:
        for line in stream:
            digest.update(line)
            event = json.loads(line)
            payload = event['payload']
            if event['type'] == 'turn_context' and payload.get('model'):
                model_ids.add(payload['model'])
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
            if details:
                measurements.append(dict(last, reasoning_output_tokens=info['last_token_usage'].get('reasoning_output_tokens')))
            previous = current
            calls += 1
    if session_ids != [usage['thread_id']] or not calls or any(previous[k] != usage[k] for k in fields):
        raise ValueError('terminal counters or thread identity differ from native worker')
    result = dict(usage, initial_input_tokens=first_input, counted_inferences=calls,
                uncached_input_tokens=usage['input_tokens'] - usage['cached_input_tokens'],
                events_sha256=hashlib.sha256(events).hexdigest(), rollout_sha256=digest.hexdigest())

    if details:
        commands = []
        seen = {}
        for line in events.splitlines():
            event = json.loads(line)
            item = event.get('item', {})
            if event['type'] != 'item.completed' or item.get('type') != 'command_execution':
                continue
            output = item.get('aggregated_output')
            if not isinstance(output, str):
                commands.append(dict(id=item['id'],output_bytes=None))
                continue
            raw = output.encode('utf-8')
            fingerprint = hashlib.sha256(raw).hexdigest()
            commands.append(dict(id=item['id'],output_bytes=len(raw),output_sha256=fingerprint,
                                 identical_output_to=seen.get(fingerprint)))
            seen.setdefault(fingerprint,item['id'])
        result.update(model_ids=sorted(model_ids),inferences=measurements,command_outputs=commands)
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('events')
    parser.add_argument('rollout')
    parser.add_argument('--details',action='store_true',help='include per-call usage and visible tool-output byte counts')
    args = parser.parse_args()
    print(json.dumps(summarize(args.events, args.rollout, details=args.details), indent=2))
