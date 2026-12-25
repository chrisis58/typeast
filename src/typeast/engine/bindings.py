"""Explicit Div bindings shared by authored Markdown and expanded templates."""
from copy import deepcopy
from dataclasses import dataclass
import os
from pathlib import Path

import yaml

from .diagnostics import DiagnosticError
from .providers import provided
from .sections import SectionNode
from .metadata import local_parameters, metadata_list, metadata_mapping, yaml_mapping


def binding_name(renderers, attr, path):
    names = [value for key, value in attr[2] if key == "renderer"]
    if not names:
        return None
    name = names[0]
    if len(names) != 1 or name not in renderers:
        raise DiagnosticError("unknown_renderer", f"Unknown or ambiguous Div renderer: {names!r}",
                              field="renderer", path=path, hint="Choose one registered renderer.")
    return name


def renderer_params(params):
    return deepcopy({k: v for k, v in params.items()
                     if k not in {'provide', 'docx', 'build', 'profiles', 'layout', 'render-disable-section'}})


def source_name(path, directory):
    try:
        return Path(os.path.relpath(path, directory)).as_posix()
    except ValueError:  # Windows paths on different drives
        return path.as_posix()


def with_source(values, source, providers=()):
    result = dict(values)
    options = metadata_mapping(values.get('typeast', {}), 'typeast')
    context = metadata_mapping(options.get('context', {}), 'typeast.context')
    context = {**context, 'source': source}
    if providers:
        context['providers'] = list(providers)
    result['typeast'] = {**options, 'context': context}
    return result


def take_source(params, parent):
    return _take_context(params, parent, binding=False)[0]


def _take_context(params, parent, *, binding):
    """Resolve provenance relative to the enclosing source without loading it."""
    options = metadata_mapping(params.pop('typeast', {}), 'typeast').copy()
    keys = {'source', 'providers'} if binding else {'source'}
    context = metadata_mapping(options.pop('context', {}), 'typeast.context', keys)
    layers = metadata_list(context.get('providers', []), 'typeast.context.providers')
    providers = tuple(provided({'provide': layer}, f'{parent}: typeast.context.providers[{i}]')
                      for i, layer in enumerate(layers))
    if options:
        params['typeast'] = options
    if 'source' not in context:
        return parent, providers
    value = context['source']
    if not isinstance(value, str) or not value.strip():
        raise DiagnosticError('invalid_renderer_params', 'typeast.context.source must be a nonempty path',
                              path=parent, field='typeast.context.source')
    return (parent.parent / value).resolve(), providers


class _ParamsDumper(yaml.SafeDumper):
    def ignore_aliases(self, data):
        # A hook can assign the same list or mapping to multiple keys.
        return True


def dump_params(values):
    return yaml.dump(values, Dumper=_ParamsDumper, allow_unicode=True, sort_keys=False,
                     width=10000).rstrip('\n')


def parameter_block(values):
    return {'t': 'CodeBlock', 'c': [['', ['yaml', 'typeast-params'], []], dump_params(values)]}


def has_parameters(body):
    return bool(body and body[0]['t'] == 'CodeBlock' and 'typeast-params' in body[0]['c'][0][1])


def owns_section(declaration, params, path):
    """Only the current binding may opt out of its renderer's isolation."""
    disabled = params.get('render-disable-section', False)
    if isinstance(disabled, str) and disabled in ('true', 'false'):
        disabled = disabled == 'true'
    if not isinstance(disabled, bool):
        raise DiagnosticError('invalid_renderer_params', 'render-disable-section must be true or false',
                              field='render-disable-section', path=path)
    return bool(declaration and declaration.section and not disabled)


class BindingPlan(dict):
    """Index bound Divs by AST identity, retaining the entry even for a standalone leaf."""

    def __init__(self, root):
        super().__init__()
        self.root = root


@dataclass
class Binding:
    """An invocation in the parsed AST. The source Div remains serializable."""
    name: str
    path: Path
    params: dict
    blocks: list
    block: dict
    scopes: tuple
    outer: bool
    providers: tuple
    node: SectionNode
    page_break: str

    @property
    def identifier(self):
        return self.block['c'][0][0]


