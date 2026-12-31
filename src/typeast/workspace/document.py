"""A workspace PARSE result and its data-only JSON representation."""
from copy import deepcopy
import json
import os
import re
from math import isfinite
from pathlib import Path, PureWindowsPath
from typing import Any, NoReturn

from typeast import DiagnosticError
from typeast.engine.extensions import extension_name
from typeast.engine.metadata import from_meta, same_value, to_meta
from typeast.engine.parameters import CONTROL_FIELDS
from typeast.engine.plan import BuildPlan, check_entry_config
from typeast.engine.resources import dependency_path
from typeast.engine.scopes import checked_divs
from typeast.engine.selectors import child_slots
from typeast.engine.sources import LocalDiv, ParsedTree, SourceDiv, source_name
from typeast.engine.validation import validate_document, validate_native_meta

from ._resources import absolute_resource_id, resource_fingerprints, resource_paths
from ._versions import PARSED_DOCUMENT_SCHEMA_VERSION, typeast_version
from .config import PROJECT_FILE, build_options, queue_names
from .inputs import WorkspaceInputs, original_path


def _invalid(field, reason) -> NoReturn:
    raise DiagnosticError('invalid_parsed_document', reason, field=field,
                          hint='Use ParsedDocument.to_json() from a compatible Typeast installation.')


def _text(value, field):
    if not isinstance(value, str) or not value.strip() or '\0' in value:
        _invalid(field, 'Expected a nonempty string')
    return value


def _relative(name, field):
    if PureWindowsPath(_text(name, field)).anchor or '\\' in name:
        _invalid(field, 'Expected a workspace-relative path. Keep sources on the same drive as the workspace.')
    return name


def _location(path, root, field):
    return _relative(source_name(path, root), 'typeast.' + field)


def _path(root, name, field):
    return (root / _relative(name, field)).resolve()


def _mapping(data, field, keys=None):
    if not isinstance(data, dict) or (keys is not None and set(data) != set(keys)):
        _invalid(field, 'Expected an object' if keys is None else 'Expected fields ' + ', '.join(keys))
    return data


def _array(data, field):
    if not isinstance(data, list):
        _invalid(field, 'Expected an array')
    return data


def _unique(items):
    result = {}
    for key, value in items:
        if key in result:
            _invalid(key, 'Duplicate JSON field')
        result[key] = value
    return result


def _check_values(value, field):
    # JSON silently turns tuples into lists and numbers used as object keys into strings.
    if isinstance(value, dict):
        for key, child in value.items():
            if not isinstance(key, str):
                _invalid(field, 'Object keys must be strings')
            _check_values(child, f'{field}.{key}')
    elif isinstance(value, list):
        for i, child in enumerate(value):
            _check_values(child, f'{field}[{i}]')
    elif value is not None and type(value) not in (bool, int, str):
        if type(value) is not float or not isfinite(value):
            _invalid(field, 'Expected a finite JSON value')


def _divs(items):
    """Follow the same content order as the scope scanner, even inside tables and notes."""
    for owner, key, node in child_slots(items):
        if node['t'] == 'Div':
            yield owner, key, node
        if isinstance(node.get('c'), (list, dict)):
            yield from _divs(node['c'])


def _scope(node, root, index):
    if isinstance(node, SourceDiv):
        return {'source': _location(node.source_path, root, f'scopes[{index}].source'), 'params': node.params}
    if isinstance(node, LocalDiv):
        return {'params': node.params}
    return None


def _restore_scopes(tree, scopes, root):
    # Each Div owns a slot, including transparent Divs. IDs may be absent or reused.
    locations = list(_divs(tree['blocks']))
    if len(locations) != len(_array(scopes, 'typeast.scopes')):
        _invalid('typeast.scopes', 'Expected one scope slot per Div')
    for i, ((owner, key, node), saved) in enumerate(zip(locations, scopes)):
        if saved is None:
            continue
        field = f'typeast.scopes[{i}]'
        source = isinstance(saved, dict) and 'source' in saved
        _mapping(saved, field, ['params', 'source'] if source else ['params'])
        params = _mapping(saved['params'], field + '.params')
        if source:
            path = _path(root, saved['source'], field + '.source')
            restored = SourceDiv(path, params, *node['c'])
            restored.update(node)
        else:
            restored = LocalDiv(node)
            restored.params = params
        owner[key] = restored


