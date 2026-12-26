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

from typeast.engine.diagnostics import DiagnosticError
from typeast.engine import parse_yaml_metadata
from typeast.engine.bindings import is_expanded
from typeast.engine.metadata import build_metadata, merge_metadata as merge
from typeast.engine.metadata import metadata_bool, metadata_list, metadata_text, resolve_metadata_includes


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

    if 'validator' in data:
        callable_ref(data['validator'], 'validator')
    for key in ('source-root', 'output-dir', 'defaults', 'entry'):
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


def build_options(params, where):
    """Validate template build metadata, without applying child settings."""
    removed = {'word-update-on-export', 'index-refresh-on-open'} & params.keys()
    if removed:
        raise ValueError(f"{where}: {', '.join(sorted(removed))} removed; use build.pre-publish")
    values = build_metadata(params, where)
    filename = values.get('output-filename')
    if 'output-filename' in values:
        name = filename if isinstance(filename, str) else ''
        has_docx_suffix = name.lower().endswith('.docx')
        stem = name[:-5] if has_docx_suffix else name
        reserved = ntpath.isreserved(name) if hasattr(ntpath, 'isreserved') else PureWindowsPath(name).is_reserved()
        if ((not has_docx_suffix and ntpath.splitext(name)[1])
                or not stem.strip(' .') or name != name.strip()
                or re.search(r'[<>:"/\\|?*\x00-\x1f]', name) or reserved):
            raise ValueError(f'{where}: build.output-filename must be a filename without a directory '
                             'and with no extension or a .docx extension')
        if not has_docx_suffix:
            name += '.docx'
    else:
        name = None
    subdir = values.get('output-subdir')
    if 'output-subdir' in values:
        value = metadata_text(subdir, f'{where}: build.output-subdir', nonempty=True)
        parts = re.split(r'[/\\]', value)
        if any(not part.strip(' .') or part != part.strip(' .') or
               re.search(r'[<>:"|?*\x00-\x1f]', part) or (ntpath.isreserved(part) if hasattr(ntpath, 'isreserved') else PureWindowsPath(part).is_reserved())
               for part in parts):
            raise ValueError(f'{where}: build.output-subdir must be a relative subdirectory')
        subdir = Path(*parts)
    read_only = metadata_bool(values['read-only'], f'{where}: build.read-only') if 'read-only' in values else True
    return {'output-filename': name, 'output-subdir': subdir, 'read-only': read_only}


def queue_names(params, where, key):
    build = build_metadata(params, where)
    if key not in build:
        return ()
    field = f'{where}: build.{key}'
    return tuple(metadata_text(node, f'{field} item {number}', nonempty=True)
                 for number, node in enumerate(metadata_list(build[key], field), 1))


def entry_metadata(params, root, config):
    if not config.get('defaults'):
        return params
    location = (root / config['defaults']).resolve()
    defaults = resolve_metadata_includes(parse_yaml_metadata(location), location)
    if is_expanded(params):
        # Expanded Markdown has consumed its source/AST queues. Filter defaults
        # before merging so explicit entry and profile queues are still validated.
        layers = [defaults]
        profiles = defaults.get('profiles', {})
        if isinstance(profiles, dict):
            layers.extend(value for value in profiles.values() if isinstance(value, dict))
        for layer in layers:
            # The serialized document already chose its renderer. A default
            # profile alias would schedule expansion again.
            layer.pop('renderer', None)
            layer.pop('parser', None)
            # The expanded entry already captured its selected provider scope.
            layer.pop('provide', None)
            build = layer.get('build', {})
            if isinstance(build, dict):
                for stage in ('pre-parse', 'post-parse', 'pre-render'):
                    build.pop(stage, None)
    return merge(defaults, params)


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

    path = Path.cwd() if source is None else Path(source).resolve()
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


def resolve_source(root, source, config=None):
    config = load_config(root) if config is None else config
    source_path = Path(source).resolve()
    source_root = (root / config.get('source-root', '.')).resolve()
    if not source_path.is_file() or source_path.suffix.lower() != '.md' or not source_path.is_relative_to(source_root):
        raise ValueError('Select a Markdown file inside configured source-root: ' + str(source_root))
    return source_path, source_root


def resolve_entry(project, source):
    """Use a CLI path as given or resolve the default relative to the selected TOML."""
    root, settings = project.path.parent, project.settings
    if source is not None:
        return resolve_source(root, source, settings)

    entry = settings.get('entry')
    hint = 'For example, set entry = "manuscript/main.md" under [tool.typeast].'
    if entry is None:
        raise DiagnosticError('missing_entry', 'Pass a Markdown file or set entry in [tool.typeast].',
                              path=project.path, field='entry', hint=hint)
    if PureWindowsPath(entry).anchor:
        raise DiagnosticError('invalid_workspace', 'entry must be relative to the workspace TOML file',
                              path=project.path, field='entry', hint=hint)
    try:
        return resolve_source(root, root / entry, settings)
    except ValueError as error:
        raise DiagnosticError('invalid_workspace', f'Invalid entry {entry!r}. {error}',
                              path=project.path, field='entry', hint=hint) from error


def local_namespace(directory):
    """Give each source directory its own import cache without changing sys.path."""
    name = '_typeast_local_' + sha256(str(directory).encode('utf-8')).hexdigest()[:24]
    if name not in sys.modules:
        spec = ModuleSpec(name, loader=None, is_package=True)
        spec.submodule_search_locations = [str(directory)]
        sys.modules.setdefault(name, module_from_spec(spec))
    return name


def load_callable(spec, *, namespace=None):
    module, name = _callable_parts(spec)
    prefix = f'{namespace}.' if namespace else ''
    try:
        callback = getattr(import_module(prefix + module), name)
    except (ImportError, AttributeError, TypeError) as error:
        detail = str(error).replace(prefix, '') if prefix else str(error)
        raise ValueError(f'Cannot load {spec}: {detail}') from error
    if not callable(callback):
        raise ValueError('Not callable: ' + spec)
    return callback
