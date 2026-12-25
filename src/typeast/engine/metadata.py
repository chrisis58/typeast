"""Convert and validate Pandoc metadata and resolve local YAML includes."""
from collections.abc import Mapping
from copy import deepcopy
from pathlib import Path
import re

import yaml

from .diagnostics import DiagnosticError


def to_meta(value):
    """Convert plain Python metadata into Pandoc metadata nodes."""
    if isinstance(value, Mapping):
        return {'t': 'MetaMap', 'c': {key: to_meta(item) for key, item in value.items()}}
    if isinstance(value, (list, tuple)):
        return {'t': 'MetaList', 'c': [to_meta(item) for item in value]}
    if isinstance(value, bool):
        return {'t': 'MetaBool', 'c': value}
    return {'t': 'MetaString', 'c': '' if value is None else str(value)}


def plain(value):
    if type(value) in (str, int, float):
        return str(value)
    if isinstance(value, list):
        return "".join(plain(item) for item in value)
    if not isinstance(value, Mapping) or "t" not in value:
        return ""
    kind = value["t"]
    content = value.get("c")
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


def from_meta(node):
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


def metadata_mapping(node, where, keys=None):
    if not isinstance(node, dict):
        raise ValueError(f"{where} must be a mapping")
    if keys is not None:
        unknown = node.keys() - keys
        if unknown:
            raise ValueError(f"{where}: unknown option {', '.join(sorted(unknown))}")
    return node


def metadata_list(node, where):
    if not isinstance(node, list):
        raise ValueError(f"{where} must be a list")
    return node


def metadata_bool(node, where):
    if not isinstance(node, bool):
        raise ValueError(f"{where} must be boolean")
    return node


def metadata_text(node, where, *, nonempty=False):
    if type(node) not in (str, int, float) or (nonempty and not str(node).strip()):
        label = "nonempty text" if nonempty else "text or a number"
        raise ValueError(f"{where} must be {label}")
    return str(node)


def merge_metadata(defaults, overrides, *, path=()):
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


class LegacyConfigurationError(ValueError):
    """Configuration uses an option that has been removed and needs migration."""


class LegacyBuildQueueError(LegacyConfigurationError):
    """A template still declares a processing queue at the top level."""


def build_metadata(params, where):
    for old, new in (('preprocess', 'pre-parse, build.post-parse or build.pre-render'), ('postprocess', 'post-render')):
        if old in params:
            raise LegacyBuildQueueError(f'{where}: move top-level {old} to build.{new}')
    build = metadata_mapping(params.get('build', {}), f'{where}: build')
    if 'preprocess' in build or 'postprocess' in build:
        raise LegacyBuildQueueError(f'{where}: use the named build lifecycle queues for processing steps')
    unknown = build.keys() - {'pre-parse', 'post-parse', 'pre-render', 'post-render', 'pre-publish', 'post-publish',
                              'pre-publish-append', 'output-subdir', 'output-filename', 'read-only'}
    if unknown:
        raise DiagnosticError('unknown_build_option', f'build: unknown option {", ".join(sorted(unknown))}',
                              path=where, field='build.' + sorted(unknown)[0], hint='Check the supported build keys.')
    return build


def expanded_profile(params):
    options = metadata_mapping(params.get('typeast', {}), 'typeast')
    info = metadata_mapping(options.get('expanded', {}), 'typeast.expanded', {'profile'})
    if 'profile' in info and (not isinstance(info['profile'], str) or not info['profile'].strip()):
        raise ValueError('typeast.expanded.profile must be a nonempty name')
    return info.get('profile')


def apply_profile(params, where, name=None, *, required=False):
    build_metadata(params, where)
    effective = {key: node for key, node in params.items() if key != 'profiles'}
    profiles = metadata_mapping(params.get('profiles', {}), f'{where}: profiles')
    for key, node in profiles.items():
        location = f'{where}: profiles.{key}'
        values = metadata_mapping(node, location)
        if {'profiles', 'include'} & values.keys():
            raise ValueError(f'{location}: profiles and include are not allowed inside a profile')
        build_metadata(values, location)
    if name in profiles:
        effective = merge_metadata(effective, profiles[name])
    elif required and name != expanded_profile(params):
        raise DiagnosticError('unknown_profile', f'unknown build profile {name!r}', path=where, field='profiles',
                              hint='Choose a configured profile: ' + (', '.join(sorted(profiles)) or 'omit --profile'))
    return effective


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
            raise ValueError('YAML aliases are not supported in renderer parameters')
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


def yaml_mapping(text, owner):
    try:
        value = yaml.load(text, Loader=_ParamsLoader)
        if value is None and yaml.compose(text, Loader=_ParamsLoader) is None:
            return {}
    except (yaml.YAMLError, ValueError, RecursionError, KeyError, TypeError, OverflowError) as error:
        raise ValueError(f'{owner}: invalid YAML: {error}') from error
    return metadata_mapping(value, f'{owner}: YAML parameters')


def parse_yaml_metadata(path):
    return yaml_mapping(path.read_text(encoding='utf-8-sig'), path)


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


def resolve_metadata_includes(meta, owner, *, chain=()):
    """Resolve relative includes before the entry or local profile is applied."""
    owner = Path(owner).resolve()
    chain = (*chain, owner)
    paths = meta.get('include', [])
    if isinstance(paths, str):
        paths = [paths]
    if not isinstance(paths, list) or any(not isinstance(p, str) or not p.strip() for p in paths):
        raise ValueError(f'{owner}: include must be a YAML path or a list of nonempty YAML paths')
    merged = {}
    for reference in paths:
        name, separator, selector = reference.partition('::')
        target = (owner.parent / name).resolve()
        if target.suffix.lower() not in {'.yaml', '.yml'}:
            raise ValueError(f'{owner}: include requires a .yaml or .yml file: {name}')
        if target in chain:
            raise ValueError('Circular YAML include: ' + ' -> '.join(map(str, (*chain, target))))
        if not target.is_file():
            raise ValueError(f'{owner}: included YAML file does not exist: {target}')
        included = resolve_metadata_includes(parse_yaml_metadata(target), target, chain=chain)
        if separator:
            included = _select_include(included, selector, reference, owner)
        merged = merge_metadata(merged, included)
    local = {key: value for key, value in meta.items() if key != 'include'}
    return merge_metadata(merged, local)


def local_parameters(values, profile, path):
    """Apply only the selected local overlay. A child never schedules a build."""
    params = dict(values)
    params.pop('build', None)
    profiles = metadata_mapping(params.pop('profiles', {}), f'{path}: profiles')
    for key, overlay in profiles.items():
        where = f'{path}: profiles.{key}'
        metadata_mapping(overlay, where)
        if overlay.keys() & {'profiles', 'include', 'renderer', 'parser'}:
            raise ValueError(f'{where}: local profiles cannot change profiles, include, renderer or parser')
        if key == profile:
            params = merge_metadata(params, {k: v for k, v in overlay.items() if k != 'build'})
    return params
