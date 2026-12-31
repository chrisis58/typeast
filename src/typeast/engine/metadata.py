"""Convert and validate Pandoc metadata and resolve YAML includes."""
from collections.abc import Callable, Iterable, Mapping
from copy import deepcopy
from pathlib import Path
import re
from typing import Any

import yaml

from .diagnostics import DiagnosticError, source_errors
from .resources import PackagePath


def to_meta(value: Any, *, native: dict[str, Any] | None = None) -> dict[str, Any]:
    """Encode Python fields, retaining the markup of unchanged Pandoc values."""
    if isinstance(value, Mapping):
        children = native['c'] if native and native['t'] == 'MetaMap' else {}
        return {'t': 'MetaMap', 'c': {key: to_meta(item, native=children.get(key)) for key, item in value.items()}}
    if isinstance(value, (list, tuple)):
        children = native['c'] if native and native['t'] == 'MetaList' else []
        return {'t': 'MetaList', 'c': [to_meta(item, native=children[i] if i < len(children) else None)
                                       for i, item in enumerate(value)]}
    if isinstance(value, bool):
        return {'t': 'MetaBool', 'c': value}
    if native and native['t'] in ('MetaInlines', 'MetaBlocks') and value == plain(native):
        return native
    return {'t': 'MetaString', 'c': '' if value is None else str(value)}


def plain(value: object) -> str:
    """Extract plain text from Pandoc nodes, inline lists or scalar text and numbers."""
    if type(value) in (str, int, float):
        return str(value)
    if isinstance(value, list):
        return "".join(plain(item) for item in value)
    if not isinstance(value, Mapping) or "t" not in value:
        return ""
    kind = value["t"]
    content: Any = value.get("c")
    if kind in {"Space", "SoftBreak", "LineBreak"}:
        return " "
    if kind in {"OrderedList", "BulletList"}:
        items = content[1] if kind == "OrderedList" else content
        return "\n".join("\n".join(plain(block) for block in item) for item in items)
    if kind in {"MetaBlocks", "BlockQuote", "Div", "LineBlock"}:
        blocks = content[1] if kind == "Div" else content
        return "\n".join(plain(block) for block in blocks)
    if kind in {"Span", "Link", "Image", "Cite", "Code", "Quoted"}:
        content = content[1]
    if kind in {"Header", "CodeBlock"}:
        content = content[-1]
    return plain(content)


def from_meta(node: dict[str, Any]) -> Any:
    """Convert Pandoc metadata to Python values, rendering marked-up text as plain text."""
    kind = node["t"]
    value = node["c"]
    if kind == "MetaMap":
        return {key: from_meta(item) for key, item in value.items()}
    if kind == "MetaList":
        return [from_meta(item) for item in value]
    if kind == "MetaBool":
        return value
    return plain(node)


def merge_parser_meta(params, native):
    """Fill gaps in resolved template fields. Keep native nodes only where they won."""
    retained = {}
    for key, node in native.items():
        if key not in params:
            params[key] = from_meta(node)
            retained[key] = node
        elif node['t'] == 'MetaMap' and isinstance(params[key], dict):
            retained[key] = {'t': 'MetaMap', 'c': merge_parser_meta(params[key], node['c'])}
    return retained


def metadata_mapping(node: object, where: str, keys: Iterable[str] | None = None) -> dict[str, Any]:
    """Require a dictionary and optionally restrict the allowed keys."""
    if not isinstance(node, dict):
        raise ValueError(f"{where} must be a mapping")
    if keys is not None:
        unknown = node.keys() - keys
        if unknown:
            raise ValueError(f"{where}: unknown option {', '.join(sorted(unknown))}")
    return node


def metadata_list(node: object, where: str) -> list[Any]:
    """Require a list without coercing strings or other iterables."""
    if not isinstance(node, list):
        raise ValueError(f"{where} must be a list")
    return node


def metadata_bool(node: object, where: str) -> bool:
    """Require a boolean. Strings and numbers are rejected."""
    if not isinstance(node, bool):
        raise ValueError(f"{where} must be boolean")
    return node


def metadata_text(node: object, where: str, *, nonempty: bool = False) -> str:
    """Read a string or number as text. With nonempty=True, reject whitespace-only text."""
    if type(node) not in (str, int, float) or (nonempty and not str(node).strip()):
        label = "nonempty text" if nonempty else "text or a number"
        raise ValueError(f"{where} must be {label}")
    return str(node)


