#!/usr/bin/env python3
"""Compare claude.ai's synced skills with this repo. Read-only unless --apply <skill>.

Every synced copy of the plugin must match; if not, stop. --copy <dir> picks one (user's choice only).

pull     changed on claude.ai only
ahead    changed in the repo only, or claude.ai holds an older repo version
conflict both sides differ from the last release
missing  in the last release and the repo, gone from claude.ai (never deleted here)
"""
import json, re, shutil, subprocess, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SKILLS = ROOT / 'skills'
SKIP_DIRS = {'agents', '__pycache__', '.pytest_cache', '.fixture-cache'}
STAMP = re.compile(rb'^(description: "?)v[0-9.]+ \xc2\xb7 ', re.M)

def git(*a, data=None):
    return subprocess.run(['git', '-C', str(ROOT), *a], input=data, capture_output=True, check=True).stdout

def norm(path, data):
    return STAMP.sub(rb'\1', data, count=1) if data is not None and path.endswith('SKILL.md') else data

def read(p):
    return p.read_bytes() if p.is_file() else None

def files(base):
    return {p.relative_to(base).as_posix() for p in base.rglob('*') if p.is_file()
            and not SKIP_DIRS & set(p.relative_to(base).parts) and not p.name.startswith('.') and p.suffix != '.pyc'}

def version(text):
    m = re.search(rb'^description: "?v(\d+)\.(\d+)', text or b'', re.M)
    return (int(m[1]), int(m[2])) if m else (0, 0)

def show(rev, path):
    # Skills lived at <name>/ before moving to skills/<name>/; older revisions hold the old path.
    for p in (path, path.removeprefix('skills/')):
        if git('ls-tree', rev, '--', p):
            return norm(p, git('show', f'{rev}:{p}'))
    return None

def compare(name, synced):
    # Base = last plugin version tag; per-skill tags are the pre-plugin history.
    tags = [t for pat in ('bixl-skills-v*', f'{name}-v*')
            for t in git('tag', '--list', pat, '--sort=-v:refname').decode().split()]
    tag = next((t for t in tags if git('ls-tree', t, '--', f'skills/{name}/SKILL.md', f'{name}/SKILL.md')), None)
    prefix = f'skills/{name}/'
    tracked = {f[len(prefix):] for f in git('ls-files', '-co', '--exclude-standard', prefix).decode().splitlines()}
    out = {}
    for f in sorted(files(synced) | (files(SKILLS / name) & tracked)):
        path = prefix + f
        s, r = norm(path, read(synced / f)), norm(path, read(ROOT / path))
        if s == r:
            continue
        b = show(tag, path) if tag else None
        if s is None:
            kind = 'missing' if b is not None else 'ahead'
        elif s == b or (r != s and in_history(path, s)):
            kind = 'ahead'
        elif r == b:
            kind = 'pull'
        else:
            kind = 'conflict'
        out[f] = kind
    return tag, out

def in_history(path, data):
    for c in git('log', '--format=%H', '--', path, path.removeprefix('skills/')).decode().split():
        if show(c, path) == data:
            return True
    return False

def synced_root(choice):
    synced = Path.home() / '.claude/plugins/synced'
    copies = sorted(p for pat in ('bixl-skills', 'bixl-skills~*') for p in synced.glob(f'*/{pat}/skills'))
    if not copies:
        sys.exit('no synced bixl-skills plugin found')
    if choice:
        root = Path(choice).expanduser().resolve()
        if root not in [p.resolve() for p in copies]:
            sys.exit('--copy must be one of:\n' + '\n'.join(f'  {p}' for p in copies))
        return root
    sets = [files(p) for p in copies]
    differ = [f for f in sorted(set().union(*sets)) if len({read(p / f) for p in copies}) > 1]
    if not differ:
        return copies[0]
    print('STOP: the synced plugin copies differ. Ask the user which is current.')
    for i, p in enumerate(copies, 1):
        meta = read(p.parent / '.claude-plugin/plugin.json')
        v = json.loads(meta).get('version', '?') if meta else '?'
        changed = time.strftime('%Y-%m-%d %H:%M', time.localtime(max(
            ((p / f).stat().st_mtime for f in sets[i - 1]), default=0)))
        print(f'  [{i}] {p}  (plugin {v}, newest file {changed})')
    for f in differ:
        seen = {}
        for i, p in enumerate(copies, 1):
            seen.setdefault(read(p / f), []).append(i)
        print('  differs: ' + f + '  ' + ' vs '.join(
            ('missing in ' if data is None else '') + str(ids) for data, ids in seen.items()))
    sys.exit(1)

def main():
    args = dict(zip(sys.argv[1::2], sys.argv[2::2]))
    if len(sys.argv) % 2 == 0 or set(args) - {'--apply', '--copy'}:
        sys.exit('usage: compare.py [--apply <skill>] [--copy <dir>]')
    apply = args.get('--apply')
    root = synced_root(args.get('--copy'))
    names = [apply] if apply else sorted(p.parent.name for p in SKILLS.glob('*/SKILL.md'))
    for name in names:
        synced = root / name
        if not (synced / 'SKILL.md').is_file():
            print(f'{name}: not on claude.ai')
            continue
        tag, diff = compare(name, synced)
        pull = [f for f, k in diff.items() if k == 'pull']
        blocked = pull and any(k != 'pull' for k in diff.values())
        blocked = blocked or 'conflict' in diff.values()
        state = 'STOP' if blocked else 'PULL' if pull else 'REPO AHEAD' if diff else 'in sync'
        old = version(read(SKILLS / name / 'SKILL.md'))
        new = max(version(read(synced / 'SKILL.md')), (old[0], old[1] + 1))
        print(f'{name}: {state}' + (f' (last {tag}, next v{new[0]}.{new[1]})' if pull else ''))
        for f, k in diff.items():
            print(f'  {k:8} {f}')
        if apply:
            if state != 'PULL':
                sys.exit(f'not applied: {name} is {state}')
            for f in pull:
                (SKILLS / name / f).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(synced / f, SKILLS / name / f)

if __name__ == '__main__':
    main()
