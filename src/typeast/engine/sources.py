"""Lexical source boundaries carried by ordinary Pandoc Divs, never by rendered code blocks."""
import os
from pathlib import Path
from typing import Any

from .diagnostics import DiagnosticError
from .metadata import local_parameters, metadata_mapping, yaml_mapping
from .plan import BuildPlan
from .providers import provided


def source_name(path, directory):
    try:
        return Path(os.path.relpath(path, directory)).as_posix()
    except ValueError:  # Windows paths on different drives
        return path.as_posix()


def classes(params, path):
    for key in ('renderer', 'layout', 'render-disable-section'):
        if key in params:
            raise DiagnosticError('invalid_template', f'Unsupported field {key!r}. Use classes and selector rules.',
                                  path=path, field=key)
    names = params.get('classes', [])
    if not isinstance(names, list) or any(not isinstance(n, str) or not n or len(n.split()) != 1 or
                                          n != n.strip() for n in names):
        raise DiagnosticError('invalid_classes', 'classes must be a list of individual class names',
                              field='classes', path=path, hint='Use a list such as classes: [chapter].')
    return list(dict.fromkeys(names))


class ParsedTree(dict[str, Any]):
    """The data handed to RENDER. A live scope index is an optional optimization."""

    def __init__(self, tree: dict, *, path: Path, source_path: Path, parser: str | None,
                 native_meta: dict | None, plan: BuildPlan) -> None:
        super().__init__(tree)
        self.path = self.entry = path
        self.source_path = source_path
        self._plan = plan
        self._parser = parser
        self.native_meta = native_meta

    @property
    def plan(self) -> BuildPlan:
        return self._plan

    @property
    def profile(self) -> str | None:
        return self._plan.profile

    @property
    def parser(self) -> str | None:
        return self._parser


class LocalDiv(dict):
    """Keep typed options outside the JSON tree after consuming a parameter block."""


class SourceDiv(dict):
    """A JSON-transparent Div. Repeated insertions each get their own path and metadata."""

    def __init__(self, path: Path, params: dict, attr: list, blocks: list) -> None:
        super().__init__(t='Div', c=[attr, blocks])
        self.source_path = path
        self.params = params


def source_div(template, blocks, *, identifier=''):
    params = template.params.copy()
    path = take_source(params, template.path)
    return SourceDiv(path, params, [identifier, classes(params, path), []], blocks)


def with_source(values, source):
    options = metadata_mapping(values.get('typeast', {}), 'typeast')
    return {**values, 'typeast': {**options, 'context': {'source': source}}}


def take_source(params, parent):
    field = 'typeast'
    try:
        options = metadata_mapping(params.pop('typeast', {}), field).copy()
        field = 'typeast.context'
        context = metadata_mapping(options.pop('context', {}), field, {'source'})
    except ValueError as error:
        raise DiagnosticError('invalid_source', str(error), path=parent, field=field) from error
    if options:
        params['typeast'] = options
    if 'source' not in context:
        return parent
    value = context['source']
    if not isinstance(value, str) or not value.strip():
        raise DiagnosticError('invalid_source', 'typeast.context.source must be a nonempty path',
                              path=parent, field='typeast.context.source')
    if '\0' in value:
        raise DiagnosticError('invalid_source', 'typeast.context.source cannot contain a null character',
                              path=parent, field='typeast.context.source')
    try:
        return (parent.parent / value).resolve()
    except (ValueError, OSError, RuntimeError) as error:
        raise DiagnosticError('invalid_source', f'Cannot resolve typeast.context.source: {error}',
                              path=parent, field='typeast.context.source') from error


def has_parameters(body):
    return bool(body and body[0]['t'] == 'CodeBlock' and 'typeast-params' in body[0]['c'][0][1])


def div_parameters(block, path, profile, *, read_fence=True):
    """Read authored Div options without changing the joint reader's input."""
    (_, _, attrs), body = block['c']
    fields = dict(attrs)
    fence = read_fence and has_parameters(body)
    try:
        if len(fields) != len(attrs):
            raise ValueError('duplicate Div attributes')
        if fence:
            # Pandoc does not supply the line where this block starts.
            values = yaml_mapping(body[0]['c'][1], 'typeast-params', line_offset=None)
            duplicate = fields.keys() & values.keys()
            if duplicate:
                raise ValueError(f'duplicate parameter {sorted(duplicate)[0]!r}')
            fields.update(values)
        if 'classes' in fields:
            raise ValueError('Set classes on the Div, outside its parameter block')
        values = local_parameters(fields, profile, path, div=True)
        provided(values, path)
        classes(values, path)
        return values
    except DiagnosticError as error:
        if not fence:
            raise
        code = 'invalid_params' if error.code == 'invalid_template' else error.code
        raise DiagnosticError(code, f'typeast-params: {error.message}', path=path,
                              field=error.field or 'typeast-params', hint=error.hint) from error
    except ValueError as error:
        raise DiagnosticError('invalid_params', f'typeast-params: {error}',
                              path=path, field='typeast-params') from error
