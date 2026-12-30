"""Normalize HTML tables and figures into native Pandoc blocks before dispatch."""
from copy import deepcopy
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from uuid import uuid4

from typeast import DiagnosticError


_BLOCK_START = re.compile(r'^\s*<(table|figure)(?:\s|>)', re.IGNORECASE)
_BLOCK_TYPES = {'table': 'Table', 'figure': 'Figure'}
# The HTML reader assigns heading IDs and resolves base URLs and HTML notes
# across the whole input. Keep those fragments in separate Pandoc documents.
_DOCUMENT_HTML = re.compile(
    r'<(?:h[1-6]|base)\b|\b(?:epub:type|role)\s*=\s*["\']?(?:doc-)?(?:footnote|endnote|noteref)', re.I,
)


class TagDepth(HTMLParser):
    def __init__(self, name):
        super().__init__(convert_charrefs=False)
        self.name = name
        self.depth = 0

    def handle_starttag(self, tag, attrs):
        if tag == self.name:
            self.depth += 1

    def handle_endtag(self, tag):
        if tag == self.name:
            self.depth -= 1


def normalize_col_tags(text):
    """Work around Markdown-in-HTML treating a void <col> as unclosed HTML.

    Only HTML table tags are changed. Mask Markdown code before scanning so
    examples and literal inline code retain their exact source spelling.
    """
    if not re.search(r'<col\b', text, re.I):
        return text
    lines = text.splitlines(keepends=True)
    masked = []
    fence = None
    for line in lines:
        marker = re.match(r' {0,3}(`{3,}|~{3,})(.*)', line)
        in_code = fence is not None
        if marker:
            run, rest = marker.groups()
            if fence is None:
                fence = run
                in_code = True
            elif run[0] == fence[0] and len(run) >= len(fence) and not rest.strip():
                fence = None
        masked.append(re.sub(r'[^\r\n]', ' ', line) if in_code else line)
    masked = ''.join(masked)
    masked = re.sub(r'(`+)(?!`)([\s\S]*?)(?<!`)\1(?!`)',
                    lambda m: re.sub(r'[^\r\n]', ' ', m[0]), masked)
    offsets = [0]
    offsets.extend(m.end() for m in re.finditer('\n', masked))
    edits = []

    class Columns(HTMLParser):
        def __init__(self):
            super().__init__(convert_charrefs=False)
            self.depth = 0

        def handle_starttag(self, tag, attrs):
            line, column = self.getpos()
            start = offsets[line - 1] + column
            prefix = masked[offsets[line - 1]:start]
            if tag == 'table':
                # Four-space-indented examples outside a table are code.
                if self.depth or not (len(prefix) >= 4 and not prefix.strip()):
                    self.depth += 1
            elif tag == 'col' and self.depth:
                end = start + len(self.get_starttag_text()) - 1
                edits.append(end)

        def handle_startendtag(self, tag, attrs):
            pass

        def handle_endtag(self, tag):
            if tag == 'table':
                self.depth = max(0, self.depth - 1)

    parser = Columns()
    parser.feed(masked)
    for end in reversed(edits):
        text = text[:end] + ' /' + text[end:]
    return text


class _Fragment:
    """A complete HTML element and its splice point in the Markdown AST."""

    def __init__(self, parent, start, stop, tag, source):
        self.parent = parent
        self.start = start
        self.stop = stop
        self.tag = tag
        self.source = source
        self.identifier = 'typeast-fragment-' + uuid4().hex
        self.saved = {}
        self.isolated = False
        self.blocks = self._protect(parent[start:stop])

    def _protect(self, value):
        # The Markdown reader has already resolved these, possibly across files.
        if isinstance(value, list):
            return [self._protect(item) for item in value]
        if not isinstance(value, dict):
            return value
        kind = value.get('t')
        if kind == 'Header' or (kind in {'RawBlock', 'RawInline'} and value['c'][0] == 'html'
                                and _DOCUMENT_HTML.search(value['c'][1])):
            self.isolated = True
        if (kind in {'Cite', 'Math', 'Note', 'Link', 'Image'}
                or (kind == 'RawInline' and value['c'][0] != 'html')):
            key = f'{self.identifier}-{len(self.saved)}'
            self.saved[key] = deepcopy(value)
            return {'t': 'Span', 'c': [[key, [], []], [{'t': 'Str', 'c': key}]]}
        return {key: self._protect(item) for key, item in value.items()}

    def wrapped(self):
        return {'t': 'Div', 'c': [[self.identifier, [], []], self.blocks]}

    def unwrap(self, block):
        match block:
            case {'t': 'Div', 'c': [[identifier, [], []], blocks]} if identifier == self.identifier:
                return blocks
        raise ValueError('HTML conversion changed a fragment boundary')

    def restore(self, blocks, markers=()):
        targets = []
        kind = _BLOCK_TYPES[self.tag]
        if not any(block['t'] == kind for block in blocks):
            raise ValueError(f'HTML {self.tag} could not be converted to a Pandoc {kind}')
        restored = set()

        def visit(value):
            if isinstance(value, list):
                return [visit(item) for item in value]
            if not isinstance(value, dict):
                return value
            if value.get('t') == 'Span':
                key = value['c'][0][0]
                if key in self.saved:
                    if key in restored:
                        raise ValueError(f'HTML {self.tag} conversion duplicated inline content')
                    restored.add(key)
                    return self.saved[key]
                if key in markers:
                    raise ValueError('HTML conversion moved inline content to another fragment')
            result = {key: visit(item) for key, item in value.items()}
            if result.get('t') in {'Link', 'Image'}:
                # Only raw HTML targets need rebasing. Restored Markdown nodes
                # already carry the defining file's resource context.
                targets.append(result['c'][2])
            return result

        result = visit(blocks)
        if restored != self.saved.keys():
            raise ValueError(f'HTML {self.tag} conversion lost inline content; check the element markup')
        return result, targets