def _digest(record, field):
    _mapping(record, field, ['sha256', 'bytes'])
    if not re.fullmatch('[a-f0-9]{64}', _text(record['sha256'], field + '.sha256')):
        _invalid(field + '.sha256', 'Expected a lowercase SHA-256 digest')
    if type(record['bytes']) is not int or record['bytes'] < 0:
        _invalid(field + '.bytes', 'Expected a nonnegative file size')
    return record


def _restore_dependencies(value) -> tuple[Path, ...]:
    """Validate portable declarations without touching the filesystem."""
    field = 'typeast.dependencies'
    paths: dict[Path, None] = {}
    for i, item in enumerate(_array(value, field)):
        name = _text(item, f'{field}[{i}]')
        path = dependency_path(name)
        if (path is None or (path.anchor and not path.is_absolute())
                or Path(os.path.normpath(path)).as_posix() != name or path in paths):
            _invalid(f'{field}[{i}]', 'Expected a unique normalized local file path')
        paths[path] = None
    return tuple(paths)


def _restore_resources(state, paths):
    field = 'typeast.resources'
    relative = {}
    for name, record in _mapping(state['resources'], field).items():
        _relative(name, field)
        path = Path(name)
        if Path(os.path.normpath(path)).as_posix() != name or name == '.' or path in relative:
            _invalid(field, 'Expected a unique normalized relative resource path')
        relative[path] = _digest(record, field)
    # Rebuild the bindings from the actual targets. JSON object order is insignificant.
    field = 'typeast.absolute_resources'
    records = _mapping(state['absolute_resources'], field)
    absolute = {absolute_resource_id(p): p for p in paths if p.is_absolute()}
    if records.keys() != absolute.keys():
        _invalid(field, 'Expected one entry for each referenced absolute resource ID')
    result = {p: relative[p] for p in paths if p in relative}
    for identifier, path in absolute.items():
        record = records[identifier]
        if record is not None:
            result[path] = _digest(record, f'{field}.{identifier}')
    return result


def _restore_plan(data, path):
    field = 'typeast.plan'
    data = _mapping(data, field, ['profile', 'build', 'rule_overrides'])
    profile = data['profile']
    if profile is not None:
        profile = _text(profile, field + '.profile')
    build = _mapping(data['build'], field + '.build')
    if {'pre-parse', 'post-parse', 'profile'} & build.keys():
        _invalid(field + '.build', 'A saved plan cannot repeat source hooks or choose another profile')
    before = field + '.build.pre-render'
    pre = [_text(name, before) for name in _array(build.get('pre-render'), before)]
    # Validate shapes without loading a workspace or resolving any callbacks.
    params = {'build': build}
    build_options(params, path)

    for key in ('post-render', 'pre-publish', 'pre-publish-append', 'post-publish'):
        if key in build:
            queue_names(params, path, key)
    rules = set()
    for pair in _array(data['rule_overrides'], field + '.rule_overrides'):
        if not isinstance(pair, list) or len(pair) != 2 or pair[0] not in ('transform', 'write', 'layout'):
            _invalid(field + '.rule_overrides', 'Expected renderer kind and name')
        rules.add((pair[0], _text(pair[1], field + '.rule_overrides')))
    return BuildPlan.capture(profile, build, pre, rules)


def _input_state(value):
    field = 'typeast.input'
    origin = _mapping(value, field, ['provider', 'identity', 'selector'])
    try:
        extension_name(origin['provider'], 'input provider')
    except ValueError as error:
        _invalid(field + '.provider', str(error))
    if origin['identity'] is not None:
        _text(origin['identity'], field + '.identity')
    if origin['selector'] is not None or origin['identity'] is not None:
        _text(origin['selector'], field + '.selector')
    return origin