def same_value(left, right):
    """Python equality alone would discard YAML edits such as 1 -> true."""
    if type(left) is not type(right):
        return False
    if isinstance(left, dict):
        return left.keys() == right.keys() and all(same_value(v, right[k]) for k, v in left.items())
    if isinstance(left, list):
        return len(left) == len(right) and all(same_value(a, b) for a, b in zip(left, right))
    return left == right


def merge_metadata(defaults: dict[str, Any], overrides: Mapping[str, Any], *,
                   path: tuple[str, ...] = ()) -> dict[str, Any]:
    """Merge the metadata layers, including alternative units for Word styles."""
    result = deepcopy(defaults)
    if len(path) == 3 and path[:2] == ('docx', 'styles'):
        for alternatives in (
            ('line-spacing', 'line-spacing-pt'),
            ('space-before-pt', 'space-before-lines'),
            ('space-after-pt', 'space-after-lines'),
            ('left-indent-pt', 'left-indent-chars'),
            ('first-line-chars', 'hanging-indent-pt', 'hanging-indent-chars'),
        ):
            if overrides.keys() & set(alternatives):
                for key in alternatives:
                    if key not in overrides:
                        result.pop(key, None)
        if 'font' in overrides:
            for key in ('font-latin', 'font-east-asian'):
                if key not in overrides:
                    result.pop(key, None)
    for key, value in overrides.items():
        old = result.get(key, {})
        if isinstance(value, dict) and isinstance(old, dict):
            result[key] = merge_metadata(old, value, path=(*path, key))
        else:
            result[key] = deepcopy(value)
    return result


def _settings_mapping(value, where, field):
    with source_errors(where, field=field):
        return metadata_mapping(value, field)


def build_metadata(params, where, *, prefix=''):
    for old, new in (('preprocess', 'pre-parse, build.post-parse or build.pre-render'), ('postprocess', 'post-render')):
        if old in params:
            raise DiagnosticError('unknown_build_option', f'move top-level {old} to build.{new}',
                                  path=where, field=prefix + old)
    build = _settings_mapping(params.get('build', {}), where, prefix + 'build')
    unknown = build.keys() - {'pre-parse', 'post-parse', 'pre-render', 'post-render', 'pre-publish', 'post-publish',
                              'profile', 'pre-publish-append', 'output-subdir', 'output-filename', 'read-only'}
    if unknown:
        raise DiagnosticError('unknown_build_option', f'{prefix}build: unknown option {", ".join(sorted(unknown))}',
                              path=where, field=prefix + 'build.' + sorted(unknown)[0],
                              hint='Check the supported build keys.')
    return build


def _check_profile(body, where, key):
    field = f'profiles.{key}'
    values = _settings_mapping(body, where, field)
    for nested in ('profiles', 'include'):
        if nested in values:
            raise DiagnosticError('invalid_profile', f'{field}: profiles and include are not allowed inside a profile',
                                  path=where, field=f'{field}.{nested}')
    if 'profile' in build_metadata(values, where, prefix=field + '.'):
        raise DiagnosticError('invalid_profile', 'A profile cannot select another profile',
                              path=where, field=f'{field}.build.profile')


def _override_tree(value, field='overrides'):
    """Copy only data that could have been written as frontmatter."""
    if isinstance(value, Mapping):
        result = {}
        for key, child in value.items():
            if not isinstance(key, str) or not key.strip():
                raise DiagnosticError('invalid_override', 'Override keys must be nonempty strings', field=field)
            result[key] = _override_tree(child, f'{field}.{key}')
        return result
    if isinstance(value, list):
        return [_override_tree(item, f'{field}[{i}]') for i, item in enumerate(value)]
    if value is None or type(value) in (str, int, float, bool):
        return value
    raise DiagnosticError('invalid_override', 'Expected a YAML parameter value', field=field)


ProfileSelector = Callable[[frozenset[str]], str | None]