def _raw_html(node):
    return isinstance(node, dict) and node.get('t') == 'RawBlock' and node['c'][0] == 'html'


def _fragments(value, source):
    """Find disjoint ranges without descending into an element being converted."""
    if isinstance(value, dict):
        for child in value.values():
            if isinstance(child, (dict, list)):
                yield from _fragments(child, source)
        return
    if not isinstance(value, list):
        return

    index = 0
    while index < len(value):
        item = value[index]
        start = _BLOCK_START.match(item['c'][1]) if _raw_html(item) else None
        if not start:
            if isinstance(item, (dict, list)):
                yield from _fragments(item, source)
            index += 1
            continue
        tag = start[1].lower()
        depth = TagDepth(tag)
        first = index
        while index < len(value):
            block = value[index]
            index += 1
            if _raw_html(block):
                depth.feed(block['c'][1])
            if depth.depth == 0:
                break
        if depth.depth != 0:
            raise DiagnosticError('invalid_template', f'HTML {tag} must have matching <{tag}> and </{tag}> tags',
                                  path=source)
        yield _Fragment(value, first, index, tag, source)


def _convert(fragments, round_trip):
    """Commit no AST edits or resource callbacks until all boundaries have survived."""
    batch = [part for part in fragments if not part.isolated]
    results = {}
    if len(batch) > 1:
        try:
            groups = round_trip([part.wrapped() for part in batch])
            markers = {key for part in batch for key in part.saved}
            results = {part: part.restore(part.unwrap(group), markers)
                       for part, group in zip(batch, groups, strict=True)}
        except DiagnosticError:
            raise
        except ValueError:
            # A warning or a damaged boundary may be specific to the combined
            # HTML document. Retry unwrapped to preserve per-element diagnostics.
            pass

    for part in fragments:
        if part in results:
            continue
        try:
            results[part] = part.restore(round_trip(part.blocks))
        except DiagnosticError:
            raise
        except ValueError as error:
            if part.source is None:
                raise
            raise DiagnosticError('invalid_template', str(error), path=part.source) from error
    return results


def normalize_html_blocks(tree, directory, pandoc, *, resource_target=None, sources=None):
    """Convert tables and figures together within one Markdown read."""
    if sources is None:
        fragments = list(_fragments(tree['blocks'], None))
    else:
        # Only the joint reader's top-level Divs are source boundaries.
        fragments = []
        for block in tree['blocks']:
            source = sources.get(block['c'][0][0]) if block['t'] == 'Div' else None
            fragments.extend(_fragments(block, source))
    if not fragments:
        return tree

    def round_trip(blocks):
        doc = {'pandoc-api-version': tree['pandoc-api-version'], 'meta': {}, 'blocks': blocks}
        work = Path.cwd()
        resources = f'--resource-path={directory}'
        html = pandoc(['-f', 'json', '-t', 'html', '--wrap=none', resources], work, json.dumps(doc).encode())
        return json.loads(pandoc(['-f', 'html', '-t', 'json', resources], work, html))['blocks']

    results = _convert(fragments, round_trip)
    if resource_target:
        for part in fragments:
            for target in results[part][1]:
                target[0] = resource_target(target[0])
    # Later replacements can grow or shrink without moving earlier offsets.
    for part in reversed(fragments):
        part.parent[part.start:part.stop] = results[part][0]
    return tree
