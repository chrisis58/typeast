"""File fingerprints for resumable PARSE results, independent of Pandoc JSON."""
from hashlib import sha256
import os
from pathlib import Path
from stat import S_ISREG
from urllib.parse import unquote, urlsplit

from typeast.engine.pandoc_io import nodes
from typeast.engine.sources import source_name


def _local_path(target, *, image=False):
    if not isinstance(target, str) or not target or target.startswith(('//', '\\\\')):
        return None
    if target[:5].lower() == 'data:':
        return None
    try:
        parts = urlsplit(target)
    except ValueError:  # A malformed URI is not a local file.
        return None
    if parts.netloc:
        return None
    if parts.scheme and parts.scheme != 'file' and not Path(target).is_absolute():
        return None
    # Image targets and file URIs encode filenames. Metadata paths are literal,
    # so an ordinary filename can contain '#' and '%'.
    if not image and parts.scheme != 'file':
        return target
    value = unquote(parts.path)
    if os.name == 'nt':
        if parts.scheme == 'file' and value.startswith('/') and Path(value[1:]).drive:
            value = value[1:]
        elif Path(target).drive:
            value = unquote(target.split('?', 1)[0].split('#', 1)[0])
    return value


def _paths(tree):
    # The parser has already rebased composed chapters to the entry directory.
    # Include native Pandoc metadata (e.g. a title containing an inline image).
    for _, _, target in nodes(tree._pandoc(), 'Image'):
        yield _local_path(target[0], image=True)
    # Only explicit file inputs to the writer, never arbitrary plugin parameters.
    meta = tree['meta']
    docx = meta.get('docx')
    if isinstance(docx, dict):
        yield _local_path(docx.get('reference-doc'))
    for key in ('bibliography', 'csl', 'citation-abbreviations'):
        value = meta.get(key)
        if value:
            for target in (value if isinstance(value, list) else [value]):
                yield _local_path(target)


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


def resource_fingerprints(tree, root, trace, *, expected=None):
    """Read only referenced files. Never open a path supplied by the manifest alone."""
    seen = set()
    result = {}
    for value in _paths(tree):
        if not value or value.startswith(('//', '\\\\')):
            continue
        path = Path(os.path.abspath(tree.path.parent / value))
        if path in seen:
            continue
        seen.add(path)
        name = source_name(path, root)
        if Path(name).is_absolute():  # No portable relative name across Windows drives.
            continue
        if expected is not None and name not in expected:
            continue
        try:
            current = _fingerprint(path)
        except (OSError, ValueError) as error:
            missing = isinstance(error, FileNotFoundError)
            reason = getattr(error, 'strerror', None) or str(error)
            trace.warn('resource_missing' if missing else 'resource_unreadable',
                       f'Cannot fingerprint {name}: {reason}', path=path, field='typeast.resources',
                       hint='Check the file and its permissions. Rendering still uses the selected input.')
            continue
        result[name] = current
        if expected is not None and expected[name] != current:
            old, new = expected[name]['sha256'], current['sha256']
            trace.warn('resource_changed', f'{name} changed since PARSE (SHA-256 {old} → {new}).',
                       path=path, field='typeast.resources', expected_sha256=old, actual_sha256=new,
                       hint='Rendering uses the current file. Restore the original resource to reproduce the snapshot.')
    return result