def _store_parameters(block, params):
    """Keep simple attributes on the Div and all other values in its YAML block."""
    (_, _, attrs), body = block['c']
    values = dict(params)
    kept = []
    binding_key = 'renderer' if any(k == 'renderer' for k, _ in attrs) else 'layout'
    for key, value in attrs:
        if key == binding_key:
            kept.append([key, value])
        elif isinstance(values.get(key), str):
            kept.append([key, values.pop(key)])
    attrs[:] = kept
    # Preserve the boundary if a second example block would become first.
    present = int(has_parameters(body))
    if values or has_parameters(body[present:present + 1]):
        body[:present] = [parameter_block(values)]
    else:
        del body[:present]


def arguments(block, parent, profile, *, relocate_to=None, inherited=(), kind="renderer"):
    (_, _, attrs), body = block['c']
    params = {k: v for k, v in attrs if k != kind}
    try:
        if len(params) != len(attrs) - 1:
            raise ValueError('duplicate Div attributes')
        if has_parameters(body):
            values = yaml_mapping(body[0]['c'][1], 'typeast-params')
            duplicates = values.keys() & (params.keys() | {kind, 'renderer'})
            if duplicates:
                raise ValueError(f'duplicate parameter {sorted(duplicates)[0]!r}')
            params.update(values)
        # Freeze selected values exactly once, before hooks edit the document.
        resolve = 'profiles' in params or 'build' in params
        if resolve:
            params = local_parameters(params, profile, parent)
        provided(params, parent)
        path, providers = _take_context(params, parent, binding=True)
        providers = inherited + providers
        if relocate_to is not None or resolve:
            saved = params
            if relocate_to is not None or path != parent or providers:
                saved = with_source(params, source_name(path, relocate_to or parent.parent), providers)
            _store_parameters(block, saved)
        return path, params, (body[1:] if has_parameters(body) else body), providers
    except ValueError as error:
        raise DiagnosticError(f'invalid_{kind}_params', f'typeast-params: {error}',
                              path=parent, field='typeast-params',
                              hint='Use a YAML mapping with unique keys distinct from Div attributes.') from error


def _same(left, right):
    """Python equality alone would discard YAML edits such as 1 -> true."""
    if type(left) is not type(right):
        return False
    if isinstance(left, dict):
        return left.keys() == right.keys() and all(_same(v, right[k]) for k, v in left.items())
    if isinstance(left, list):
        return len(left) == len(right) and all(_same(a, b) for a, b in zip(left, right))
    return left == right


def sync_edits(binding, before, original):
    """Reflect edits to a hook's parameter/body view back into its source Div."""
    (_, _, attrs), body = binding.block['c']
    if not _same(before, binding.params):
        values = yaml_mapping(body[0]['c'][1], 'typeast-params') if has_parameters(body) else {}
        values.update((key, val) for key, val in attrs if key != 'renderer')
        context = values.get('typeast', {}).get('context')
        for key in before.keys() | binding.params.keys():
            if key in before and key in binding.params and _same(before[key], binding.params[key]):
                continue
            if key in binding.params:
                values[key] = binding.params[key]
            else:
                values.pop(key, None)
        if context is not None:
            values['typeast'] = {**values.get('typeast', {}), 'context': context}
        _store_parameters(binding.block, values)
    if original is not None and original != [id(item) for item in binding.blocks]:
        body[int(has_parameters(body)):] = binding.blocks


def hook_views(renderer, tree, bindings):
    """Keep the complete AST available while presenting top-level callback views."""
    outer = [binding for binding in bindings if binding.outer]
    if not outer:
        return ((renderer, tree['meta'], tree['blocks']),), []
    edits = [(b, deepcopy(b.params), [id(x) for x in b.blocks] if has_parameters(b.block['c'][1]) else None)
             for b in outer]
    return tuple((b.name, b.params, b.blocks) for b in outer), edits


def is_expanded(params):
    options = params.get('typeast')
    return isinstance(options, dict) and 'expanded' in options
