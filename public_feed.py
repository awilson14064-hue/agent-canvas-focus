"""Bounded, read-only summaries of a Codex thread's public event stream.

Only structured public item completions and lifecycle metadata are eligible.
Reasoning, user/realtime transcripts, tool bodies, diffs and outputs are never
displayed. The cursor is a position token, not a command or filesystem path.
"""
from __future__ import annotations

import argparse
import base64
from contextlib import closing
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import unicodedata

MAX_READ = 2 * 1024 * 1024
MAX_TEXT = 280
MAX_SEEN = 128
STATES = {'unknown', 'working', 'complete', 'attention'}
UUID = re.compile(r'^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$')
ANSI = re.compile(r'\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\))')


def public_text(value, limit=MAX_TEXT):
    if not isinstance(value, str):
        return ''
    value = ANSI.sub('', value[:16384])
    value = re.sub(r'```.*?(?:```|$)', ' ', value, flags=re.S)
    value = re.sub(r'`[^`]*(?:`|$)', '[technical detail]', value)
    value = re.sub(r'-----BEGIN [^-]*PRIVATE KEY-----.*?(?:-----END [^-]*PRIVATE KEY-----|$)',
                   '[private material omitted]', value, flags=re.S)
    value = re.sub(r'\[([^\]]+)\]\([^)]*\)', r'\1', value)
    value = re.sub(r'https?://\S+', '[link]', value)
    value = re.sub(r'(?<!\w)(?:/home/|/run/|/tmp/|/dev/|~/)[^\s,;]+', '[file]', value)
    value = re.sub(r'\b(?:sk-[A-Za-z0-9_-]{12,}|gh[pousr]_[A-Za-z0-9]{16,}|github_pat_[A-Za-z0-9_]{16,})\b',
                   '[credential omitted]', value)
    value = re.sub(r'''(?i)\b(api[_ -]?key|access[_ -]?token|password|secret)\s*[:=]\s*["']?[^\s,;"']+''',
                   r'\1=[credential omitted]', value)
    value = ''.join(' ' if unicodedata.category(c).startswith('C') else c for c in value)
    value = ' '.join(value.split())
    return value if len(value) <= limit else value[:limit-1].rstrip() + '…'


def names(values):
    result = []
    for value in values:
        if not isinstance(value, str):
            continue
        name = public_text(value.replace('\\', '/').rsplit('/', 1)[-1], 60)
        if name and name not in result:
            result.append(name)
        if len(result) == 3:
            break
    return result


