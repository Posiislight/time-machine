"""Undo the file changes a shell command made on a Maritime computer. Execution plane.

The work happens on the computer itself (computer_snapshot.py, sent as text): contents never leave it. Time Machine stores
only which files changed and a description of each. Anything else a command did (network, installs, running programs) can't
be seen or undone from here, and every report says so."""
import base64
import json
import re
import shlex
import zlib
from collections import Counter
from pathlib import Path

from computer_snapshot import NOISY, SKIP_PATHS, mark
from probes import ProbeAdapter

SOURCE = 'maritime_shell'
ROOTS = ('/data', '/home/desk')
SCRIPT = Path(__file__).with_name('computer_snapshot.py')
MAX_COMMAND = 8192   # run_shell's own limit
MAX_FAILURES = 3
READS = {'ls', 'cat', 'head', 'tail', 'grep', 'wc', 'pwd', 'whoami', 'date', 'df', 'du', 'stat', 'file', 'which', 'uname', 'id', 'ps',
         'uptime', 'hostname', 'md5sum', 'sha256sum', 'diff', 'cmp'}
FILE_WORK = READS | {'rm', 'mv', 'cp', 'mkdir', 'rmdir', 'touch', 'ln', 'chmod', 'sed', 'echo', 'printf', 'truncate', 'cd', 'sort', 'uniq',
                     'cut', 'tr', 'true', 'test'}
SED_FLAGS = {'-i', '-n', '-E', '-r', '-e'}
SED = re.compile(r'(?:\d+(?:,\d+)?|/[^/]*/)?(?:[dp]|s([/|#,])(?:(?!\1).)*\1(?:(?!\1).)*\1[gIp\d]*)')   # no e or w: those run or write elsewhere
ONLY_FILES = ('only files were put back: anything else this command did, such as network calls, installs or programs it started, '
              'was not undone')


def _parts(command):
    """The simple commands in a line, as word lists with redirections left in, or None when it can't be told for certain."""
    if not isinstance(command, str) or any(x in command for x in ('$', '`', '<(', '>(', '\\', '<<', '{', '*(')):
        return None
    try:
        lex = shlex.shlex(command.replace('\n', ' ; '), posix=True, punctuation_chars=';&|<>()')
        lex.whitespace_split, lex.commenters = True, ''
        words = list(lex)
    except ValueError:
        return None
    parts, now = [], []
    for w in words:
        if w in (';', '&&', '||', '|'):
            parts, now = parts + [now], []
        elif w and set(w) <= set(';&|()'):   # background jobs and subshells
            return None
        else:
            now.append(w)
    parts = [p for p in parts + [now] if p]
    return parts or None


def _sets_something(words):
    """Three reading commands can also write: date and hostname set the machine's own, file -C compiles a database."""
    return ((words[0] == 'date' and any(not w.startswith('+') and w != '-u' for w in words[1:]))
            or (words[0] == 'hostname' and len(words) > 1) or (words[0] == 'file' and any(w.startswith('-C') for w in words)))


def only_reads(command):
    """Only looks at the computer: nothing to record and nothing to snapshot."""
    parts = _parts(command)
    return bool(parts) and all(p[0] in READS and not _sets_something(p) and not any(set(w) & set('<>') for w in p) for p in parts)


def only_files(command, roots=ROOTS):
    """Every part is a known file operation inside the watched folders, so putting the files back undoes all of it."""
    parts = _parts(command)
    if not parts:
        return False
    for words in parts:
        if words[0] not in FILE_WORK or _sets_something(words):
            return False
        rest = words[1:]
        if words[0] == 'sed':
            flags = [w for w in rest if w.startswith('-')]
            rest = [w for w in rest if not w.startswith('-')]
            if not rest or not set(flags) <= SED_FLAGS or flags.count('-e') > 1 or not SED.fullmatch(rest[0]):
                return False
            rest = rest[1:]
        if any(w.startswith('-') and (w == '--recursive' or (not w.startswith('--') and ('/' in w or 'R' in w))) for w in rest):
            return False
        for w in rest:
            path = w.split('=', 1)[-1]
            if '..' in path or (path.startswith('~') and path[1:2] not in ('', '/')) or NOISY & set(path.split('/')) \
                    or any(path.startswith(p) for p in SKIP_PATHS):
                return False
            if path.startswith('/') and path != '/dev/null' and not any(path == r or path.startswith(r + '/') for r in roots):
                return False
    return True


