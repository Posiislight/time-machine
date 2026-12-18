"""What Time Machine knows natively about Maritime's MCP tools, and the write_file recovery. Execution plane."""
import re
import shlex

import probes
import shell_probe

ROOTS = ('/data/', '/home/desk/')
TOO_LARGE = '[too large to keep]'
MAX_FILE = 200_000
# Only file-not-found wording: "computer not found" must raise, never record the file as absent (undo would delete it).
MISSING = re.compile(r'no such file|\bENOENT\b|\bfile\b[^\n]*\bnot found\b|\b(?:file|path) does not exist\b', re.I)
IDENTITY = ('computer_id', 'user_id')   # copied from the agent's call onto Time Machine's own reads and writes


def safe_path(path):
    if not isinstance(path, str) or not path.startswith(ROOTS) or '/../' in path + '/' or '\x00' in path:
        raise ValueError(f'Path is outside /data and /home/desk: {path!r}')
    return path


def _text(result):
    parts = [b.get('text', '') for b in (result or {}).get('content') or [] if isinstance(b, dict) and b.get('type') == 'text']
    return '\n'.join(parts) if parts else None


def _identity(args):
    if not isinstance(args, dict):
        return {}
    return {k: args[k] for k in IDENTITY if k in args}


def _resource(args, path):
    """A file's resource id names the machine it lives on: the same path on two computers is two resources."""
    ident = args.get('computer_id') or args.get('user_id') or 'default'
    return f'file:{ident}:{path}'


def _file_resources(args):
    path = args.get('path')
    return [_resource(args, path)] if isinstance(path, str) else []


TEXT_ENCODINGS = ('utf-8', 'utf8', 'text')


def _write_probe(args):
    path = args.get('path')
    if not isinstance(path, str) or not path.startswith(ROOTS) or '/../' in path + '/':
        return None
    encoding = args.get('encoding')
    if encoding is not None and str(encoding).lower() not in TEXT_ENCODINGS:
        return None   # undo writes text back; a base64 or binary write can't be restored faithfully, so record no before-state
    return {'source': 'maritime_file', 'target': {'path': path, 'identity': _identity(args)}}


def _read_values(args, result):
    path, text = args.get('path'), _text(result)
    if not isinstance(path, str) or (result or {}).get('isError') or text is None or len(text) > MAX_FILE:
        return None
    return _resource(args, path), {'file:' + path: text}


def _shell(args):
    return 'read' if isinstance(args, dict) and shell_probe.only_reads(args.get('command')) else 'machine'


def _shell_title(args):
    return 'Ran `' + ' '.join(str(args.get('command') or '').split())[:140] + '` on the computer'


def _android(args):
    return 'read' if args.get('action') in ('ui_tree', 'list_apps') else 'unknown'


COMPUTER_READS = ('screenshot', 'cursor_position', 'zoom', 'ui_tree', 'get_screen_size', 'wait', 'mouse_move', 'scroll', 'hover')


def _computer(args):
    """Looking, waiting, pointing and scrolling cannot change anything outside the computer; everything else may."""
    return 'read' if isinstance(args, dict) and args.get('action') in COMPUTER_READS else 'unknown'


def _computer_batch(args):
    actions = (args or {}).get('actions') if isinstance(args, dict) else None
    if isinstance(actions, list) and actions and all(_computer(a) == 'read' for a in actions):
        return 'read'
    return 'unknown'


def table(server='maritime', shell_undo=False):
    return {server: {
        'read_file': {'category': 'read', 'reads': _read_values},
        'get_computer': {'category': 'read'},
        'takeover_status': {'category': 'read'},
        'request_takeover': {'category': 'read'},
        'android': {'category': _android},
        'write_file': {'category': 'update', 'resources': _file_resources, 'probe': _write_probe},
        'run_shell': {'category': _shell, 'describe': _shell_title, **({'probe': lambda args: shell_probe.probe(args, _identity(args))} if shell_undo else {})},
        'close_computer': {'category': 'machine'},
        # seen in the live tools/list (2026-12-01); Maritime sends no annotations, so name hints alone would misjudge them
        'delete_computer': {'category': 'machine'},          # destroys a whole computer: kept on rewind, never undone
        'start_swarm': {'category': 'machine'},              # starts billable compute
        'cancel_swarm': {'category': 'machine'},
        'create_ephemeral_sandbox': {'category': 'machine'},
        'list_swarms': {'category': 'read'},
        'get_swarm': {'category': 'read'},
        'get_swarm_results': {'category': 'read'},
        'computer': {'category': _computer},              # screenshot, zoom, scroll: read; clicks, typing, keys: unknown
        'computer_batch': {'category': _computer_batch},
    }}


class FileProbe(probes.ProbeAdapter):
    """Reads and restores one file through Time Machine's own Maritime MCP session."""
    source = 'maritime_file'

    def __init__(self, client):
        self.client = client

    def read(self, target):
        path = safe_path((target or {}).get('path'))
        result = self.client.call_tool('read_file', {'path': path, **_identity((target or {}).get('identity'))})
        text = _text(result)
        if result.get('isError'):
            if text and MISSING.search(text):
                return {'file:' + path: None}
            raise ValueError(f'Maritime could not read {path}: {text or "error"}')
        if text is None:
            raise ValueError(f'Maritime returned no text for {path}')
        return {'file:' + path: TOO_LARGE if len(text) > MAX_FILE else text}

    def restore(self, target, before, current):
        path = safe_path(target.get('path'))
        key, identity = 'file:' + path, _identity(target.get('identity'))
        if key not in before:
            raise ValueError(f'No recorded earlier state for {path}')
        value = before[key]
        if value == TOO_LARGE:
            raise ValueError("The file's earlier content was too large to keep")
        if value is None:
            call = ('run_shell', {'command': 'rm -f -- ' + shlex.quote(path), **identity})
        elif isinstance(value, str):
            call = ('write_file', {'path': path, 'content': value, **identity})
        else:
            raise ValueError(f'Recorded earlier state for {path} is not text')
        result = self.client.call_tool(*call)
        if result.get('isError'):
            raise ValueError(f'Maritime refused {call[0]}: {_text(result) or "error"}')
        return {'calls': [f'{call[0]} {path}']}