def resolve_profile(params, where, requested: str | ProfileSelector | None = None, *, overrides=None, packages=None):
    """Select once before applying per-run values. A selector returning None forces the base settings."""
    if overrides is not None and not isinstance(overrides, Mapping):
        raise DiagnosticError('invalid_override', 'overrides must be a mapping', path=where, field='overrides')
    extra = _override_tree(overrides or {})
    if 'include' in extra:
        extra = resolve_metadata_includes(extra, where, packages=packages)
    build = build_metadata(params, where)
    override_build = build_metadata(extra, where)
    profiles = _settings_mapping(params.get('profiles', {}), where, 'profiles')
    if 'profiles' in extra:
        profiles = merge_metadata(profiles, _settings_mapping(extra.pop('profiles'), where, 'profiles'))
    for key, node in profiles.items():
        _check_profile(node, where, key)
    for layer in (build, override_build):
        if 'profile' in layer and (not isinstance(layer['profile'], str) or not layer['profile'].strip()):
            raise DiagnosticError('invalid_profile', 'build.profile must be a nonempty name',
                                  path=where, field='build.profile')
    if requested is None:
        selected = override_build.get('profile', build.get('profile'))
    else:
        selected = requested(frozenset(profiles)) if callable(requested) else requested
        if selected is not None and (not isinstance(selected, str) or not selected.strip()):
            raise DiagnosticError('invalid_profile', 'Expected a nonempty profile name', path=where, field='profiles')
    effective = {key: node for key, node in params.items() if key != 'profiles'}
    if selected is not None:
        if selected not in profiles:
            raise DiagnosticError('unknown_profile', f'unknown build profile {selected!r}', path=where,
                                  field='profiles' if requested is not None else 'build.profile',
                                  hint='Choose a configured profile: ' + (', '.join(sorted(profiles)) or 'omit the selection'))
        effective = merge_metadata(effective, profiles[selected])
    effective = merge_metadata(effective, extra)
    # A selector is consumed here, before any queue or child can see it.
    if 'build' in effective:
        effective['build'].pop('profile', None)
    return effective, selected


class _AliasError(ValueError):
    def __init__(self, event, index):
        self.mark = event.start_mark
        self.field = index.value if isinstance(index, yaml.ScalarNode) else None
        super().__init__(f'YAML aliases are not supported in local parameters (*{event.anchor})')


class _ParamsLoader(yaml.SafeLoader):
    """Keep YAML parameter trees unambiguous before converting them to Pandoc."""

    def construct_object(self, node, deep=False):
        if node.tag not in self.allowed_tags:
            raise ValueError(f'unsupported YAML type {node.tag!r}')
        return super().construct_object(node, deep=deep)

    allowed_tags = {f'tag:yaml.org,2002:{kind}' for kind in
                    ('map', 'seq', 'str', 'null', 'bool', 'int', 'float')}

    def compose_node(self, parent, index):
        if self.check_event(yaml.AliasEvent):
            raise _AliasError(self.peek_event(), index)
        return super().compose_node(parent, index)

    def construct_mapping(self, node, deep=False):
        result = {}
        for key_node, value_node in node.value:
            key = self.construct_object(key_node, deep=deep)
            if not isinstance(key, str):
                raise ValueError('parameter names must be strings')
            if key in result:
                raise ValueError(f'duplicate parameter {key!r}')
            result[key] = self.construct_object(value_node, deep=deep)
        return result


# Do not interpret dates, timestamps or words such as "on" as special
# values. PyYAML's default resolvers are shared by unrelated YAML consumers.
_ParamsLoader.yaml_implicit_resolvers = {
    key: [(tag, regex) for tag, regex in rules
          if tag not in ('tag:yaml.org,2002:timestamp', 'tag:yaml.org,2002:bool')]
    for key, rules in yaml.SafeLoader.yaml_implicit_resolvers.items()
}
_ParamsLoader.add_implicit_resolver('tag:yaml.org,2002:bool',
                                    re.compile(r'^(?:true|True|TRUE|false|False|FALSE)$'), list('tTfF'))


def parse_overrides(options):
    """Parse repeated CLI paths with the frontmatter loader, in command-line order."""
    result = {}
    for item in options:
        name, sep, raw = item.partition('=')
        keys = name.split('.')
        if not sep or any(not key.strip() or key != key.strip() for key in keys):
            raise DiagnosticError('invalid_override', 'Expected --set key.subkey=value', field=name or '--set')
        try:
            value = yaml.load(raw, Loader=_ParamsLoader)
        except (yaml.YAMLError, ValueError, RecursionError, KeyError, TypeError, OverflowError) as exc:
            raise DiagnosticError('invalid_override', f'Invalid YAML for --set {name}: {exc}', field=name) from exc
        for key in reversed(keys):
            value = {key: value}
        result = merge_metadata(result, value)
    return result


