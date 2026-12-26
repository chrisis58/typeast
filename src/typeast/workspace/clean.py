"""Remove generated documents and reports from a configured workspace."""

from contextlib import ExitStack
import errno
import json
import os
import warnings
from pathlib import Path
import stat

from yaml import YAMLError

from .config import find_root, load_config, output_directory
from .locking import publish_lock


def _is_link(info):
    # Junctions on Windows are not always reported as symbolic links.
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def _remove_product(path, info):
    mode = stat.S_IMODE(info.st_mode)
    if os.name == 'nt' and not mode & stat.S_IWRITE:
        path.chmod(mode | stat.S_IWRITE)
        try:
            path.unlink()
        except OSError:
            if path.exists():
                path.chmod(mode)
            raise
    else:
        path.unlink()


def _products(parent, files):
    """Gather each DOCX with its report and associated verification outputs."""
    groups = {}
    for name in files:
        if name.startswith('~$'):
            continue
        for suffix in ('.build.json', '-word-check.json', '-word.pdf', '-word.docx', '.docx'):
            if name.lower().endswith(suffix):
                stem = name[:-len(suffix)]
                if suffix == '.build.json' and stem.lower().endswith('-word'):
                    stem = stem[:-5]
                key = parent / (stem + '.docx')
                groups.setdefault(key, []).append(parent / name)
                break
    return groups


def _reported_pdf(report):
    """Only consider the sibling PDF. Never take a deletion path from JSON."""
    try:
        info = report.lstat()
        if _is_link(info) or not stat.S_ISREG(info.st_mode):
            return None
        data = json.loads(report.read_text(encoding='utf-8'))
    except (FileNotFoundError, ValueError):
        return None
    docx = report.with_name(report.name[:-len('.build.json')] + '.docx')
    pdf = docx.with_suffix('.pdf')
    recorded = data.get('output') if isinstance(data, dict) else None
    if not isinstance(recorded, str) or Path(recorded).suffix.lower() != '.docx':
        return None
    if Path(recorded).with_suffix('.docx') != docx:
        return None
    steps = data.get('post_publish')
    if isinstance(steps, list) and any(
        isinstance(step, dict) and step.get('name') == 'export-pdf'
        and step.get('status') == 'completed' and step.get('outputs') == [str(pdf)]
        for step in steps
    ):
        return pdf
    return None


def clean(config=None, *, on_busy=None):
    config_path = Path(config).resolve() if config is not None else None
    root = config_path.parent if config_path else find_root(Path.cwd())
    try:
        settings = load_config(root, config_path)
        output = output_directory(root, settings).resolve()
        source = (root / settings.get('source-root', '.')).resolve()
    except (TypeError, YAMLError) as error:
        raise ValueError(f'Invalid workspace configuration: {error}') from error

    if root.is_relative_to(output) or source.is_relative_to(output):
        raise ValueError(f'output-dir must not contain the workspace or the source directory: {output}')
    if not output.exists():
        return output, 0
    if not output.is_dir():
        raise ValueError(f'output-dir is not a directory: {output}')

    errors = []
    busy = []
    subdirs = []
    removed = 0
    for folder, dirs, files in os.walk(output, onerror=errors.append):
        parent = Path(folder)
        if parent != output:
            subdirs.append(parent)
        for name in dirs[:]:
            if name.startswith('.typeast-verify-'):
                dirs.remove(name)
                continue
            try:
                if not _is_link((parent / name).lstat()):
                    continue
            except FileNotFoundError:
                pass
            except OSError as error:
                errors.append(error)
            dirs.remove(name)

        for doc, products in _products(parent, files).items():
            # A name ending in -word.docx can itself be a publication. Hold
            # both possible locks, as well as the parent of a verification set.
            locks = {doc, *(p for p in products if p.suffix.lower() == '.docx')}
            locks.update(p.with_name(p.name[:-len('.build.json')] + '.docx') for p in products
                         if p.name.lower().endswith('.build.json'))
            stem, sep, _ = parent.name.rpartition('-verified-')
            if sep and stem and parent != output:
                locks.add(parent.with_name(stem + '.docx'))
            try:
                with ExitStack() as stack:
                    if not all(stack.enter_context(publish_lock(path, workspace=root)) for path in sorted(locks)):
                        busy.append(str(doc))
                        continue
                    # Inspect reports under the publication lock and remove them last.
                    reports = [p for p in products if p.name.lower().endswith('.build.json')]
                    for report in reports:
                        pdf = _reported_pdf(report)
                        if pdf is not None and pdf not in products:
                            products.append(pdf)
                    for path in sorted(products, key=lambda p: (p in reports, p.suffix.lower() != '.docx')):
                        try:
                            info = path.lstat()
                            if stat.S_ISREG(info.st_mode) and not _is_link(info):
                                _remove_product(path, info)
                                removed += 1
                        except FileNotFoundError:
                            continue
            except OSError as error:
                errors.append(error)

    # Keep the top-down walk for pruning links and verification staging areas.
    # rmdir checks emptiness atomically, including any newly created files.
    for directory in reversed(subdirs):
        try:
            directory.rmdir()
        except FileNotFoundError:
            pass
        except OSError as error:
            if error.errno not in (errno.ENOTEMPTY, errno.EEXIST):
                errors.append(error)

    if busy:
        if on_busy is not None:
            on_busy(busy)
        else:
            warnings.warn('Skipped active publications: ' + ', '.join(busy), RuntimeWarning, stacklevel=2)
    if errors:
        details = '\n'.join(str(error) for error in errors)
        raise OSError(f'Removed {removed} build file(s) from {output}, but cleanup was incomplete:\n{details}')
    return output, removed
