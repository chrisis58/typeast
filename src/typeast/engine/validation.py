"""Validate the Pandoc structures Typeast consumes, leaving document semantics to Pandoc."""
from .diagnostics import DiagnosticError
from .parameters import CONTROL_FIELDS


_BLOCKS = frozenset('Plain Para LineBlock CodeBlock RawBlock BlockQuote OrderedList BulletList '
                    'DefinitionList Header HorizontalRule Table Figure Div'.split())
_INLINE_GROUPS = frozenset('Emph Underline Strong Strikeout Superscript Subscript SmallCaps'.split())


def _invalid(field, expected):
    raise DiagnosticError('invalid_ast', f'{field}: expected {expected}', field=field,
                          hint='Check the extension output at this field against the Pandoc JSON structure.')


def _items(value, field, size=None):
    if not isinstance(value, list) or (size is not None and len(value) != size):
        _invalid(field, 'a list' if size is None else f'a list of length {size}')
    return value


def _attr(value, field):
    identifier, classes, pairs = _items(value, field, 3)
    if not isinstance(identifier, str) or not all(isinstance(c, str) for c in _items(classes, field + '[1]')):
        _invalid(field, 'a Pandoc attribute triple')
    for i, pair in enumerate(_items(pairs, field + '[2]')):
        key = f'{field}[2][{i}]'
        if not all(isinstance(s, str) for s in _items(pair, key, 2)):
            _invalid(key, 'a pair of strings')


def _inlines(items, field):
    for i, node in enumerate(_items(items, field)):
        if not isinstance(node, dict) or not isinstance(node.get('t'), str) or not node['t']:
            _invalid(f'{field}[{i}]', 'a Pandoc inline')
        kind, content = node['t'], node.get('c')
        if kind == 'Str':
            if not isinstance(content, str):
                _invalid(f'{field}[{i}].c', 'text')
            continue
        if kind in ('Space', 'SoftBreak', 'LineBreak'):
            continue
        if kind in ('Link', 'Image', 'Span'):
            key = f'{field}[{i}].c'
            _items(content, key, 2 if kind == 'Span' else 3)
            _attr(content[0], key + '[0]')
            _inlines(content[1], key + '[1]')
            if kind != 'Span' and not all(isinstance(v, str) for v in _items(content[2], key + '[2]', 2)):
                _invalid(key + '[2]', 'a link target and title')
        elif kind in _INLINE_GROUPS:
            _inlines(content, f'{field}[{i}].c')
        elif kind in ('Cite', 'Quoted'):
            key = f'{field}[{i}].c'
            _inlines(_items(content, key, 2)[1], key + '[1]')
        elif kind == 'Note':
            validate_blocks(content, f'{field}[{i}].c')
        elif kind in ('Code', 'RawInline', 'Math'):
            key = f'{field}[{i}].c'
            first, text = _items(content, key, 2)
            if kind == 'Code':
                _attr(first, key + '[0]')
            if not isinstance(text, str):
                _invalid(key + '[1]', 'text')
        else:
            _invalid(f'{field}[{i}].t', 'a Pandoc inline tag')


def _rows(rows, field):
    # Validate the block lists in cells, leaving spans and alignment to Pandoc.
    for i, row in enumerate(_items(rows, field)):
        key = f'{field}[{i}]'
        _, cells = _items(row, key, 2)
        for j, cell in enumerate(_items(cells, key + '[1]')):
            cell_key = f'{key}[1][{j}]'
            validate_blocks(_items(cell, cell_key, 5)[4], cell_key + '[4]')


def _table(content, key):
    for i in (3, 5):
        _, rows = _items(content[i], f'{key}[{i}]', 2)
        _rows(rows, f'{key}[{i}][1]')
    for i, body in enumerate(_items(content[4], key + '[4]')):
        body_key = f'{key}[4][{i}]'
        _, _, head, rows = _items(body, body_key, 4)
        _rows(head, body_key + '[2]')
        _rows(rows, body_key + '[3]')


