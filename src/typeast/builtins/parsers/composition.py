"""Discover Markdown references before reading their contents as one document."""
from dataclasses import dataclass
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit

from typeast.engine import Template, nodes
from typeast.engine.bindings import arguments
from typeast.engine.diagnostics import DiagnosticError
from typeast.engine.pipeline import read_markdown


COMPOSABLE_MARKDOWN = "composable-markdown"

# A deliberately narrow subset. All other syntax goes to Pandoc, which also
# reads and verifies every slot in the final joint document.
_MANIFEST_HEADING = re.compile(r' {0,3}#{1,6} +\w[\w .,:，。：–—-]*')
_MANIFEST_LINK = re.compile(
    r' {0,3}\[[\w .,:，。：–—-]*\]\(([\w./-]+\.md)\)'
    r'\{(?:\.compose(?: +#[\w-]+)?|#[\w-]+ +\.compose)\}[ \t]*'
)


def _target(target, source):
    url = urlsplit(target)
    path = Path(unquote(url.path))
    if (url.scheme or url.netloc or url.query or url.fragment or path.anchor
            or path.suffix.lower() != '.md'):
        raise DiagnosticError('invalid_template', f'Expected a relative .md path for .compose: {target}',
                              path=source)
    return path


def _manifest_paths(template):
    """Accept isolated composition links and simple ATX headings only."""
    targets = []
    separated = True
    for line in template.body.split('\n'):
        if not line.strip(' \t'):
            separated = True
            continue
        if not separated:
            return None
        separated = False
        match = _MANIFEST_LINK.fullmatch(line)
        if match:
            targets.append(match[1])
        elif not _MANIFEST_HEADING.fullmatch(line):
            return None
    return [_target(target, template.path) for target in targets]


def _directive(block):
    if block['t'] == 'Para' and len(block['c']) == 1 and block['c'][0]['t'] == 'Link':
        link = block['c'][0]['c']
        if 'compose' in link[0][1]:
            return link
    return None


def is_layout(block):
    if block['t'] != 'Div':
        return False
    keys = dict(block['c'][0][2])
    return 'layout' in keys and 'renderer' not in keys


def directives(blocks, source, *, providers=None, profile=None):
    """Only whole paragraphs in document flow can be replaced by blocks."""
    for block in blocks:
        link = _directive(block)
        if link:
            (_, classes, attrs), _, (target, _) = link
            if classes != ['compose'] or attrs:
                raise DiagnosticError('invalid_template', 'Expected {.compose} with an optional #id', path=source)
            yield block, _target(target, source), link, providers
        elif is_layout(block):
            # Graph discovery only needs paths. Resolve each lexical layout once
            # on the joint tree, before its child parsers run.
            layers = providers
            if layers is not None:
                _, values, _, inherited = arguments(block, source, profile, kind='layout')
                layers = (*layers, *inherited)
                if values.get('provide'):
                    layers = (*layers, values['provide'])
            yield from directives(block['c'][1], source, providers=layers, profile=profile)
        elif any('compose' in attr[1] for attr, _, _ in nodes(block, 'Link')):
            raise DiagnosticError('invalid_template', 'A .compose link must occupy its own paragraph '
                                  'at document level or inside a layout', path=source,
                                  hint='Separate [Title](file.md){.compose} from other blocks with blank lines.')


def references(template):
    """Return graph edges and, for an ordinary document, a reusable clean AST."""
    paths = _manifest_paths(template)
    if paths:
        return paths, None
    # An apparently unused note may be referenced in another file. The joint
    # reader checks warnings. Without edges, retry strictly only for diagnostics.
    tree, diagnostics = read_markdown(template.body, template.path.parent, fail_on_warnings=False)
    paths = [path for _, path, _, _ in directives(tree['blocks'], template.path)]
    return paths, None if paths or diagnostics else tree


@dataclass(frozen=True)
class Source:
    template: Template
    # Adjacency in document order. Parallel edges represent separate insertion slots.
    children: tuple["Source", ...]


class CompositionGraph:
    """A graph for one parser invocation, including dynamic manifest children."""

    def __init__(self, ctx):
        self.ctx = ctx
        self.files: dict[Path, Source] = {}
        # Insertion order preserves the full path for diagnostics.
        self.active: dict[Path, None] = {}

    def discover(self, children):
        return self._visit(self.ctx.template, children)

    def _visit(self, template, children):
        path = template.path
        self.active[path] = None
        try:
            return Source(template, tuple(self._resolve(path, child) for child in children))
        finally:
            del self.active[path]

    def _resolve(self, parent, child):
        generated = isinstance(child, Template)
        path = (parent.parent / (child.path if generated else child)).resolve()
        if path in self.active:
            raise DiagnosticError.template_cycle((*self.active, path))
        # Generated templates can have different bodies at the same virtual path.
        if not generated and path in self.files:
            return self.files[path]
        template = self.ctx.load_template(child, relative_to=parent)
        links = ()
        if template.parser == COMPOSABLE_MARKDOWN and '.compose' in template.body:
            try:
                links, _ = references(template)
            except DiagnosticError:
                raise
            except ValueError as error:
                raise DiagnosticError('invalid_template', str(error), path=path) from error
        node = self._visit(template, links)
        if not generated:
            self.files[path] = node
        return node
