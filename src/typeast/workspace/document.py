"""A workspace PARSE result and its data-only JSON representation."""
from copy import deepcopy
import json
from math import isfinite
from pathlib import Path, PureWindowsPath
from typing import Any, NoReturn

from typeast import DiagnosticError
from typeast.engine.metadata import from_meta, same_value, to_meta
from typeast.engine.parameters import CONTROL_FIELDS
from typeast.engine.selectors import child_slots
from typeast.engine.sources import LocalDiv, ParsedTree, SourceDiv, source_name
from typeast.engine.validation import validate_document, validate_native_meta

from ._versions import PARSED_DOCUMENT_SCHEMA_VERSION, typeast_version
from .config import PROJECT_FILE
from .inputs import original_path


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


class ParsedDocument(ParsedTree):
    """A scoped AST returned by workspace.parse(). Only to_json() includes the render input."""

    config: Path
    provider: str | None = None
    identity: str | None = None
    selector: str | None = None

    def _capture(self, selected, scopes):
        self.entry, self.config = selected.original.source, selected.original.config
        self.provider, self.identity, self.selector = selected.provider, selected.identity, selected.selector
        if selected.provider:
            self.path = original_path(selected, self.path)
            self.source_path = original_path(selected, self.source_path)
            for part in scopes.sources:
                part.source_path = original_path(selected, part.source_path)

    def _working_copy(self, selected):
        """Rendering mutates blocks, links and metadata. Never consume a caller's tree."""
        # A caller may have edited the live dictionary since PARSE. Validate
        # before provider rebasing or workspace option binding inspects it.
        validate_document(self)
        tree = deepcopy(self)
        if selected.provider:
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
        validate_document(self)
        root = self.config.parent
        pandoc = self._pandoc()
        meta = pandoc['meta']
        # Keep document values in Pandoc. Only controls and values that lose their
        # Python types in Pandoc (e.g. numbers or null) need separate storage.
        params = {k: v for k, v in self['meta'].items() if k not in meta or not same_value(v, from_meta(meta[k]))}
        native = self.native_meta['c'] if self.native_meta else {}
        # A hook can change a rich title and a later hook can restore its original value.
        retained = {k: None if v == meta.get(k) else v for k, v in native.items()}
        context = {
            'schema_version': PARSED_DOCUMENT_SCHEMA_VERSION, 'typeast_version': typeast_version(),
            'entry': _location(self.entry, root, 'entry'), 'path': _location(self.path, root, 'path'),
            'source': _location(self.source_path, root, 'source'), 'profile': self.profile, 'parser': self.parser,
            'input': {'provider': self.provider, 'identity': self.identity, 'selector': self.selector}
            if self.provider else None,
            'pre_render': list(self.pre_render), 'rule_overrides': [list(pair) for pair in sorted(self.rule_overrides)],
            'parameters': params, 'meta_order': list(self['meta']), 'native_meta': retained,
            'scopes': [_scope(node, root, i) for i, (_, _, node) in enumerate(_divs(self['blocks']))],
            'extra': {key: value for key, value in self.items() if key not in pandoc},
        }
        return {'pandoc': pandoc, 'typeast': context}

    def to_json(self) -> str:
        """Serialize the standard Pandoc document and separate Typeast declarations."""
        try:
            result = self._snapshot()
            _check_values(result, 'document')
            return json.dumps(result, ensure_ascii=False, allow_nan=False, separators=(',', ':'))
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
            _invalid('typeast.schema_version', 'Unsupported parsed document schema')
        _mapping(state, 'typeast', ['schema_version', 'typeast_version', 'entry', 'path', 'source', 'profile',
                                    'parser', 'input', 'pre_render', 'rule_overrides', 'parameters', 'meta_order',
                                    'native_meta', 'scopes', 'extra'])
        _text(state['typeast_version'], 'typeast.typeast_version')
        ast = _mapping(result['pandoc'], 'pandoc', ['pandoc-api-version', 'meta', 'blocks'])
        validate_document(ast, native=True)
        meta = ast['meta']
        params = _mapping(state['parameters'], 'typeast.parameters')
        values = {key: from_meta(item) for key, item in meta.items()}
        values.update(params)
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
        root = config.parent
        _restore_scopes(ast, state['scopes'], root)
        pre = tuple(_text(name, 'typeast.pre_render') for name in _array(state['pre_render'], 'typeast.pre_render'))
        rules = set()
        for pair in _array(state['rule_overrides'], 'typeast.rule_overrides'):
            if not isinstance(pair, list) or len(pair) != 2 or pair[0] not in ('transform', 'write', 'layout'):
                _invalid('typeast.rule_overrides', 'Expected renderer kind and name')
            rules.add((pair[0], _text(pair[1], 'typeast.rule_overrides')))
        profile = state['profile']
        doc = cls(ast, path=_path(root, state['path'], 'typeast.path'),
                  source_path=_path(root, state['source'], 'typeast.source'),
                  profile=_text(profile, 'typeast.profile') if profile is not None else None,
                  parser=_text(state['parser'], 'typeast.parser'), pre_render=pre, rule_overrides=frozenset(rules),
                  native_meta={'t': 'MetaMap', 'c': native} if native else None)
        if not same_value(doc._pandoc()['meta'], meta):
            _invalid('typeast.parameters', 'Typed values conflict with Pandoc metadata')
        doc.entry = _path(root, state['entry'], 'typeast.entry')
        doc.config = config
        if state['input'] is not None:
            origin = _mapping(state['input'], 'typeast.input', ['provider', 'identity', 'selector'])
            doc.provider = _text(origin['provider'], 'typeast.input.provider')
            doc.identity = _text(origin['identity'], 'typeast.input.identity')
            doc.selector = _text(origin['selector'], 'typeast.input.selector')
        return doc