class ParsedDocument(ParsedTree):
    """A scoped AST returned by workspace.parse(). Only to_json() includes the render input."""

    config: Path
    provider: str
    identity: str | None = None
    selector: str | None = None
    _dependencies: tuple[Path, ...] = ()

    def _capture(self, selected, scopes, resources):
        self._resources = resources
        self.entry, self.config = selected.original.source, selected.original.config
        self.provider, self.identity, self.selector = selected.provider, selected.identity, selected.selector
        if selected.is_relocated:
            self.path = original_path(selected, self.path)
            self.source_path = original_path(selected, self.source_path)
            for part in scopes.sources:
                part.source_path = original_path(selected, part.source_path)

    def _validate(self):
        validate_document(self)
        check_entry_config(self['meta'], self.path, 'PARSE', 'document', self.plan.settings())

    def _saved_resources(self, paths):
        # Reopening a historical tree may be expensive. Saving unchanged or
        # reduced inputs does not execute plugins, reload sources or touch files.
        if all(p in self._resources for p in paths):
            return {p: self._resources[p] for p in paths}
        with WorkspaceInputs(self.entry, self.config).open(resume=self) as (selected, _):
            return resource_fingerprints(paths, selected.root, previous=self._resources)

    def _working_copy(self, selected):
        """Rendering mutates blocks, links and metadata. Never consume a caller's tree."""
        self._validate()
        tree = deepcopy(self)
        if selected.is_relocated:
            def relocate(path):
                if path.is_relative_to(selected.original.root):
                    return selected.root / path.relative_to(selected.original.root)
                return path

            tree.path = relocate(tree.path)
            tree.source_path = relocate(tree.source_path)
            for _, _, node in _divs(tree['blocks']):
                if isinstance(node, SourceDiv):
                    node.source_path = relocate(node.source_path)
        return tree

    def _pandoc(self) -> dict[str, Any]:
        fields = {k: v for k, v in self['meta'].items() if k not in CONTROL_FIELDS}
        return {'pandoc-api-version': self['pandoc-api-version'],
                'meta': to_meta(fields, native=self.native_meta)['c'], 'blocks': self['blocks']}

    def _snapshot(self):
        self._validate()
        divs = checked_divs(self)
        root = self.config.parent
        pandoc = self._pandoc()
        meta = pandoc['meta']
        # Keep document values in Pandoc. Only controls and values that lose their
        # Python types in Pandoc (e.g. numbers or null) need separate storage.
        params = {k: v for k, v in self['meta'].items()
                  if k != 'build' and (k not in meta or not same_value(v, from_meta(meta[k])))}
        native = self.native_meta['c'] if self.native_meta else {}
        # A hook can change a rich title and a later hook can restore its original value.
        retained = {k: None if v == meta.get(k) else v for k, v in native.items()}
        paths = resource_paths(self, root, pandoc=pandoc)
        resources = self._saved_resources(paths)
        context = {
            'schema_version': PARSED_DOCUMENT_SCHEMA_VERSION, 'typeast_version': typeast_version(),
            'entry': _location(self.entry, root, 'entry'), 'path': _location(self.path, root, 'path'),
            'source': _location(self.source_path, root, 'source'), 'parser': self.parser,
            'input': _input_state({'provider': self.provider, 'identity': self.identity, 'selector': self.selector}),
            'plan': {
                'profile': self.profile,
                'build': {'pre-render': list(self.plan.pre_render), **self.plan.settings()},
                'rule_overrides': [list(pair) for pair in sorted(self.plan.rule_overrides)],
            },
            'dependencies': [p.as_posix() for p in self._dependencies],
            'resources': {p.as_posix(): record for p, record in resources.items() if not p.is_absolute()},
            'absolute_resources': {absolute_resource_id(p): resources.get(p) for p in paths if p.is_absolute()},
            'parameters': params, 'meta_order': list(self['meta']), 'native_meta': retained,
            'scopes': [_scope(node, root, i) for i, node in enumerate(divs)],
            'extra': {key: value for key, value in self.items() if key not in pandoc},
        }
        return {'pandoc': pandoc, 'typeast': context}, resources

    def to_json(self) -> str:
        """Save the edited document, retaining existing digests and capturing new references."""
        try:
            result, resources = self._snapshot()
            _check_values(result, 'document')
            raw = json.dumps(result, ensure_ascii=False, allow_nan=False, separators=(',', ':'))
            self._resources = resources
            return raw
        except DiagnosticError:
            raise
        except (TypeError, ValueError, KeyError, RecursionError) as error:
            _invalid('document', f'Cannot encode parsed document: {error}')

    @classmethod
    def from_json(cls, data: str | bytes, *, config: str | Path = PROJECT_FILE) -> 'ParsedDocument':
        """Restore data using a host configuration path supplied by the caller. Run no plugins."""
        try:
            result = json.loads(data, object_pairs_hook=_unique)
            _check_values(result, 'document')
            return cls._restore(result, Path(config).resolve())
        except DiagnosticError:
            raise
        except (ValueError, TypeError, KeyError, RecursionError, OSError) as error:
            _invalid('document', f'Cannot decode parsed document: {error}')

    @classmethod
    def _restore(cls, result, config):
        _mapping(result, 'document', ['pandoc', 'typeast'])
        state = _mapping(result['typeast'], 'typeast')
        version = state.get('schema_version')
        if type(version) is not int or version != PARSED_DOCUMENT_SCHEMA_VERSION:
            actual = repr(version) if type(version) is int else 'missing or invalid version'
            raise DiagnosticError(
                'invalid_parsed_document',
                f'Unsupported parsed document schema: expected {PARSED_DOCUMENT_SCHEMA_VERSION}, got {actual}',
                field='typeast.schema_version',
                hint='Regenerate the snapshot from the original source with typeast.workspace.parse(entry).to_json() '
                     'using the same input and build options.',
            )
        _mapping(state, 'typeast', ['schema_version', 'typeast_version', 'entry', 'path', 'source', 'plan',
                                    'parser', 'input', 'dependencies', 'resources', 'absolute_resources', 'parameters',
                                    'meta_order', 'native_meta', 'scopes', 'extra'])
        _text(state['typeast_version'], 'typeast.typeast_version')
        ast = _mapping(result['pandoc'], 'pandoc', ['pandoc-api-version', 'meta', 'blocks'])
        validate_document(ast, native=True)
        meta = ast['meta']
        root = config.parent
        path = _path(root, state['path'], 'typeast.path')
        plan = _restore_plan(state['plan'], path)
        params = _mapping(state['parameters'], 'typeast.parameters')
        if 'build' in params:
            _invalid('typeast.parameters.build', 'Build settings belong only to typeast.plan')
        values = {key: from_meta(item) for key, item in meta.items()}
        values.update(params)
        if settings := plan.settings():
            values['build'] = settings
        check_entry_config(values, path, 'restore', 'document', plan.settings())
        order = _array(state['meta_order'], 'typeast.meta_order')
        if len(order) != len(values) or set(order) != values.keys():
            _invalid('typeast.meta_order', 'Metadata names do not match the parsed document')
        native = {k: meta[k] if value is None else value
                  for k, value in _mapping(state['native_meta'], 'typeast.native_meta').items()}
        validate_native_meta(native)
        ast['meta'] = {k: values[k] for k in order}
        extra = _mapping(state['extra'], 'typeast.extra')
        if extra.keys() & ast.keys():
            _invalid('typeast.extra', 'Extra fields cannot replace Pandoc document fields')
        ast.update(extra)
        _restore_scopes(ast, state['scopes'], root)
        doc = cls(ast, path=path, source_path=_path(root, state['source'], 'typeast.source'),
                  parser=_text(state['parser'], 'typeast.parser'), plan=plan,
                  native_meta={'t': 'MetaMap', 'c': native} if native else None)
        pandoc = doc._pandoc()
        if not same_value(pandoc['meta'], meta):
            _invalid('typeast.parameters', 'Typed values conflict with Pandoc metadata')
        doc.entry = _path(root, state['entry'], 'typeast.entry')
        doc.config = config
        doc._dependencies = _restore_dependencies(state['dependencies'])
        doc._resources = _restore_resources(state, resource_paths(doc, root, pandoc=pandoc))
        origin = _input_state(state['input'])
        doc.provider, doc.identity, doc.selector = origin['provider'], origin['identity'], origin['selector']
        return doc