def yaml_mapping(text, owner, *, line_offset=0):
    try:
        value = yaml.load(text, Loader=_ParamsLoader)
        if value is None and yaml.compose(text, Loader=_ParamsLoader) is None:
            return {}
    except _AliasError as error:
        line, column = error.mark.line + (line_offset or 0) + 1, error.mark.column + 1
        location = 'block line' if line_offset is None else 'line'
        message = f'invalid YAML at {location} {line}, column {column}: {error}'
        raise DiagnosticError('invalid_template', message, path=owner, field=error.field,
                              line=line if line_offset is not None else None,
                              column=column if line_offset is not None else None,
                              hint='Use include for shared YAML or repeat the value directly.') from error
    except (yaml.YAMLError, ValueError, RecursionError, KeyError, TypeError, OverflowError) as error:
        raise ValueError(f'{owner}: invalid YAML: {error}') from error
    return metadata_mapping(value, f'{owner}: YAML parameters')


def parse_yaml_metadata(path, *, owner=None):
    label = str(path if owner is None else owner)
    with source_errors(label):
        try:
            text = path.read_text(encoding='utf-8-sig')
        except UnicodeDecodeError as error:
            raise ValueError('expected UTF-8 YAML') from error
        return yaml_mapping(text, label)


def _select_include(values, path, reference, owner):
    """Keep the selected subtree at its original path, including scalar leaves."""
    keys = path.split('.')
    if ':' in path or any(not key or key != key.strip() for key in keys):
        raise ValueError(f'{owner}: invalid include selector in {reference!r}; expected file.yml::key.subkey')
    value = values
    for key in keys:
        if not isinstance(value, dict) or key not in value:
            raise ValueError(f'{owner}: include selector {path!r} not found in {reference!r}')
        value = value[key]
    for key in reversed(keys):
        value = {key: value}
    return value


def _include_target(owner, reference):
    name, separator, selector = reference.partition('::')
    base = owner
    # A YAML filename before :: always denotes the existing file::key selector.
    if separator and not name.lower().endswith(('.yaml', '.yml')):
        if not all(part.isidentifier() for part in name.split('.')):
            raise ValueError(f'{owner}: invalid include package in {reference!r}')
        base = PackagePath(name)
        name, separator, selector = selector.partition('::')
    target = base.relative(name) if isinstance(base, PackagePath) else (base.parent / name).resolve()
    suffix = Path(name).suffix if isinstance(target, PackagePath) else target.suffix
    if suffix.lower() not in {'.yaml', '.yml'}:
        raise ValueError(f'{owner}: include requires a .yaml or .yml file: {reference}')
    return target, selector if separator else None


def resolve_metadata_includes(meta, owner, *, packages=None, chain=()):
    """Resolve local and package YAML before profile selection, retaining source identities."""
    if not isinstance(owner, PackagePath):
        owner = Path(owner).resolve()
    chain = (*chain, owner)
    paths = meta.get('include', [])
    sequence = isinstance(paths, list)
    merged = {}
    for index, reference in enumerate(paths if sequence else [paths]):
        field = f'include[{index}]' if sequence else 'include'
        with source_errors(str(owner), field=field):
            if not isinstance(reference, str) or not reference.strip():
                raise ValueError('include must be a YAML path or a list of nonempty YAML paths')
            target, selector = _include_target(owner, reference)
            if target in chain:
                raise ValueError('Circular YAML include: ' + ' -> '.join(map(str, (*chain, target))))
            source = target.resource(packages) if isinstance(target, PackagePath) else target
            if not source.is_file():
                raise ValueError(f'included YAML file does not exist: {target}')
            values = parse_yaml_metadata(source, owner=target)
            included = resolve_metadata_includes(values, target, packages=packages, chain=chain)
            if selector is not None:
                included = _select_include(included, selector, reference, owner)
            merged = merge_metadata(merged, included)
    local = {key: value for key, value in meta.items() if key != 'include'}
    return merge_metadata(merged, local)


def local_parameters(values, profile, path, *, div=False):
    """Apply only the selected local overlay. A child never schedules a build."""
    params = dict(values)
    params.pop('build', None)
    profiles = _settings_mapping(params.pop('profiles', {}), path, 'profiles')
    for key, overlay in profiles.items():
        _check_profile(overlay, path, key)
        for name in ('parser', 'renderer', 'layout', 'classes'):
            if name in overlay and (div or name != 'classes'):
                raise DiagnosticError('invalid_params' if div else 'invalid_profile',
                                      f'profiles.{key}: local profiles cannot change the parser or native Div attributes',
                                      path=path, field=f'profiles.{key}.{name}')
        if key == profile:
            params = merge_metadata(params, {k: v for k, v in overlay.items() if k != 'build'})
    return params
