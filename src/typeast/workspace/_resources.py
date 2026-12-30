"""File fingerprints for resumable PARSE results, independent of Pandoc JSON."""
from hashlib import sha256
import os
from pathlib import Path
from stat import S_ISREG
import warnings

from typeast.engine.pandoc_io import nodes
from typeast.engine.resources import CITATION_FILES, local_resource_path
from typeast.engine.sources import source_name


def _paths(tree, pandoc):
    # The parser has already rebased composed chapters to the entry directory.
    # Include native Pandoc metadata (e.g. a title containing an inline image).
    for _, _, target in nodes(pandoc, 'Image'):
        yield local_resource_path(target[0], image=True)
    # Only explicit file inputs to the writer, never arbitrary plugin parameters.
    meta = tree['meta']
    docx = meta.get('docx')
    if isinstance(docx, dict):
        yield local_resource_path(docx.get('reference-doc'))
    for key in CITATION_FILES:
        value = meta.get(key)
        if value:
            for target in (value if isinstance(value, list) else [value]):
                yield local_resource_path(target)


def resource_paths(tree, root, *, pandoc=None):
    """Relative keys follow the input root. Explicit absolute keys follow the file."""
    base = Path(source_name(tree.path.parent, root))
    paths = {}
    for value in _paths(tree, tree._pandoc() if pandoc is None else pandoc):
        if not value:
            continue
        path = Path(value)
        # A rooted Windows path without a drive inherits the input's drive.
        path = (tree.path.parent if path.anchor else base) / path
        paths[Path(os.path.normpath(path))] = None
    return list(paths)


def _fingerprint(path):
    if not S_ISREG(path.stat().st_mode):
        raise OSError('Expected a regular file')
    digest = sha256()
    size = 0
    with path.open('rb') as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
            size += len(chunk)
    return {'sha256': digest.hexdigest(), 'bytes': size}


def _field(key):
    return 'typeast.absolute_resources' if key.is_absolute() else 'typeast.resources'


def _read(path, key, trace):
    try:
        return _fingerprint(path)
    except (OSError, ValueError) as error:
        code = 'resource_missing' if isinstance(error, FileNotFoundError) else 'resource_unreadable'
        reason = getattr(error, 'strerror', None) or str(error)
        message = f'Cannot fingerprint {key.as_posix()}: {reason}'
        if trace is None:
            warnings.warn(f'Warning [{code}] {message}', stacklevel=3)
        else:
            trace.warn(code, message, path=path, field=_field(key),
                       hint='Check the file and its permissions. Rendering still uses the selected input.')
        return None


def _location(root, key):
    return Path(os.path.abspath(root / key))


def resource_fingerprints(paths, root, trace=None, *, previous=None):
    """Keep the baseline for retained targets. Read new files at most once per capture."""
    previous = previous or {}
    # Distinct references can currently point to the same physical file. Keep both
    # bindings in memory because moving the workspace can separate them later.
    known = {_location(root, key): record for key, record in previous.items()}
    result = {}
    for key in paths:
        path = _location(root, key)
        if path not in known:
            known[path] = _read(path, key, trace)
        record = previous.get(key, known[path])
        if record is not None:
            result[key] = record
    return result


def verify_resources(tree, root, trace, expected):
    """Read only currently referenced files, never paths from the snapshot alone."""
    # Paths can also converge after a move. Check every baseline before
    # declaring a file unchanged, but read and warn at most once per file.
    groups = {}
    for key in resource_paths(tree, root):
        if key in expected:
            groups.setdefault(_location(root, key), []).append(key)
    for path, keys in groups.items():
        current = _read(path, keys[0], trace)
        if current is None:
            continue
        for key in keys:
            if expected[key] == current:
                continue
            old, new = expected[key]['sha256'], current['sha256']
            trace.warn('resource_changed', f'{key.as_posix()} changed since capture (SHA-256 {old} → {new}).',
                       path=path, field=_field(key), expected_sha256=old, actual_sha256=new,
                       hint='Rendering uses the current file. Restore the original resource to reproduce the snapshot.')
            break
