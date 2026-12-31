"""Workspace configuration and plugin loading, without application policy."""
from dataclasses import dataclass
from hashlib import sha256
from importlib import import_module
from importlib.machinery import ModuleSpec
from importlib.util import module_from_spec
import ntpath
from pathlib import Path, PureWindowsPath
import re
import sys

if sys.version_info >= (3, 11):
    import tomllib
else:
    import tomli as tomllib

from typeast import DiagnosticError, toolkit
from typeast.engine.metadata import build_metadata


PROJECT_FILE = 'pyproject.toml'


@dataclass(frozen=True)
class WorkspaceConfig:
    path: Path
    settings: dict
    plugin_root: Path | None = None


def _callable_parts(spec):
    module, _, name = spec.partition('::')
    if not name.isidentifier() or not all(part.isidentifier() for part in module.split('.')):
        raise ValueError(f'Expected module::callable, got {spec!r}')
    return module, name


def validate_workspace(data, path):
    def invalid(field, expected):
        raise DiagnosticError('invalid_workspace', f'{field}: expected {expected}', path=path,
                              field=field, hint=f'Set {field} to {expected}.')

    def callable_ref(spec, field):
        if not isinstance(spec, str):
            invalid(field, 'module::callable')
        try:
            _callable_parts(spec)
        except ValueError:
            invalid(field, 'module::callable')

    if 'entry' in data:
        raise DiagnosticError('invalid_workspace', '[tool.typeast].entry has been removed',
                              path=path, field='entry',
                              hint='Remove entry and pass the source path to the command or Python API.')
    if 'validator' in data:
        raise DiagnosticError('invalid_workspace', '[tool.typeast].validator has been removed',
                              path=path, field='validator',
                              hint='Remove validator. Use a post-publish hook or a project script for DOCX checks.')
    for key in ('source-root', 'output-dir', 'defaults'):
        if key in data and (not isinstance(data[key], str) or not data[key].strip()):
            invalid(key, 'a nonempty string')
    plugins = data.get('plugins', [])
    if not isinstance(plugins, list):
        invalid('plugins', 'a list of plugin declarations')
    for index, plugin in enumerate(plugins):
        if not isinstance(plugin, dict):
            invalid(f'plugins[{index}]', 'a mapping with a factory')
        callable_ref(plugin.get('factory'), f'plugins[{index}].factory')
        if 'path' in plugin:
            location = plugin['path']
            if (not isinstance(location, str) or not location.strip() or PureWindowsPath(location).anchor
                    or '..' in PureWindowsPath(location).parts):
                invalid(f'plugins[{index}].path', 'a relative import directory inside the workspace')
        if 'options' in plugin and not isinstance(plugin['options'], dict):
            invalid(f'plugins[{index}].options', 'a table')
    return data


def _invalid_path_part(part):
    reserved = ntpath.isreserved(part) if hasattr(ntpath, 'isreserved') else PureWindowsPath(part).is_reserved()
    return (not part.strip(' .') or part != part.strip() or reserved
            or re.search(r'[<>:"/\\|?*\x00-\x1f]', part))


def _output_filename(value, field):
    name = value if isinstance(value, str) else ''
    has_suffix = name.lower().endswith('.docx')
    stem = name[:-5] if has_suffix else name
    if (not has_suffix and ntpath.splitext(name)[1]) or not stem.strip(' .') or _invalid_path_part(name):
        raise ValueError(f'{field} must be a filename without a directory and with no extension or a .docx extension')
    return name if has_suffix else name + '.docx'


def _output_subdir(value, field):
    parts = re.split(r'[/\\]', toolkit.text(value, field, nonempty=True))
    if any(_invalid_path_part(part) for part in parts):
        raise ValueError(f'{field} must be a relative subdirectory')
    return Path(*parts)


def build_options(params, where, *, report=None):
    """Read independent output settings. A child must always be valid before parsing."""
    def invalid(error):
        if report is None:
            raise error
        report(error)

    removed = {'word-update-on-export', 'index-refresh-on-open'} & params.keys()
    if removed:
        invalid(DiagnosticError('unknown_build_option', f"{', '.join(sorted(removed))} removed; use build.pre-publish",
                                path=where, field=sorted(removed)[0]))
    values = build_metadata(params, where)

    def read(key, parse, default=None):
        if key not in values:
            return default
        field = f'build.{key}'
        try:
            return parse(values[key], field)
        except ValueError as error:
            invalid(DiagnosticError('invalid_build_option', str(error), path=where, field=field))
            return default

    return {'output-filename': read('output-filename', _output_filename),
            'output-subdir': read('output-subdir', _output_subdir),
            'read-only': read('read-only', toolkit.bool, True)}


