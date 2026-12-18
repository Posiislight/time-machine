"""Runs ON the agent's computer (Python 3.8+, standard library only). shell_probe.py sends this file's text through run_shell.

Keeps earlier file contents in a private folder on that computer, so undoing a shell command never moves them anywhere else.
Only descriptions leave: size, a short content hash and the mode.

  snap                  -> {snapshot}                        record every watched file
  after {snapshot}      -> {change, before, after, beyond}   record again; what differs, as {key: description or null}
  state {change}        -> {values}                          what those same files look like now
  restore {change, want}-> {restored} or {moved: [keys]}     put back the side whose mark() is want, only if
                                                           the files are still as one side left them
"""
import hashlib
import json
import os
import shutil
import stat
import tempfile
import time

BULKY = {'node_modules', '__pycache__', '.venv', 'venv'}     # not kept, but a change inside them is noticed and reported
NOISY = {'.time-machine', '.cache', 'lost+found', '.dbus', 'chromium', 'google-chrome', 'xfce4', 'pki'}   # change by themselves: never looked into
SKIP_DIRS = BULKY | NOISY
SKIP_PATHS = {'/data/desktop'}      # the desktop's own browser profile and screenshots
MAX_FILE, MAX_FILES, MAX_STORE = 50_000_000, 20_000, 1_000_000_000
MIN_FREE, MAX_SECONDS, MAX_KEYS = 200_000_000, 8, 100


def glance(path):
    """A cheap mark of a bulky folder that changes when anything in it does."""
    if os.path.basename(path) not in BULKY:
        return ''
    count = size = newest = 0
    for folder, dirs, names in os.walk(path):
        for n in names + dirs:
            try:
                s = os.lstat(os.path.join(folder, n))
            except OSError:
                continue
            count, size, newest = count + 1, size + s.st_size, max(newest, s.st_mtime_ns, s.st_ctime_ns)
        if count > 20_000:
            break
    return '%d %d %d' % (count, size, newest)


