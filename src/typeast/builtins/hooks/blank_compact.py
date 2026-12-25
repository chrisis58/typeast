"""Blank compaction for parsed Pandoc Markdown."""
import re
import unicodedata

from typeast.engine import edit_bindings, post_parse


BOUNDARY = '\x00'
FORMULA = '\ufffc'
ASCII_SPACE = re.compile(r' +')


def removable_neighbour(character):
    if unicodedata.name(character, '').startswith(('CJK UNIFIED IDEOGRAPH-', 'CJK COMPATIBILITY IDEOGRAPH-')):
        return True
    return (('\u3000' <= character <= '\u303f' or '\uff00' <= character <= '\uff60')
            and unicodedata.category(character).startswith('P'))


def removable_spaces(text):
    """Return positions of ordinary spaces adjacent to a Han character or Chinese punctuation."""
    for gap in ASCII_SPACE.finditer(text):
        start, end = gap.span()
        if 0 < start and end < len(text):
            left, right = text[start - 1], text[end]
            if BOUNDARY not in (left, right) and (removable_neighbour(left) or removable_neighbour(right)):
                yield from range(start, end)


FORMATTED = {'Emph', 'Underline', 'Strong', 'Strikeout', 'Superscript', 'Subscript', 'SmallCaps'}


def inline_tokens(inlines, images):
    for node in inlines:
        kind = node['t']
        if kind == 'Str':
            yield node['c'], node, inlines
        elif kind == 'Space':
            yield ' ', node, inlines
        elif kind in FORMATTED:
            yield from inline_tokens(node['c'], images)
        elif kind == 'Span' and 'native-math' not in node['c'][0][1]:
            yield from inline_tokens(node['c'][1], images)
        elif kind == 'Quoted':
            yield FORMULA, None, None
            yield from inline_tokens(node['c'][1], images)
            yield FORMULA, None, None
        elif kind == 'Image':
            if images:
                normalize_inlines(node['c'][1], images=True)
            yield BOUNDARY, None, None
        elif kind == 'Link':
            yield from inline_tokens(node['c'][1], images)
        elif kind in {'Math', 'Cite', 'Note'} or (kind == 'Span' and 'native-math' in node['c'][0][1]):
            yield FORMULA, None, None
        else:
            yield BOUNDARY, None, None


def normalize_inlines(inlines, *, images=False):
    tokens = list(inline_tokens(inlines, images))
    text = ''.join(value for value, _, _ in tokens)
    removed = set(removable_spaces(text))
    if not removed:
        return
    offset = 0
    empty = set()
    owners = {}
    for value, node, owner in tokens:
        retained = ''.join(char for index, char in enumerate(value, offset) if index not in removed)
        offset += len(value)
        if node is None or retained == value:
            continue
        if retained:
            node['c'] = retained
        else:
            empty.add(id(node))
            owners[id(owner)] = owner
    for owner in owners.values():
        owner[:] = [node for node in owner if id(node) not in empty]


def compact_keywords(params):
    keywords = params.get('keywords')
    if isinstance(keywords, list):
        for i, text in enumerate(keywords):
            if isinstance(text, str):
                removed = set(removable_spaces(text))
                keywords[i] = ''.join(char for index, char in enumerate(text) if index not in removed)


def compact_blocks(value):
    if isinstance(value, list):
        for child in value:
            compact_blocks(child)
    elif isinstance(value, dict):
        kind = value.get('t')
        content = value.get('c')
        if kind in {'Plain', 'Para'}:
            normalize_inlines(content, images=True)
        elif kind == 'Header':
            normalize_inlines(content[2], images=True)
        elif kind == 'LineBlock':
            for line in content:
                normalize_inlines(line, images=True)
        elif kind in {'Figure', 'Table'}:
            short_caption, _ = content[1]
            if short_caption is not None:
                normalize_inlines(short_caption, images=True)
            compact_blocks(content)
        elif kind == 'DefinitionList':
            for term, definitions in content:
                normalize_inlines(term, images=True)
                compact_blocks(definitions)
        else:
            compact_blocks(content)


@post_parse('blank-compact', docs='typeast::docs/blank-compact.md')
def blank_compact(ctx):
    """Remove ordinary spaces beside Chinese text and punctuation."""
    compact_blocks(ctx.ast["blocks"])
    compact_keywords(ctx.ast["meta"])
    with edit_bindings(ctx) as bindings:
        for _, params, _ in bindings:
            if params is not ctx.ast["meta"]:
                compact_keywords(params)
