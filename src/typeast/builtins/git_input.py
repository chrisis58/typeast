"""Read Git snapshots without checkout/index mutations or historical code execution."""
from contextlib import contextmanager
from pathlib import Path, PurePosixPath, PureWindowsPath
import shutil
import subprocess
from tempfile import TemporaryDirectory

from typeast import BuildInput, DiagnosticError, input_provider


def git(directory, *args, input=None):
    try:
        result = subprocess.run(['git', '-C', str(directory), *args], input=input, capture_output=True)
    except FileNotFoundError:
        raise ValueError('Git executable not found; install Git to compare commits') from None
    if result.returncode:
        raise ValueError('Git: ' + result.stderr.decode('utf-8', errors='replace').strip())
    return result.stdout


def default_base(root, progress=None):
    """Use HEAD automatically when a workspace has a repository and a commit."""
    if not any((folder / '.git').exists() for folder in (root, *root.parents)):
        if progress:
            progress('No Git repository: render current content without difference marks')
        return None
    if shutil.which('git') is None:
        if progress:
            progress('Git executable not found: render current content without difference marks')
        return None
    # Repository errors are not a reason to silently skip a requested comparison.
    repository = Path(git(root, 'rev-parse', '--show-toplevel').decode('utf-8').strip())
    result = subprocess.run(['git', '-C', str(repository), 'rev-parse', '--verify', '--quiet',
                             'HEAD^{commit}'], capture_output=True)
    if result.returncode == 1:
        if progress:
            progress('No HEAD commit yet: render current content without difference marks')
        return None
    if result.returncode:
        raise ValueError('Git: ' + result.stderr.decode('utf-8', errors='replace').strip())
    return 'HEAD'


def commit(repository, revision):
    if not isinstance(revision, str) or not revision.strip():
        raise ValueError('A nonempty Git commit is required')
    return git(repository, 'rev-parse', '--verify', '--end-of-options',
               revision + '^{commit}').decode().strip()


def clean_worktree_commit(repository):
    """Read HEAD and cleanliness together without refreshing the user's index."""
    status = git(repository, '--no-optional-locks', 'status', '--porcelain=v2', '-z', '--branch',
                 '--no-ahead-behind', '--untracked-files=normal', '--ignore-submodules=none')
    head = None
    for item in status.split(b'\0'):
        if item.startswith(b'# branch.oid '):
            oid = item.removeprefix(b'# branch.oid ')
            if oid != b'(initial)':
                head = oid.decode('ascii')
        elif item and not item.startswith(b'# '):
            return None
    return head


@contextmanager
def snapshot(repository, revision):
    # Read blobs directly: unlike git archive, this preserves export-ignore and
    # export-subst files exactly as committed. Never switch the user's branch.
    records = git(repository, 'ls-tree', '-rz', '--full-tree', revision).split(b'\0')
    entries = []
    for record in records:
        if not record:
            continue
        info, raw_path = record.split(b'\t', 1)
        mode, kind, oid = info.split()
        name = raw_path.decode('utf-8')
        path = PurePosixPath(name)
        if (path.is_absolute() or '..' in path.parts or '\\' in name
                or PureWindowsPath(name).drive or any(p.lower() == '.git' or ':' in p for p in path.parts)):
            raise ValueError('Unsafe Git snapshot path: ' + name)
        if kind != b'blob' or mode not in {b'100644', b'100755'}:
            raise ValueError('Git review snapshots do not support symlinks or submodules: ' + name)
        entries.append((path, oid))
    with TemporaryDirectory(prefix='typeast-git-') as directory:
        root = Path(directory).resolve()
        # One batch process avoids spawning Git once per source/resource file.
        payload = git(repository, 'cat-file', '--batch', input=b''.join(oid + b'\n' for _, oid in entries))
        position = 0
        for relative, oid in entries:
            end = payload.index(b'\n', position)
            header = payload[position:end].split()
            if len(header) != 3 or header[:2] != [oid, b'blob']:
                raise ValueError('Could not read Git snapshot blob: ' + str(relative))
            size = int(header[2])
            destination = root.joinpath(*relative.parts)
            if not destination.resolve().is_relative_to(root):
                raise ValueError('Git snapshot path escaped temporary directory')
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(payload[end + 1:end + 1 + size])
            position = end + size + 2
        yield root


def repository_root(root):
    return Path(git(root, 'rev-parse', '--show-toplevel').decode('utf-8').strip()).resolve()


@input_provider('git', docs='typeast::docs/git-review.md',
                summary='Read the content of a Git revision without checking it out.')
@contextmanager
def git_input(original: BuildInput, revision: str | None):
    if revision is None:
        raise DiagnosticError('invalid_input', 'A Git input needs a revision', field='input',
                              hint='Use git::HEAD or git::<commit>.')
    repository = repository_root(original.root)
    identity = commit(repository, revision)
    with snapshot(repository, identity) as folder:
        root = folder / original.root.relative_to(repository)
        yield original.relocate(root).pin(identity, selector=identity)