def queue_names(params, where, key, report=None):
    build = build_metadata(params, where)
    field = f'{where}: build.{key}'

    def invalid(error):
        problem = DiagnosticError('invalid_queue', str(error), field=f'build.{key}', path=where,
                                  hint='Use a YAML list of hook names.')
        if report is None:
            raise problem from error
        report(problem)

    try:
        items = toolkit.list(build.get(key, []), field)
    except ValueError as error:
        invalid(error)
        return ()
    names = []
    for number, node in enumerate(items, 1):
        try:
            names.append(toolkit.text(node, f'{field} item {number}', nonempty=True))
        except ValueError as error:
            invalid(error)
    return tuple(names)


def parse_project_toml(raw, path):
    try:
        return tomllib.loads(raw.decode('utf-8-sig'))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as error:
        raise DiagnosticError('invalid_toml', f'Invalid TOML: {error}', path=path,
                              hint='Check TOML syntax and UTF-8 encoding.') from error


def read_project(path):
    """Return None only when a parsed project does not declare a Typeast workspace."""
    data = parse_project_toml(path.read_bytes(), path)
    tool = data.get('tool', {})
    if not isinstance(tool, dict) or 'typeast' not in tool:
        return None
    settings = tool['typeast']
    if not isinstance(settings, dict):
        raise DiagnosticError('invalid_workspace', 'Expected a [tool.typeast] table',
                              path=path, field='tool.typeast', hint='Define workspace settings under [tool.typeast].')
    return WorkspaceConfig(path, validate_workspace(settings, path))


def resolve_workspace(source, config=None):
    """Resolve one workspace. An explicit path never falls back to an ancestor."""
    if config is not None:
        path = Path(config).resolve()
        if path.suffix.lower() != '.toml':
            raise DiagnosticError('invalid_workspace', 'Expected a TOML file with [tool.typeast]', path=path,
                                  hint='Pass --config path/to/pyproject.toml.')
        if not path.is_file():
            raise DiagnosticError('workspace_not_found', 'Workspace configuration file not found', path=path,
                                  hint='Pass --config path/to/pyproject.toml.')
        project = read_project(path)
        if project is None:
            raise DiagnosticError('invalid_workspace', 'Missing [tool.typeast] table', path=path,
                                  field='tool.typeast', hint='Add [tool.typeast] to the selected file.')
        return project

    path = Path(source).resolve()
    start = path if path.is_dir() else path.parent
    for folder in (start, *start.parents):
        candidate = folder / PROJECT_FILE
        if candidate.is_file():
            project = read_project(candidate)
            if project is not None:
                return project
    raise DiagnosticError('workspace_not_found', 'Cannot locate pyproject.toml with [tool.typeast] above the selected path',
                          path=path, hint='Add [tool.typeast] to pyproject.toml or pass --config.')


def find_root(path):
    return resolve_workspace(path).path.parent


def load_config(root, config=None):
    return resolve_workspace(root, config if config is not None else Path(root) / PROJECT_FILE).settings


def output_directory(root, config):
    return root / config.get('output-dir', 'output')


def default_output_path(root, config, relative, *, subdir=None, filename=None):
    directory = output_directory(root, config)
    if subdir is not None:
        directory /= subdir
    return directory / relative.parent / (filename or relative.with_suffix('.docx').name)


def resolve_source(root, source, config=None, *, require_file=True):
    config = load_config(root) if config is None else config
    source_path = Path(source).resolve()
    source_root = (root / config.get('source-root', '.')).resolve()
    if ((require_file and not source_path.is_file()) or source_path.suffix.lower() != '.md'
            or not source_path.is_relative_to(source_root)):
        raise ValueError('Select a Markdown file inside configured source-root: ' + str(source_root))
    return source_path, source_root


def local_namespace(directory):
    """Give each source directory its own import cache without changing sys.path."""
    name = '_typeast_local_' + sha256(str(directory).encode('utf-8')).hexdigest()[:24]
    if name not in sys.modules:
        spec = ModuleSpec(name, loader=None, is_package=True)
        spec.submodule_search_locations = [str(directory)]
        sys.modules.setdefault(name, module_from_spec(spec))
    return name


def plugin_packages(spec, namespace):
    """Expose only packages already loaded along the configured factory's import path."""
    module, _ = _callable_parts(spec)
    while module:
        loaded = sys.modules.get(f'{namespace}.{module}' if namespace else module)
        if hasattr(loaded, '__path__'):
            yield module, loaded
        module = module.rpartition('.')[0]


def load_callable(spec, *, namespace=None):
    module, name = _callable_parts(spec)
    prefix = f'{namespace}.' if namespace else ''
    callback = getattr(import_module(prefix + module), name)
    if not callable(callback):
        raise ValueError('Not callable: ' + spec)
    return callback