def summarize(row, session):
    """Return (public event or None, lifecycle state or None)."""
    if not isinstance(row, dict):
        return None, None
    p = row.get('payload')
    if not isinstance(p, dict):
        return None, None
    if row.get('type') == 'response_item':
        # Canonical public messages are a fallback when a client omits wrapped
        # item_completed events. Reuse the same ID so both shapes deduplicate.
        if (p.get('type') != 'message' or p.get('role') != 'assistant'
                or p.get('phase') not in ('commentary','final_answer')
                or p.get('status') not in (None,'completed')):
            return None, None
        return summarize(dict(type='event_msg', timestamp=row.get('timestamp'),
            payload=dict(type='item_completed',thread_id=session,item=dict(
                type='AgentMessage',id=p.get('id'),phase=p.get('phase'),content=p.get('content')))),session)
    if row.get('type') != 'event_msg':
        return None, None
    if p.get('thread_id') not in (None, session):
        return None, None
    kind = p.get('type')
    lifecycle = {
        'task_started': ('working', 'Started working'),
        'task_complete': ('attention' if p.get('error') else 'complete',
                          'This step needs attention' if p.get('error') else 'Finished this step'),
        'turn_aborted': ('attention', 'Work was interrupted'),
        'task_cancelled': ('attention', 'Work was cancelled'),
        'error': ('attention', 'A problem needs attention'),
        'stream_error': ('attention', 'The connection needs attention'),
    }
    stamp = row.get('timestamp')
    stamp = stamp if isinstance(stamp, str) and re.fullmatch(r'[0-9TZ:+.\-]{10,40}', stamp) else None
    if kind in lifecycle:
        state, text = lifecycle[kind]
        turn = p.get('turn_id')
        turn = turn if isinstance(turn,str) and re.fullmatch(r'[A-Za-z0-9._:-]{1,160}',turn) else stamp or ''
        ident = 'lifecycle:' + kind + ':' + turn
        return dict(id=ident, timestamp=stamp, category=state, text=text), state
    if kind != 'item_completed' or not isinstance(p.get('item'), dict):
        return None, None
    item = p['item']
    typ = item.get('type')
    # An allowlist is intentional: new internal event types are not public by default.
    if typ not in ('AgentMessage', 'CommandExecution', 'FileChange', 'ImageView', 'SubAgentActivity'):
        return None, None
    status = item.get('status') if item.get('status') in ('completed', 'failed', 'in_progress', 'cancelled') else None
    targets = []
    if typ == 'AgentMessage':
        if item.get('phase') not in ('commentary', 'final_answer'):
            return None, None
        content = item.get('content')
        if not isinstance(content, list):
            return None, None
        text = public_text(' '.join(b.get('text', '') for b in content
                                   if isinstance(b, dict) and b.get('type') in ('Text', 'text', 'output_text')
                                   and isinstance(b.get('text'), str)))
        category = 'update'
        if not text:
            return None, None
    elif typ == 'CommandExecution':
        parsed = item.get('parsed_cmd')
        parsed = [c for c in parsed if isinstance(c, dict)] if isinstance(parsed, list) else []
        kinds = {c.get('type') for c in parsed}
        if kinds and kinds <= {'read', 'search', 'list_files'}:
            if kinds == {'search'}:
                category, text = 'searching', 'Looked for matching information'
            elif kinds == {'list_files'}:
                category, text = 'reading', 'Looked through project files'
            else:
                category, text = 'reading', 'Read through files'
            targets = names(c.get('name') for c in parsed if c.get('type') == 'read')
        else:
            category, text = 'working', 'Ran a task'
        if status == 'failed':
            category, text = 'attention', 'A task reported a problem'
        elif status == 'cancelled':
            category, text = 'attention', 'A task was cancelled'
    elif typ == 'FileChange':
        changes = item.get('changes')
        count = len(changes) if isinstance(changes, dict) else 0
        targets = names(changes) if isinstance(changes, dict) else []
        category = 'editing'
        text = f'Updated {count} file' + ('' if count == 1 else 's') if count else 'Updated files'
        if status == 'failed':
            category, text = 'attention', 'A file change needs another look'
    elif typ == 'ImageView':
        category, text = 'viewing', 'Checked the appearance'
    else:
        action = item.get('kind')
        if action == 'started':
            category, text = 'delegating', 'Asked a helper to take a look'
        elif action in ('completed', 'finished'):
            category, text = 'delegating', 'A helper finished its check'
        elif action in ('failed', 'errored'):
            category, text = 'attention', 'A helper needs attention'
        else:
            return None, None
    ident = item.get('id')
    if not isinstance(ident, str) or not re.fullmatch(r'[A-Za-z0-9._:-]{1,160}',ident):
        # Missing IDs still deduplicate equivalent summaries at one timestamp.
        ident = hashlib.sha256(json.dumps([typ, stamp, category, text, targets]).encode()).hexdigest()[:24]
    result = dict(id='item:' + ident, timestamp=stamp, category=category, text=text)
    if typ == 'AgentMessage':
        result['phase'] = item['phase']
    elif typ == 'SubAgentActivity':
        result['id'] += ':' + item['kind']
    elif typ == 'CommandExecution' and status:
        result['id'] += ':' + status
    if targets:
        result['files'] = targets
    if status:
        result['status'] = status
    return result, None


