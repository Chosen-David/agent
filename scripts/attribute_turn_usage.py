"""Attribute one Codex rollout's usage deltas to host-recorded turn triggers."""
import argparse
from collections import Counter, defaultdict
from datetime import datetime
import json
from pathlib import Path


def attribute(path, cutoff):
    groups = defaultdict(Counter)
    turns = Counter()
    previous = Counter()
    trigger = 'unattributed'
    active = None
    with path.open() as stream:
        for line in stream:
            record = json.loads(line)
            if datetime.fromisoformat(record['timestamp']) > cutoff or record['type'] != 'event_msg':
                continue
            event = record['payload']
            if event['type'] == 'task_started':
                active = event['turn_id']
                trigger = (event.get('turn_attribution') or {}).get('turn_trigger') or 'unattributed'
                turns[trigger] += 1
            elif event['type'] == 'task_complete' and event.get('turn_id') == active:
                active = None
                trigger = 'unattributed'
            elif event['type'] == 'token_count' and event.get('info'):
                info = event['info']
                total = Counter(info['total_token_usage'])
                if total == previous:
                    continue
                delta = total.copy()
                delta.subtract(previous)
                if min(delta.values()) < 0 or delta != Counter(info['last_token_usage']):
                    raise ValueError('non-contiguous backend usage counters')
                groups[trigger].update(delta)
                previous = total
    return {k:dict(turns=turns[k], usage=dict(groups[k])) for k in sorted(turns.keys() | groups.keys())}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('trace', type=Path)
    parser.add_argument('through_utc', type=datetime.fromisoformat)
    args = parser.parse_args()
    print(json.dumps(attribute(args.trace,args.through_utc),indent=2))