def validate_blocks(blocks, field='blocks'):
    for index, block in enumerate(_items(blocks, field)):
        key = f'{field}[{index}]'
        if not isinstance(block, dict):
            _invalid(key, 'a Pandoc block')
        kind = block.get('t')
        if not isinstance(kind, str) or kind not in _BLOCKS:
            _invalid(key + '.t', 'a Pandoc block tag')
        key += '.c'
        if kind == 'HorizontalRule':
            continue
        content = _items(block.get('c'), key)
        if kind in ('Para', 'Plain'):
            _inlines(content, key)
        elif kind in ('Div', 'CodeBlock', 'RawBlock'):
            first, body = _items(content, key, 2)
            if kind != 'RawBlock':
                _attr(first, key + '[0]')
            if kind == 'Div':
                validate_blocks(body, key + '[1]')
            elif not isinstance(body, str):
                _invalid(key + '[1]', 'text')
        elif kind == 'Header':
            level, attrs, title = _items(content, key, 3)
            if type(level) is not int:
                _invalid(key + '[0]', 'a heading level')
            _attr(attrs, key + '[1]')
            _inlines(title, key + '[2]')
        elif kind == 'BlockQuote':
            validate_blocks(content, key)
        elif kind in ('OrderedList', 'BulletList', 'LineBlock'):
            if kind == 'OrderedList':
                content = _items(content, key, 2)[1]
                key += '[1]'
            check = _inlines if kind == 'LineBlock' else validate_blocks
            for i, item in enumerate(_items(content, key)):
                check(item, f'{key}[{i}]')
        elif kind == 'DefinitionList':
            for i, item in enumerate(content):
                term, definitions = _items(item, f'{key}[{i}]', 2)
                _inlines(term, f'{key}[{i}][0]')
                for j, definition in enumerate(_items(definitions, f'{key}[{i}][1]')):
                    validate_blocks(definition, f'{key}[{i}][1][{j}]')
        elif kind in ('Figure', 'Table'):
            _items(content, key, 3 if kind == 'Figure' else 6)
            _attr(content[0], key + '[0]')
            short, long = _items(content[1], key + '[1]', 2)
            if short is not None:
                _inlines(short, key + '[1][0]')
            validate_blocks(long, key + '[1][1]')
            if kind == 'Figure':
                validate_blocks(content[2], key + '[2]')
            else:
                _table(content, key)
    return blocks


def _meta(node, field):
    if not isinstance(node, dict) or 'c' not in node:
        _invalid(field, 'a Pandoc metadata node')
    kind, content = node.get('t'), node['c']
    if kind == 'MetaMap' and isinstance(content, dict):
        for name, child in content.items():
            if not isinstance(name, str):
                _invalid(field, 'string metadata keys')
            _meta(child, f'{field}.{name}')
    elif kind == 'MetaList':
        for i, child in enumerate(_items(content, field)):
            _meta(child, f'{field}[{i}]')
    elif kind == 'MetaInlines':
        _inlines(content, field + '.c')
    elif kind == 'MetaBlocks':
        validate_blocks(content, field + '.c')
    elif not ((kind == 'MetaString' and isinstance(content, str)) or
              (kind == 'MetaBool' and isinstance(content, bool))):
        _invalid(field, 'a Pandoc metadata node with the matching value type')


def validate_document(tree, *, native=False):
    """Parsers return tagged Pandoc metadata. AST hooks edit Python fields."""
    if not isinstance(tree, dict):
        _invalid('ast', 'a Pandoc JSON document')
    version = tree.get('pandoc-api-version')
    if (not isinstance(version, list) or len(version) < 2
            or any(type(n) is not int or n < 0 for n in version)):
        _invalid('pandoc-api-version', 'a valid pandoc-api-version')
    meta = tree.get('meta')
    if not isinstance(meta, dict) or not all(isinstance(k, str) for k in meta):
        _invalid('meta', 'a mapping with string keys')
    if native:
        validate_native_meta(meta)
    validate_blocks(tree.get('blocks'))


def validate_native_meta(meta):
    for key, value in meta.items():
        if key in CONTROL_FIELDS:
            raise DiagnosticError('frozen_entry_config', f'Parser metadata cannot set {key!r}',
                                  field=f'meta.{key}', hint='Set Typeast options on the source template.')
        _meta(value, f'meta.{key}')


_INLINES = _INLINE_GROUPS | frozenset('Str Space SoftBreak LineBreak Link Image Span Cite Quoted Note Code RawInline Math'.split())


CONTENT_TYPES = _BLOCKS | _INLINES


def is_content(node):
    return node.get('t') in CONTENT_TYPES


def validate_replacement(kind, values):
    if kind in _BLOCKS:
        validate_blocks(values)
    else:
        _inlines(values, 'inlines')
