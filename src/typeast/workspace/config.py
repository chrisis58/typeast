"""Workspace configuration and plugin loading, without application policy."""
from importlib import import_module
import ntpath
from pathlib import Path, PureWindowsPath
import re

import yaml

from typeast.engine.diagnostics import DiagnosticError
from typeast.engine import parse_yaml_metadata
from typeast.engine.bindings import is_expanded
from typeast.engine.metadata import build_metadata, merge_metadata as merge
from typeast.engine.metadata import metadata_bool, metadata_list, metadata_text, resolve_metadata_includes


def yaml_map(path):
    try:
        data = yaml.safe_load(path.read_text(encoding='utf-8-sig'))
    except yaml.YAMLError as error:
        raise DiagnosticError('invalid_yaml', f'Invalid YAML: {error}', path=path,
                              hint='Check YAML indentation, quoting and list syntax.') from error
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise DiagnosticError('invalid_workspace', 'must contain a YAML mapping', path=path,
                              hint='Use a mapping of workspace options.')
    return data


def _callable_parts(spec):
    module, _, name = spec.partition('::')
    if not name.isidentifier() or not all(part.isidentifier() for part in module.split('.')):
        raise ValueError(f'Expected module::callable, got {spec!r}')
    return module, name


def validate_workspace(data, path, *, historical=False):
    def invalid(field, expected):
        raise DiagnosticError('invalid_workspace', f'{field}: expected {expected}', path=path,
                              field=field, hint=f'Set {field} to {expected}.')

    def callable_ref(mapping, key, field):
        spec = mapping.get(key)
        if not isinstance(spec, str):
            invalid(field, 'module::callable')
        if historical and spec.count(':') == 1:
            spec = mapping[key] = spec.replace(':', '::')
        try:
            _callable_parts(spec)
        except ValueError:
            invalid(field, 'module::callable')

    if 'validator' in data:
        callable_ref(data, 'validator', 'validator')
    for key in ('source-root', 'output-dir', 'defaults'):
        if key in data and (not isinstance(data[key], str) or not data[key].strip()):
            invalid(key, 'a nonempty string')
    plugins = data.get('plugins', [])
    if not isinstance(plugins, list):
        invalid('plugins', 'a list of plugin declarations')
    for index, plugin in enumerate(plugins):
        if not isinstance(plugin, dict):
            invalid(f'plugins[{index}]', 'a mapping with a factory')
        callable_ref(plugin, 'factory', f'plugins[{index}].factory')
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


def find_root(path):
    path = Path(path).resolve()
    for candidate in (path if path.is_dir() else path.parent, *path.parents):
        if (candidate / 'workspace.yml').is_file():
            return candidate
    raise DiagnosticError('workspace_not_found', 'Cannot locate workspace.yml above the selected file; use --config',
                          path=path, hint='Pass --config or create workspace.yml in a parent directory.')


def load_config(root, config=None, *, historical=False):
    path = Path(config) if config else root / 'workspace.yml'
    return validate_workspace(yaml_map(path), path, historical=historical)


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


def load_callable(spec):
    module, name = _callable_parts(spec)
    try:
        callback = getattr(import_module(module), name)
    except (ImportError, AttributeError, TypeError) as error:
        raise ValueError(f'Cannot load {spec}: {error}') from error
    if not callable(callback):
        raise ValueError('Not callable: ' + spec)
    return callback
