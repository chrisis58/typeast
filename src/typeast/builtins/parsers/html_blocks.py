"""Normalize HTML tables and figures into native Pandoc blocks before dispatch."""
from copy import deepcopy
from html.parser import HTMLParser
import json
import re
from uuid import uuid4


_BLOCK_START = re.compile(r'^\s*<(table|figure)(?:\s|>)', re.IGNORECASE)
_BLOCK_TYPES = {'table': 'Table', 'figure': 'Figure'}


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


def normalize_html_blocks(tree, directory, pandoc, *, resource_target=None):
    """Read HTML tables and figures while retaining Markdown inline semantics.

    The Markdown reader resolves citations, math and cross-file definitions
    first. Its HTML tags may occupy many RawBlocks. Convert each complete element
    through Pandoc's HTML reader, protecting nodes HTML cannot round-trip.
    Code examples and unrelated raw HTML are left alone.
    """
    def raw_html(node):
        return (isinstance(node, dict) and node.get('t') == 'RawBlock'
                and node['c'][0] == 'html')

    def convert(blocks, tag):
        saved = {}
        prefix = 'typeast-inline-' + uuid4().hex + '-'

        def protect(value):
            if isinstance(value, list):
                return [protect(item) for item in value]
            if not isinstance(value, dict):
                return value
            kind = value.get('t')
            if (kind in {'Cite', 'Math', 'Note', 'Link', 'Image'}
                    or (kind == 'RawInline' and value['c'][0] != 'html')):
                key = prefix + str(len(saved))
                saved[key] = deepcopy(value)
                return {'t': 'Span', 'c': [[key, [], []], [{'t': 'Str', 'c': key}]]}
            return {key: protect(item) for key, item in value.items()}

        fragment = {'pandoc-api-version': tree['pandoc-api-version'],
                    'meta': {}, 'blocks': protect(blocks)}
        html = pandoc(['-f', 'json', '-t', 'html', '--wrap=none'], directory,
                      json.dumps(fragment).encode())
        parsed = json.loads(pandoc(['-f', 'html', '-t', 'json'], directory, html))
        kind = _BLOCK_TYPES[tag]
        if not any(block['t'] == kind for block in parsed['blocks']):
            raise ValueError(f'HTML {tag} could not be converted to a Pandoc {kind}')

        restored = set()

        def restore(value):
            if isinstance(value, list):
                return [restore(item) for item in value]
            if not isinstance(value, dict):
                return value
            if resource_target and value.get('t') in {'Link', 'Image'}:
                # These nodes came from raw HTML, not the Markdown reader, so
                # the assembly reader has not rebased their resource paths.
                value['c'][2][0] = resource_target(value['c'][2][0])
            if value.get('t') == 'Span' and value['c'][0][0] in saved:
                key = value['c'][0][0]
                restored.add(key)
                return saved[key]
            return {key: restore(item) for key, item in value.items()}

        result = restore(parsed['blocks'])
        if restored != saved.keys():
            raise ValueError(f'HTML {tag} conversion lost inline content; check the element markup')
        return result

    def walk(value):
        if isinstance(value, dict):
            return {key: walk(item) for key, item in value.items()}
        if not isinstance(value, list):
            return value
        result = []
        index = 0
        while index < len(value):
            item = value[index]
            start = _BLOCK_START.match(item['c'][1]) if raw_html(item) else None
            if start:
                tag = start[1].lower()
                depth = TagDepth(tag)
                blocks = []
                while index < len(value):
                    block = value[index]
                    blocks.append(block)
                    index += 1
                    if raw_html(block):
                        depth.feed(block['c'][1])
                    if depth.depth == 0:
                        break
                if depth.depth != 0:
                    raise ValueError(f'HTML {tag} must have matching <{tag}> and </{tag}> tags')
                result.extend(convert(blocks, tag))
            else:
                result.append(walk(item))
                index += 1
        return result

    tree['blocks'] = walk(tree['blocks'])
    return tree