class Store:
    def __init__(self, roots):
        self.roots = [r for r in roots if os.path.isdir(r)]
        if not self.roots:
            raise RuntimeError('None of the watched folders exist')
        self.home = os.path.join(self.roots[0], '.time-machine')
        for d in ('', 'objects', 'snapshots', 'changes'):
            os.makedirs(os.path.join(self.home, d), mode=0o700, exist_ok=True)

    def path(self, kind, name):
        if not name or not all(c in '0123456789abcdef' for c in name):
            raise RuntimeError('Unknown ' + kind)
        return os.path.join(self.home, kind, name)

    def save(self, kind, value):
        data = json.dumps(value, sort_keys=True).encode()
        name = hashlib.sha256(data).hexdigest()[:32]
        self.write(self.path(kind, name), data)
        return name

    def load(self, kind, name):
        with open(self.path(kind, name), encoding='utf-8') as f:
            return json.load(f)

    def write(self, path, data):
        fd, tmp = tempfile.mkstemp(dir=self.home)
        with os.fdopen(fd, 'wb') as f:
            f.write(data)
        os.replace(tmp, path)

    # an entry is [kind, detail, mode, size]: file/hash, link/target, dir, or (not restorable) large, unreadable, skipped
    def scan(self):
        began, index_path, entries = time.monotonic(), os.path.join(self.home, 'index.json'), {}
        if shutil.disk_usage(self.home).free < MIN_FREE:
            raise RuntimeError('Not enough free disk space to keep earlier versions')
        try:
            with open(index_path, encoding='utf-8') as f:
                known = json.load(f)
        except (OSError, ValueError):
            known = {'sizes': 0, 'files': {}}
        files, stored = {}, known['sizes']
        for root in self.roots:
            for folder, dirs, names in os.walk(root, onerror=None):
                for d in list(dirs):
                    path = os.path.join(folder, d)
                    if d in SKIP_DIRS or path in SKIP_PATHS or os.path.islink(path):
                        dirs.remove(d)
                        if path != self.home:
                            entries[path] = ['link', os.readlink(path), 0, 0] if os.path.islink(path) else ['skipped', glance(path), 0, 0]
                    else:
                        entries[path] = ['dir', '', stat.S_IMODE(os.lstat(path).st_mode), 0]
                for n in names:
                    path = os.path.join(folder, n)
                    if len(entries) > MAX_FILES or time.monotonic() - began > MAX_SECONDS:
                        raise RuntimeError('Too many files to keep earlier versions of')
                    try:
                        s = os.lstat(path)
                        stamp = [s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns]
                        mode = stat.S_IMODE(s.st_mode)
                        if stat.S_ISLNK(s.st_mode):
                            entries[path] = ['link', os.readlink(path), 0, 0]
                        elif not stat.S_ISREG(s.st_mode):
                            continue   # sockets and pipes hold no content
                        elif s.st_size > MAX_FILE:
                            entries[path] = ['large', str(s.st_mtime_ns), mode, s.st_size]
                        else:
                            seen = known['files'].get(path)
                            if seen and seen[0] == stamp and os.path.exists(self.path('objects', seen[1])):
                                digest = seen[1]
                            else:
                                with open(path, 'rb') as f:
                                    data = f.read()
                                digest = hashlib.sha256(data).hexdigest()
                                if not os.path.exists(self.path('objects', digest)):
                                    stored += len(data)
                                    if stored > MAX_STORE:
                                        raise RuntimeError('The space set aside for earlier versions is full')
                                    self.write(self.path('objects', digest), data)
                            files[path] = [stamp, digest]
                            entries[path] = ['file', digest, mode, s.st_size]
                    except FileNotFoundError:
                        continue   # gone between listing and reading
                    except PermissionError:
                        entries[path] = ['unreadable', '', 0, 0]
        self.write(index_path, json.dumps({'sizes': stored, 'files': files}).encode())
        return entries

    def entry(self, path):
        """One path as it is now, in the same form as scan(), without storing anything."""
        try:
            s = os.lstat(path)
        except (FileNotFoundError, NotADirectoryError):
            return None
        mode = stat.S_IMODE(s.st_mode)
        if stat.S_ISLNK(s.st_mode):
            return ['link', os.readlink(path), 0, 0]
        if os.path.basename(path) in SKIP_DIRS or path in SKIP_PATHS:
            return ['skipped', glance(path), 0, 0]
        if stat.S_ISDIR(s.st_mode):
            return ['dir', '', mode, 0]
        if s.st_size > MAX_FILE:
            return ['large', str(s.st_mtime_ns), mode, s.st_size]
        try:
            with open(path, 'rb') as f:
                return ['file', hashlib.sha256(f.read()).hexdigest(), mode, s.st_size]
        except PermissionError:
            return ['unreadable', '', 0, 0]


def describe(entry):
    if entry is None:
        return None
    kind, detail, mode, size = entry
    if kind == 'file':
        return '%d bytes, %s, mode %o' % (size, detail[:12], mode)
    return {'dir': 'folder, mode %o' % mode, 'link': 'link to ' + detail, 'large': 'large file, %d bytes' % size,
            'unreadable': 'unreadable', 'skipped': 'not watched inside'}[kind]


def restorable(entry):
    return entry is None or entry[0] in ('file', 'link', 'dir')


def grouped(paths):
    """{key: [paths]}. One key per file; a change to very many files is reported by folder instead."""
    if len(paths) <= MAX_KEYS:
        return {'file:' + p: [p] for p in paths}
    depth = max(p.count(os.sep) for p in paths)
    while True:
        depth -= 1
        out = {}
        for p in paths:
            parts = p.split(os.sep)
            out.setdefault('folder:' + os.sep.join(parts[:depth + 1]), []).append(p)
        if len(out) <= MAX_KEYS or depth <= 1:
            return out


