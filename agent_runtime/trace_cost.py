"""Offline usage attribution across native rollouts. Never emit prompt or tool content."""
from collections import Counter
import argparse
import json
from pathlib import Path


FIELDS = ('input_tokens','cached_input_tokens','output_tokens','reasoning_output_tokens')


def profile(paths):
    responses = {}
    projections = []
    for path in paths:
        thread = None
        observed = Counter()
        local_responses = set()
        with Path(path).open(encoding='utf-8') as lines:
            for line in lines:
                record = json.loads(line)
                kind, data = record['type'], record['payload']
                if kind == 'session_meta':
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
        projections.append(dict(thread=thread, visible_responses=len(local_responses),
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
    print(json.dumps(profile(parser.parse_args().rollouts), indent=2))
