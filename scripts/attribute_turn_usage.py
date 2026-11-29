"""Attribute one Codex rollout's usage deltas to host-recorded turn triggers."""
import argparse
from collections import Counter, defaultdict
from datetime import datetime
import json
import re
import subprocess
from pathlib import Path


def commit_receipt_turns(path, cutoff, repo, revision):
    """Match branch commit output against the subject and SHA of reachable commits."""
    history = subprocess.check_output(['git','-C',str(repo),'log','--format=%H%x09%s',revision],text=True)
    subjects = dict(line.split('\t',1) for line in history.splitlines())
    matches = set()
    active = None
    with path.open() as stream:
        for line in stream:
            record = json.loads(line)
            if datetime.fromisoformat(record['timestamp']) > cutoff:
                continue
            event = record['payload']
            if record['type'] == 'event_msg':
                if event['type'] == 'task_started':
                    active = event['turn_id']
                elif event['type'] == 'task_complete' and event.get('turn_id') == active:
                    active = None
            if not active or record['type'] != 'response_item' or event['type'] != 'custom_tool_call_output':
                continue
            for item in event.get('output',[]):
                if not isinstance(item,dict):
                    continue
                output = item.get('text','')
                for match in re.finditer(r'\[mission-harness-v2 ([0-9a-f]{7,40})\] ',output):
                    candidates = [subject for sha,subject in subjects.items() if sha.startswith(match[1])]
                    if len(candidates)==1 and output[match.end():].startswith(candidates[0]):
                        matches.add(active)
    return matches


def attribute(path, cutoff, *, receipt_turns=None):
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
                if receipt_turns is not None:
                    trigger += '/commit-receipt' if active in receipt_turns else '/no-matched-receipt'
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
    parser.add_argument('--commit-history',type=Path,help='split turns by matched branch commit output')
    parser.add_argument('--revision',default='HEAD')
    args = parser.parse_args()
    receipts = None if args.commit_history is None else commit_receipt_turns(
        args.trace,args.through_utc,args.commit_history,args.revision)
    print(json.dumps(attribute(args.trace,args.through_utc,receipt_turns=receipts),indent=2))