def values(groups, entries):
    out = {}
    for key, paths in groups.items():
        if key.startswith('file:'):
            out[key] = describe(entries.get(paths[0]))
        else:
            there = [(p, entries.get(p)) for p in paths if entries.get(p) is not None]
            out[key] = '%d items, %s' % (len(there), hashlib.sha256(json.dumps(there).encode()).hexdigest()[:12]) if there else None
    return out


def after(store, request):
    before, now = store.load('snapshots', request['snapshot']), store.scan()
    changed = sorted(p for p in set(before) | set(now) if before.get(p) != now.get(p))
    fine = [p for p in changed if restorable(before.get(p)) and restorable(now.get(p))]
    beyond = [p for p in changed if p not in set(fine)]
    # a new folder that will still hold something not kept can't be removed, so it is reported too, not promised
    stays = [p for p in fine if before.get(p) is None and now[p][0] == 'dir' and any(b.startswith(p + os.sep) for b in beyond)]
    fine, beyond = [p for p in fine if p not in set(stays)], sorted(beyond + stays)
    change = {'groups': grouped(fine), 'before': {p: before.get(p) for p in fine}, 'after': {p: now.get(p) for p in fine}}
    return {'change': store.save('changes', change) if fine else None, 'beyond': beyond[:20],
            'before': values(change['groups'], change['before']), 'after': values(change['groups'], change['after'])}


def current(store, change):
    return {p: store.entry(p) for p in change['before']}


def put(store, path, entry):
    """Make one path what the entry says. Contents are written beside the file and moved into place, never half-written."""
    there = store.entry(path)
    if there and (entry is None or there[0] != entry[0] or entry[0] == 'link'):
        if there[0] == 'dir':
            os.rmdir(path)   # only ever an empty folder: anything else inside it belongs to someone else
        else:
            os.unlink(path)
    if entry is None:
        return
    kind, detail, mode, _ = entry
    if kind == 'dir':
        os.makedirs(path, exist_ok=True)
        os.chmod(path, mode)
    elif kind == 'link':
        os.symlink(detail, path)
    else:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix='.tm-')
        with os.fdopen(fd, 'wb') as out, open(store.path('objects', detail), 'rb') as kept:
            shutil.copyfileobj(kept, out)
        os.chmod(tmp, mode)
        os.replace(tmp, path)


def mark(state):
    return hashlib.sha256(json.dumps(state, sort_keys=True).encode()).hexdigest()


def restore(store, request):
    change = store.load('changes', request['change'])
    side = next((s for s in ('before', 'after') if mark(values(change['groups'], change[s])) == request['want']), None)
    if side is None:
        raise RuntimeError('The requested state is not one that was recorded')
    other, now = change['after' if side == 'before' else 'before'], current(store, change)
    moved = [k for k, paths in change['groups'].items() if any(now[p] != other[p] and now[p] != change[side][p] for p in paths)]
    if moved:
        return {'moved': moved}
    want = change[side]
    missing = [p for p, e in want.items() if e and e[0] == 'file' and not os.path.exists(store.path('objects', e[1]))]
    if missing:
        raise RuntimeError('The earlier contents are no longer kept: ' + missing[0])
    todo = [p for p in want if now[p] != want[p]]
    for p in sorted((p for p in todo if want[p] is None), key=len, reverse=True):     # deepest first
        try:
            put(store, p, None)
        except OSError:
            if not os.path.isdir(p):   # a folder that now holds someone else's file stays; the read-back reports it
                raise
    for p in sorted((p for p in todo if want[p] is not None), key=len):               # folders before what is in them
        put(store, p, want[p])
    return {'restored': len(todo)}


def main(request):
    store, op = Store(request['roots']), request['op']
    if op == 'snap':
        return {'snapshot': store.save('snapshots', store.scan())}
    if op == 'after':
        return after(store, request)
    if op == 'state':
        change = store.load('changes', request['change'])
        return {'values': values(change['groups'], current(store, change))}
    if op == 'restore':
        return restore(store, request)
    raise RuntimeError('Unknown request')
