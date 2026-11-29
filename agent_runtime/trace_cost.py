"""Offline usage attribution across native rollouts. Never emit prompt or tool content."""
from collections import Counter
import argparse
import hashlib
import os
import json
from pathlib import Path


FIELDS = ('input_tokens','cached_input_tokens','output_tokens','reasoning_output_tokens')


def profile(paths, *, prefix_bytes=None):
    responses = {}
    projections = []
    if prefix_bytes is not None and len(prefix_bytes) != len(paths):
        raise ValueError('one byte boundary per input required')
    for index, path in enumerate(paths):
        thread = None
        observed = Counter()
        local_responses = set()
        digest = hashlib.sha256()
        consumed = 0
        last_at = None
        with Path(path).open('rb') as lines:
            size = os.fstat(lines.fileno()).st_size
            limit = size if prefix_bytes is None else prefix_bytes[index]
            if type(limit) is not int or not 0 < limit <= size:
                raise ValueError('invalid trace byte boundary')
            while consumed < limit:
                line = lines.readline(limit-consumed)
                if not line.endswith(b'\n'):
                    if prefix_bytes is not None:
                        raise ValueError('requested boundary splits a JSONL record')
                    break
                consumed += len(line)
                digest.update(line)
                record = json.loads(line)
                last_at = record.get('timestamp')
                kind, data = record['type'], record['payload']
                if kind == 'session_meta' and thread is None:
                    thread = data['id']
                elif kind == 'response_item':
                    label = data.get('role', 'runtime')+'/'+data['type']
                    observed[label] += len(json.dumps(data, ensure_ascii=False, separators=(',',':')).encode())
                elif kind == 'token_usage_record':
                    identity = data['response_id']
                    if not isinstance(identity,str) or not identity or not data.get('thread_id'):
                        raise ValueError('missing server response identity')
                    local_responses.add(identity)
                    values = data['usage']
                    if any(type(values.get(k)) is not int or values[k]<0 for k in FIELDS):
                        raise ValueError('invalid measured usage')
                    counts = {k:values[k] for k in FIELDS}
                    if (counts['cached_input_tokens']>counts['input_tokens'] or
                            counts['reasoning_output_tokens']>counts['output_tokens'] or
                            values['total_tokens']!=counts['input_tokens']+counts['output_tokens']):
                        raise ValueError('inconsistent measured usage')
                    if responses.setdefault(identity,counts) != counts:
                        raise ValueError('conflicting server records for the same response')
        if not thread:
            raise ValueError('missing session identity')
        if not local_responses:
            raise ValueError('no response-level usage available for '+thread)
        projections.append(dict(thread=thread, prefix_bytes=consumed, prefix_sha256=digest.hexdigest(),
                                through_timestamp=last_at, visible_responses=len(local_responses),
                                response_item_json_bytes=dict(sorted(observed.items()))))
    if not responses:
        raise ValueError('no response-level usage available')
    totals = {k:sum(c[k] for c in responses.values()) for k in FIELDS}
    totals['uncached_input_tokens'] = totals['input_tokens']-totals['cached_input_tokens']
    return dict(unique_responses=len(responses), usage=totals, traces=projections,
                scope='Token sums are deduplicated by response ID. Per-file byte counts measure serialized visible records, not tokens or billed input. Hidden prompts and tool-result utility are unobserved.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('rollouts', type=Path, nargs='+')
    parser.add_argument('--prefix-bytes', type=int, action='append', help='exact complete-line boundary per input')
    args = parser.parse_args()
    print(json.dumps(profile(args.rollouts, prefix_bytes=args.prefix_bytes), indent=2))
