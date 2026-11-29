"""Strict server accounting for a fresh one-turn, no-tool Codex short probe."""
import json


def _usage_object(value, label):
    if not isinstance(value, dict):
        raise ValueError(label + ' must be an object')
    return value


def _usage_items(value):
    if not isinstance(value, list) or any(not isinstance(item, dict) for item in value):
        raise ValueError('native turn items must be a list of objects')
    return value


def short_appserver_usage(events, thread_id, turn_id):
    """Account one fresh no-tool RPC turn; never sum cumulative updates."""
    if any(not isinstance(identity, str) or not identity for identity in (thread_id, turn_id)):
        raise ValueError('nonempty thread and turn identities are required')
    starts = []
    completed = []
    snapshots = []
    done = False
    allowed_items = {'userMessage', 'agentMessage', 'reasoning'}
    for event in events:
        event = _usage_object(event, 'native event')
        method = event.get('method', '')
        params = _usage_object(event.get('params', {}), 'native params')
        if method == 'error':
            raise ValueError('server error during probe')
        if params.get('threadId') != thread_id:
            continue
        if method in ('turn/started', 'turn/completed'):
            turn = _usage_object(params.get('turn', {}), 'native turn')
            if turn.get('id') != turn_id:
                raise ValueError('unexpected turn on fresh probe thread')
            if done:
                raise ValueError('duplicate or out-of-order terminal event')
            if method == 'turn/started':
                starts.append(turn)
            else:
                if not starts or turn.get('status') != 'completed' or turn.get('error'):
                    raise ValueError('probe turn did not successfully complete')
                if any(i.get('type') not in allowed_items for i in _usage_items(turn.get('items', []))):
                    raise ValueError('probe executed tools or other work')
                completed.append(turn)
                done = True
        elif method == 'thread/tokenUsage/updated':
            if done or not starts or params.get('turnId') != turn_id:
                raise ValueError('usage outside active fresh turn')
            snapshots.append(_usage_object(params.get('tokenUsage', {}), 'native usage'))
        elif method in ('item/started', 'item/completed'):
            if done or not starts or params.get('turnId') != turn_id:
                raise ValueError('item outside active fresh turn')
            if _usage_object(params.get('item', {}), 'native item').get('type') not in allowed_items:
                raise ValueError('probe executed tools or other work')
    if len(starts) != 1 or len(completed) != 1 or not snapshots:
        raise ValueError('one complete fresh turn and server usage are required')
    snapshot = snapshots[-1]
    last = _usage_object(snapshot.get('last', {}), 'current usage')
    total = _usage_object(snapshot.get('total', {}), 'cumulative usage')
    keys = ('inputTokens', 'cachedInputTokens', 'outputTokens', 'totalTokens', 'reasoningOutputTokens')
    if any(type(counts.get(k)) is not int or counts[k] < 0
           for counts in (last, total) for k in keys):
        raise ValueError('missing/noninteger server token usage')
    if any(total.get(k) != last[k] for k in keys):
        raise ValueError('cumulative history on purported fresh thread')
    if (last['totalTokens'] != last['inputTokens'] + last['outputTokens'] or
            last['cachedInputTokens'] > last['inputTokens'] or
            last['reasoningOutputTokens'] > last['outputTokens']):
        raise ValueError('inconsistent server token accounting')
    return {'thread_id': thread_id, 'turn_id': turn_id,
            'input_tokens': last['inputTokens'], 'cached_input_tokens': last['cachedInputTokens'],
            'output_tokens': last['outputTokens'], 'total_tokens': last['totalTokens'],
            'reasoning_output_tokens': last['reasoningOutputTokens'],
            'source': 'Codex app-server final fresh-turn tokenUsage snapshot',
            'scope': 'one no-tool inference turn; cache not subtracted; development/this chat excluded'}

def _fresh_cli_usage(lines, *, allow_tools):
    phase = 'new'
    thread_id = None
    usage = None
    for line in lines:
        try:
            event = json.loads(line)
        except (ValueError, TypeError) as exc:
            raise ValueError('damaged stdout JSONL; stderr must be captured separately') from exc
        if not isinstance(event, dict) or not isinstance(event.get('type'), str):
            raise ValueError('invalid stdout event')
        kind = event['type']
        if kind == 'thread.started' and phase == 'new':
            thread_id = event.get('thread_id')
            phase = 'thread'
        elif kind == 'turn.started' and phase == 'thread':
            phase = 'turn'
        elif kind == 'turn.completed' and phase == 'turn':
            usage = event.get('usage')
            phase = 'done'
        elif kind.startswith('item.') and phase == 'turn':
            if not allow_tools and _usage_object(event.get('item', {}), 'probe item').get('type') not in ('agent_message','reasoning'):
                raise ValueError('probe executed tools or other work; bounded no-tool accounting is invalid')
        else:
            raise ValueError('unexpected or out-of-order event; require one fresh complete turn')
    if phase != 'done':
        raise ValueError('incomplete fresh turn')
    required = ('input_tokens','cached_input_tokens','output_tokens')
    if not isinstance(usage,dict) or any(type(usage.get(k)) is not int or usage[k] < 0 for k in required):
        raise ValueError('missing/noninteger server token usage')
    if usage['cached_input_tokens'] > usage['input_tokens']:
        raise ValueError('cached input must be a subset, not extra tokens')
    if not isinstance(thread_id,str) or not thread_id:
        raise ValueError('missing fresh thread identity')
    optional = {}
    for field, maximum in (('reasoning_output_tokens','output_tokens'), ('cache_write_input_tokens','input_tokens')):
        if field in usage and usage[field] is not None:
            count = usage[field]
            if type(count) is not int or not 0 <= count <= usage[maximum]:
                raise ValueError('invalid optional token usage: ' + field)
            optional[field] = count
    return {**optional, 'thread_id':thread_id, 'input_tokens':usage['input_tokens'],
            'cached_input_tokens':usage['cached_input_tokens'], 'output_tokens':usage['output_tokens'],
            'total_tokens':usage['input_tokens'] + usage['output_tokens'],
            'source':'Codex fresh single turn.completed server usage',
            'scope': ('fresh native worker turn including tools' if allow_tools else
                      'whole short no-tool inference turn; cached input not subtracted; development/this chat excluded')}


def short_probe_usage(lines):
    return _fresh_cli_usage(lines, allow_tools=False)


def worker_turn_usage(lines):
    return _fresh_cli_usage(lines, allow_tools=True)
