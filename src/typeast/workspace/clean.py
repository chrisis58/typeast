"""Empty the dedicated workspace output directory without following links."""

import errno
import os
from pathlib import Path
import stat
import warnings

from .config import output_directory, resolve_workspace
from .locking import cleanup_lock


def _is_link(info):
    # Windows junctions may be reparse points without being symbolic links.
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def _output_root(root, settings):
    configured = output_directory(root, settings)
    output = configured.resolve()
    source = (root / settings.get('source-root', '.')).resolve()
    if root.is_relative_to(output) or source.is_relative_to(output):
        raise ValueError(f'output-dir must not contain the workspace or the source directory: {output}')
    if (output.is_relative_to(root / '.typeast') or output.is_relative_to(root / '.git')
            or Path.home().is_relative_to(output)):
        raise ValueError(f'Unsafe output-dir for cleanup: {output}')
    # A configured link must not turn another directory into the cleanup root.
    if output != Path(os.path.abspath(configured)):
        raise ValueError(f'output-dir must not traverse a link or junction: {configured}')
    if output.exists():
        if not output.is_dir():
            raise ValueError(f'output-dir is not a directory: {output}')
        if _is_link(output.lstat()) or os.path.ismount(output):
            raise ValueError(f'Unsafe output-dir for cleanup: {output}')
    return output


def _entries(directory, errors):
    """Visit each entry once, children before parents, in reproducible order."""
    try:
        children = sorted(directory.iterdir())
    except FileNotFoundError:
        return
    except OSError as error:
        errors.append(error)
        return
    for path in children:
        try:
            info = path.lstat()
            if stat.S_ISDIR(info.st_mode) and not _is_link(info):
                if os.path.ismount(path) or path.resolve() != path:
                    raise OSError(f'Refusing to traverse a mounted or redirected directory: {path}')
                yield from _entries(path, errors)
            yield path, info
        except FileNotFoundError:
            continue
        except OSError as error:
            errors.append(error)


def _remove(path, info):
    if stat.S_ISDIR(info.st_mode):
        # rmdir removes a directory junction itself without inspecting its target.
        path.rmdir()
        return
    mode = stat.S_IMODE(info.st_mode)
    # Changing the read-only attribute of a hard link also affects its other names.
    if os.name == 'nt' and info.st_nlink == 1 and not _is_link(info) and not mode & stat.S_IWRITE:
        path.chmod(mode | stat.S_IWRITE)
        try:
            path.unlink()
        except OSError:
            if path.exists():
                path.chmod(mode)
            raise
    else:
        path.unlink()


def clean(config=None, *, dry_run=False, on_remove=None, on_busy=None):
    """Remove all entries under output-dir, keeping the root. Preview uses the same traversal."""
    project = resolve_workspace(Path.cwd(), config)
    root = project.path.parent
    output = _output_root(root, project.settings)
    if not output.exists():
        return output, 0

    errors = []
    count = 0
    with cleanup_lock(root, dry_run=dry_run) as acquired:
        if not acquired:
            if on_busy is not None:
                on_busy([str(output)])
            else:
                warnings.warn(f'Skipped cleanup of busy workspace outputs: {output}', RuntimeWarning, stacklevel=2)
            return output, 0

        # The directory may have been replaced between configuration and locking.
        if not output.exists():
            return output, 0
        if output.resolve() != output or _is_link(output.lstat()) or os.path.ismount(output):
            raise ValueError(f'Unsafe output-dir for cleanup: {output}')
        for path, info in _entries(output, errors):
            try:
                if not dry_run:
                    _remove(path, info)
                if on_remove is not None:
                    on_remove(path)
                count += 1
            except FileNotFoundError:
                continue
            except OSError as error:
                # Report the original error instead of repeating it for every ancestor.
                if not errors or error.errno not in (errno.ENOTEMPTY, errno.EEXIST):
                    errors.append(error)

    if errors:
        action = 'Would remove' if dry_run else 'Removed'
        details = '\n'.join(str(error) for error in errors)
        raise OSError(f'{action} {count} item(s) from {output}, but cleanup was incomplete:\n{details}')
    return output, count