def resolve_rollout(session, home=None):
    if not isinstance(session, str) or not UUID.fullmatch(session):
        raise ValueError('Use a valid session UUID')
    home = Path(home) if home is not None else Path.home() / '.codex'
    databases = list(home.glob('state_*.sqlite'))
    if not databases:
        raise ValueError('No local thread index is available')
    db = max(databases, key=lambda p: p.stat().st_mtime)
    with closing(sqlite3.connect(db.resolve().as_uri() + '?mode=ro', uri=True, timeout=.3)) as connection:
        row = connection.execute('select rollout_path from threads where id=?', (session,)).fetchone()
    if not row or not isinstance(row[0], str):
        raise ValueError('The selected thread is not in the local index')
    return Path(row[0])


def _decode(cursor, session):
    if cursor is None:
        return None
    if not isinstance(cursor, str) or len(cursor) > 32768:
        raise ValueError('Invalid feed cursor')
    try:
        c = json.loads(base64.urlsafe_b64decode(cursor.encode('ascii')))
        assert c['v'] == 1 and c['session'] == session
        assert all(type(c[k]) is int and c[k] >= 0 for k in ('dev', 'ino', 'offset'))
        assert type(c['discard']) is bool and c['state'] in STATES
        assert isinstance(c['anchor'], str) and re.fullmatch(r'[0-9a-f]{64}', c['anchor'])
        assert isinstance(c['seen'], list) and len(c['seen']) <= MAX_SEEN
        assert all(isinstance(i, str) and len(i) <= 512 for i in c['seen'])
        return c
    except (ValueError, KeyError, TypeError, AssertionError, UnicodeError):
        raise ValueError('Invalid feed cursor') from None


def _anchor(source, offset):
    source.seek(max(0, offset-64))
    return hashlib.sha256(source.read(min(offset, 64))).hexdigest()


def read_feed(session, cursor=None, limit=12, home=None):
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError('Choose a limit from 1 to 100')
    path = resolve_rollout(session, home)
    previous = _decode(cursor, session)
    with path.open('rb') as source:
        import os
        stat = os.fstat(source.fileno())
        valid = previous is not None and (previous['dev'], previous['ino']) == (stat.st_dev, stat.st_ino)
        valid = valid and previous['offset'] <= stat.st_size and _anchor(source, previous['offset']) == previous['anchor']
        reset = previous is not None and not valid
        offset = previous['offset'] if valid else max(0, stat.st_size-MAX_READ)
        discard = previous['discard'] if valid else offset > 0
        state = previous['state'] if valid else 'unknown'
        seen = list(previous['seen']) if valid else []
        source.seek(offset)
        raw = source.read(MAX_READ)
        if discard:
            cut = raw.find(b'\n')
            if cut < 0:
                offset += len(raw)
                raw = b''
            else:
                offset += cut+1
                raw = raw[cut+1:]
                discard = False
        end = raw.rfind(b'\n')
        events = []
        if end >= 0:
            for line in raw[:end+1].splitlines():
                try:
                    item, new_state = summarize(json.loads(line), session)
                except (ValueError, TypeError, AttributeError):
                    continue
                if new_state is not None:
                    state = new_state
                if item and item['id'] not in seen:
                    events.append(item)
                    seen = (seen + [item['id']])[-MAX_SEEN:]
            offset += end+1
        elif len(raw) == MAX_READ:
            # One oversized record must not permanently stall the stream.
            offset += len(raw)
            discard = True
        c = dict(v=1, session=session, dev=stat.st_dev, ino=stat.st_ino,
                 offset=offset, anchor=_anchor(source, offset), discard=discard,
                 state=state, seen=seen)
    token = base64.urlsafe_b64encode(json.dumps(c, separators=(',', ':')).encode()).decode()
    return dict(session=session, state=state, events=events[-limit:], next_cursor=token,
                reset=reset, omitted=max(0, len(events)-limit), has_more=offset < stat.st_size)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--session', required=True)
    parser.add_argument('--after', help='Opaque next_cursor from the preceding result')
    parser.add_argument('--limit', type=int, default=12)
    args = parser.parse_args(argv)
    try:
        result = read_feed(args.session, args.after, args.limit)
    except (OSError, ValueError, sqlite3.Error) as exc:
        print(json.dumps(dict(ok=False, error=public_text(str(exc)))))
        return 1
    print(json.dumps(result))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
