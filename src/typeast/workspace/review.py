"""Read Git snapshots without checkout/index mutations or historical code execution."""
from collections.abc import Callable
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass, replace
from pathlib import Path, PurePosixPath, PureWindowsPath
import shutil
import subprocess
from tempfile import TemporaryDirectory

from typeast.engine.diagnostics import DiagnosticError
from .config import find_root, resolve_entry, resolve_workspace


def git(directory, *args, input=None):
    try:
        result = subprocess.run(['git', '-C', str(directory), *args], input=input, capture_output=True)
    except FileNotFoundError:
        raise ValueError('Git executable not found; install Git to compare commits') from None
    if result.returncode:
        raise ValueError('Git: ' + result.stderr.decode('utf-8', errors='replace').strip())
    return result.stdout


def default_base(source, config=None, progress=None):
    """Use HEAD automatically when a workspace has a repository and a commit."""
    root = Path(config).resolve().parent if config else find_root(source)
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


@dataclass
class Review:
    baseline: bytes | Callable[[], bytes]
    base_commit: str
    target_commit: str | None
    output_root: Path
    deletions: str = 'comments'
    target_is_snapshot: bool = False


@contextmanager
def review_source(source, *, diff_base, diff_target=None, config=None, progress=None,
                  diff_deletions='comments', profile=None):
    from .pipeline import render_bytes
    current = resolve_workspace(source, config)
    # Compare the same repository path even if a snapshot declares another default.
    if source is None:
        source, _ = resolve_entry(current, source)
    else:
        source = Path(source).resolve()
    config_path = current.path
    root = config_path.parent
    repository = Path(git(root, 'rev-parse', '--show-toplevel').decode('utf-8').strip()).resolve()
    for path in (source, config_path):
        if not path.is_relative_to(repository):
            raise ValueError('Git review source and workspace configuration must be in the same repository')
    source_relative, config_relative = source.relative_to(repository), config_path.relative_to(repository)
    base_commit = commit(repository, diff_base)
    # A clean working tree has a commit identity but still renders in place.
    target_is_snapshot = diff_target is not None
    target_commit = commit(repository, diff_target) if target_is_snapshot else clean_worktree_commit(repository)

    def snapshot_project(folder, label):
        entry = folder / source_relative
        if not entry.is_file():
            raise ValueError(f'Git review {label} is missing {source_relative}. Use an entry present in both versions.')
        try:
            project = resolve_workspace(entry, folder / config_relative)
            # A snapshot supplies content and plugin options, never Python source.
            local = {(p['factory'], p['path']) for p in current.settings.get('plugins', []) if 'path' in p}
            for index, plugin in enumerate(project.settings.get('plugins', [])):
                if 'path' in plugin and (plugin['factory'], plugin['path']) not in local:
                    raise DiagnosticError('plugin_load_error', 'Local plugin is not enabled in the current workspace',
                                          field=f'plugins[{index}].path',
                                          hint='Check the local plugin factory and path in the current project.')
            return replace(project, plugin_root=root)
        except DiagnosticError as error:
            # Report the revision and repository path, not the temporary extraction directory.
            raise DiagnosticError(error.code, f'Git review {label}: {error.message}',
                                  path=config_relative, field=error.field, hint=error.hint) from error

    def render_baseline():
        with snapshot(repository, base_commit) as folder:
            baseline = snapshot_project(folder, 'base')
            # The nested baseline is work inside git-review. Forward its log
            # messages without restarting the enclosing publication's stages.
            log = (lambda message: progress(message)) if progress is not None else None
            return render_bytes(folder / source_relative, config=baseline, progress=log,
                                profile=profile, historical=True)

    target_snapshot = snapshot(repository, target_commit) if target_is_snapshot else nullcontext(repository)
    with target_snapshot as target_root:
        target = snapshot_project(target_root, 'target') if target_is_snapshot else current
        review = Review(render_baseline, base_commit, target_commit, root, diff_deletions,
                        target_is_snapshot=target_is_snapshot)
        yield target_root / source_relative, target, review


def disable_review(engine):
    engine.pre_publish = tuple(step for step in engine.pre_publish if step.name != 'git-review')


def configure_review(engine, *, review=None):
    """Keep the first effective comparison local to one publication."""
    from typeast.builtins.hooks.git_review import run_review

    queue = engine.pre_publish
    count = sum(step.name == 'git-review' for step in queue)
    if review is None and count <= 1:
        return
    if not count:
        raise ValueError(f'{engine.entry}: Git comparison requires git-review in build.pre-publish')
    done = False

    def compare(ctx):
        nonlocal done
        if done:
            ctx.report['skipped'] = 'already-reviewed'
            return ctx.data
        result = run_review(review, ctx)
        done = bool(ctx.report)
        return result

    engine.pre_publish = tuple(
        replace(step, callback=compare) if step.name == 'git-review' else step
        for step in queue
    )