def probe(args, identity):
    command = args.get('command')
    if not isinstance(command, str) or not command.strip():
        return None
    return {'source': SOURCE, 'target': {'command': command[:2000], 'identity': identity, 'guessed': False, 'strict': False,
                                                   'whole': only_files(command), 'change': None, 'beyond': []}}


def leaves_behind(target):
    """What putting the files back will not cover, in plain words. Empty when it covers everything."""
    out = [] if target.get('whole') else [ONLY_FILES]
    if target.get('beyond'):
        out.append('not kept, so still as the command left it: ' + ', '.join(target['beyond'][:5]))
    return out


class ShellProbe(ProbeAdapter):
    source = SOURCE

    def __init__(self, client, roots=ROOTS):
        self.client, self.roots, self.failures = client, list(roots), Counter()

    def _run(self, target, op, **more):
        machine = json.dumps(target.get('identity') or {}, sort_keys=True)
        if op == 'snap' and self.failures[machine] >= MAX_FAILURES:   # no Python there, or far too many files: stop slowing the agent down
            raise ValueError('Earlier versions could not be kept on this computer')
        try:
            reply = self._ask(target, op, more)
        except Exception:
            self.failures[machine] += 1
            raise
        self.failures[machine] = 0
        return reply

    def _ask(self, target, op, more):
        request = json.dumps({'op': op, 'roots': self.roots, **more})
        code = (SCRIPT.read_text(encoding='utf-8') + f'\nREQUEST = json.loads({request!r})\n'
                'try:\n    out = main(REQUEST)\nexcept Exception as error:\n    out = {"error": str(error) or type(error).__name__}\n'
                'print(json.dumps(out))\n')
        packed = base64.b64encode(zlib.compress(code.encode(), 9)).decode()
        command = f'python3 -c "import base64,zlib;exec(zlib.decompress(base64.b64decode(\'{packed}\')))"'
        if len(command) > MAX_COMMAND:
            raise ValueError('Too much to ask of the computer in one command')
        result = self.client.call_tool('run_shell', {'command': command, **(target.get('identity') or {})}) or {}
        text = '\n'.join(b.get('text', '') for b in result.get('content') or [] if isinstance(b, dict) and b.get('type') == 'text')
        if result.get('isError'):
            raise ValueError(f'The computer could not be read: {text[:200]}')
        try:
            reply = json.loads(text)
            if isinstance(reply, dict) and 'stdout' in reply:   # run_shell reports {exit_code, stdout, stderr}
                if not (reply.get('stdout') or '').strip():
                    raise ValueError(str(reply.get('stderr') or 'no output')[:200])
                reply = json.loads(reply['stdout'])
        except ValueError as error:
            raise ValueError(f'The computer could not be read: {error}') from None
        if not isinstance(reply, dict) or reply.get('error'):
            raise ValueError(f"The computer could not be read: {(reply or {}).get('error') if isinstance(reply, dict) else 'unexpected reply'}")
        return reply

    def read(self, target):
        if target.get('change'):
            return self._run(target, 'state', change=target['change'])['values']
        return self._run(target, 'snap')

    def settled(self, effect, failed=False):
        target = dict(effect['probe']['target'])
        seen = self._run(target, 'after', snapshot=(effect.get('before') or {}).get('snapshot'))
        target.update(change=seen['change'], beyond=seen['beyond'])
        if not seen['change'] and (failed or not target['whole'] or seen['beyond']):
            return None   # no file it can put back, and the command may have done something else: keep it as it was
        return {'target': target, 'before': seen['before'], 'after': seen['after'], 'changed': {k: 'state' for k in seen['before']},
                'inverse': 'restore' if seen['change'] else None}

    def restore(self, target, before, current):
        out = self._run(target, 'restore', change=target['change'], want=mark(before))
        if out.get('moved'):
            raise ValueError('Changed while undoing; nothing was touched: ' + ', '.join(out['moved'][:3]))

    def left_over(self, target, before, changed, current, actual):
        return leaves_behind(target)
