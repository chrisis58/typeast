"""Resolve composition syntax and build a single document from Markdown sources."""
from dataclasses import dataclass, field
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from urllib.parse import unquote, urlsplit

from typeast.engine import (PANDOC_FORMAT, Template, nodes, pandoc, pandoc_executable,
                            parse_markdown, parser)
from typeast.engine.bindings import (arguments, binding_name, has_parameters, is_expanded, owns_section,
                                     parameter_block, renderer_params, source_name, take_source, with_source)
from typeast.engine.diagnostics import DiagnosticError
from typeast.engine.html_blocks import normalize_col_tags, normalize_html_blocks
from typeast.engine.html_images import normalize_html_images
from typeast.engine.providers import provided


def _directive(block):
    if block['t'] == 'Para' and len(block['c']) == 1 and block['c'][0]['t'] == 'Link':
        link = block['c'][0]['c']
        if 'compose' in link[0][1]:
            return link
    return None


def _layout(block):
    if block['t'] != 'Div':
        return False
    keys = dict(block['c'][0][2])
    return 'layout' in keys and 'renderer' not in keys


def _directives(blocks, source):
    """Only whole paragraphs in document flow can be replaced by blocks."""
    for block in blocks:
        link = _directive(block)
        if link:
            (_, classes, attrs), _, (target, _) = link
            if classes != ['compose'] or attrs:
                raise DiagnosticError('invalid_template', 'Expected {.compose} with an optional #id', path=source)
            url = urlsplit(target)
            path = Path(unquote(url.path))
            if (url.scheme or url.netloc or url.query or url.fragment or path.anchor
                    or path.suffix.lower() != '.md'):
                raise DiagnosticError('invalid_template', f'Expected a relative .md path for .compose: {target}',
                                      path=source)
            yield block, path, link
        elif _layout(block):
            yield from _directives(block['c'][1], source)
        elif any('compose' in attr[1] for attr, _, _ in nodes(block, 'Link')):
            raise DiagnosticError('invalid_template', 'A .compose link must occupy its own paragraph '
                                  'at document level or inside a layout', path=source,
                                  hint='Separate [Title](file.md){.compose} from other blocks with blank lines.')


def _references(template, tree):
    return [path for _, path, _ in _directives(tree['blocks'], template.path)]


@parser("markdown", summary="Parse Markdown and compose linked templates with Pandoc.",
        docs="typeast::docs/markdown.md")
def markdown(ctx):
    template = ctx.template
    tree = parse_markdown(template.body, template.path.parent)
    if '.compose' in template.body and not is_expanded(template.params):
        refs = _references(template, tree)
        if refs:
            return _Assembly(ctx).read(refs, include_entry=True)
    return tree


def assemble(ctx, children):
    """Use the joint reader with paths or generated Template objects from a plugin."""
    return _Assembly(ctx).read(children)


@dataclass
class _Part:
    template: Template
    children: list["_Part"] = field(default_factory=list)
    link_attr: list | None = None
    block: dict = field(default_factory=dict)


class _Assembly:
    def __init__(self, ctx):
        self.ctx = ctx
        self.base = ctx.template.path.parent
        self.parts = []
        self.slots = {}

    def _visit(self, template, refs, parents, *, include=True):
        part = _Part(template)
        if include:
            self.parts.append(part)
        chain = (*parents, template.path)
        for child in refs:
            path = (template.path.parent / (child.path if isinstance(child, Template) else child)).resolve()
            if path in chain:
                detail = " -> ".join(map(str, (*chain, path)))
                raise DiagnosticError("template_cycle", f"Circular template reference: {detail}", path=path,
                                      hint="Remove a circular template link or dynamic expansion.")
            leaf = self.ctx.load_template(child, relative_to=template.path)
            nested = []
            if leaf.parser == 'markdown' and '.compose' in leaf.body and not is_expanded(leaf.params):
                try:
                    nested = _references(leaf, parse_markdown(leaf.body, leaf.path.parent))
                except DiagnosticError:
                    raise
                except ValueError as error:
                    raise DiagnosticError('invalid_template', str(error), path=path) from error
            part.children.append(self._visit(leaf, nested, chain))
        return part

    def read(self, refs, *, include_entry=False):
        root = self.ctx.template
        entry = self._visit(root, refs, (), include=include_entry)
        self.ctx.report['sources'] = sum(not part.children for part in self.parts)
        sources, sections = {}, []
        for part in self.parts:
            leaf = part.template
            origin = leaf.path
            stem = "part-" + (re.sub(r"[^\w-]+", "-", origin.stem).strip("-") or "item")
            stem = leaf.identifier or stem
            identifier, suffix = stem, 1
            while identifier in sources:
                suffix += 1
                identifier = f"{stem}-{suffix}"
            sources[identifier] = origin
            renderer = f' renderer="{leaf.renderer}"'
            # A longer outer fence also encloses tables, figures and nested Divs.
            text = leaf.body if leaf.parser == 'markdown' else ''
            inner = re.findall(r"^[ \t]*(:{3,})", text, re.M)
            fence = ":" * max(3, 1 + max(map(len, inner), default=0))
            sections.append(f"{fence} {{#{identifier}{renderer}}}\n\n{text}\n\n{fence}")
        tree = (read_parts(sections, sources, self.base, self.ctx._reference_dirs)
                if sections else parse_markdown("", self.base))
        # Include independently parsed blocks in the same anchor and link pass.
        origins = {}
        for part, block in zip(self.parts, tree["blocks"], strict=True):
            part.block = block
            leaf = part.template
            if leaf.parser != 'markdown':
                block['c'][1] = self.ctx.parse(leaf)['blocks']
                nested_origins(block['c'][1], leaf.path, self.ctx.profile, origins)
            elif not is_expanded(leaf.params):
                # The joint read resolves references and notes across files. Match
                # original slots. The ID belongs to the declaring source until
                # repeated anchors and local links have been disambiguated.
                slots = _directives(block['c'][1], leaf.path)
                for (slot, path, link), child in zip(slots, part.children, strict=True):
                    if (leaf.path.parent / path).resolve() != child.template.path:
                        raise DiagnosticError('invalid_template', 'Composition changed during joint reading',
                                              path=leaf.path)
                    self.slots[id(slot)] = child
                    child.link_attr = link[0]
                    link[1] = []
        resolve_instance_ids(self.parts, origins)
        in_layout = 'layout' in root.params
        if include_entry:
            tree['blocks'] = self._insert(entry.block['c'][1], in_layout, self.base)
        else:
            tree['blocks'] = [block for child in entry.children
                              for block in self._bind(child, in_layout, self.base, ())]
        return tree

    def _insert(self, blocks, in_layout, base):
        result = []
        for block in blocks:
            child = self.slots.get(id(block))
            if child:
                result.extend(self._bind(child, in_layout, base, ()))
            else:
                if _layout(block):
                    block['c'][1] = self._insert(block['c'][1], True, base)
                result.append(block)
        return result

    def _bind(self, part, in_layout, base, providers):
        leaf = part.template
        block = part.block
        attr, body = block['c']
        values = dict(leaf.params)
        replay = is_expanded(values)
        if replay:
            values['typeast'] = dict(values['typeast'])
            values['typeast'].pop('expanded')
        origin = take_source(values, leaf.path)
        in_layout = in_layout or 'layout' in values
        if leaf.renderer == 'markdown':
            flow = self._has_document_flow(body, origin, in_layout)
            if part.children:
                self.ctx._check(leaf.renderer, leaf.params, leaf.path)
            # Keep layout scopes and child sections at document level.
            flatten = flow or bool(part.children)
            if (flatten or replay) and self._relocate_flow(body, leaf, origin, providers, base,
                                                          in_layout, plain_blocks=flatten):
                if 'layout' in values:
                    wrapper = self._layout_wrapper(values, origin, providers, base)
                    wrapper['c'][0][0] = attr[0]
                    wrapper['c'][1].extend(body)
                    return [wrapper]
                if attr[0]:
                    # Put the instance anchor at the start of a lifted flow.
                    if body and body[0]['t'] == 'Div' and not body[0]['c'][0][0]:
                        body[0]['c'][0][0] = attr[0]
                    else:
                        body.insert(0, {'t': 'Div', 'c': [[attr[0], [], []], []]})
                return body
        if part.children:
            body[:] = self._insert(body, in_layout, origin.parent)
        values = with_source(values, source_name(origin, base), providers)
        body.insert(0, parameter_block(values))
        return [block]

    def _has_document_flow(self, blocks, source, in_layout):
        """Keep layouts and standalone sections at document level through compose."""

        for block in blocks:
            if block['t'] != 'Div':
                continue
            attr, body = block['c']
            if any(k == 'layout' for k, _ in attr[2]):
                return True
            name = binding_name(self.ctx._renderers, attr, source)
            if name and in_layout:
                # Preserve plain Markdown around leaves as independent runs,
                # just as when the template is the entry.
                return True
            if name and (has_parameters(body) or self.ctx._renderers[name].section):
                child, params, _, _ = arguments(block, source, self.ctx.profile)
                if 'layout' in params or owns_section(self.ctx._renderers[name], params, child):
                    return True
        return False

    def _layout_wrapper(self, values, source, providers, base):
        params = renderer_params(values)
        if 'provide' in values:
            params['provide'] = values['provide']
        params = with_source(params, source_name(source, base), providers)
        return {'t': 'Div', 'c': [['', [], [['layout', values['layout']]]], [parameter_block(params)]]}

    def _relocate_flow(self, blocks, template, source, providers, base, in_layout, *, plain_blocks):
        """Lift document-level layouts out of transparent Markdown templates."""
        local = provided(template.params, template.path)
        layers = providers + ((local,) if local else ())
        if not plain_blocks and not (blocks and all(
                b['t'] == 'Div' and binding_name(self.ctx._renderers, b['c'][0], source) for b in blocks)):
            return False

        def relocate(items, inherited, scoped):
            result, pending = [], []

            def flush():
                if pending:
                    values = {k: v for k, v in template.params.items() if k not in ('layout', 'provide', 'typeast')}
                    values = with_source(values, source_name(source, base), inherited)
                    result.append({'t': 'Div', 'c': [['', [], [['renderer', 'markdown']]],
                                                      [parameter_block(values), *pending]]})
                    pending.clear()

            for block in items:
                child = self.slots.get(id(block))
                if child:
                    flush()
                    result.extend(self._bind(child, scoped, base, inherited))
                    continue
                if block['t'] != 'Div':
                    pending.append(block)
                    continue
                attr, body = block['c']
                if binding_name(self.ctx._renderers, attr, source):
                    kind = 'renderer'
                elif any(k == 'layout' for k, _ in attr[2]):
                    kind = 'layout'
                else:
                    pending.append(block)
                    continue
                flush()
                arguments(block, source, self.ctx.profile, kind=kind, inherited=inherited,
                          relocate_to=base)
                if kind == 'layout':
                    offset = int(has_parameters(body))
                    body[offset:] = relocate(body[offset:], (), True)
                result.append(block)
            flush()
            return result

        blocks[:] = relocate(blocks, () if 'layout' in template.params else layers, in_layout)
        return True


def attributes(value):
    """Visit Pandoc Attr triples, including inline, table and figure anchors."""
    if isinstance(value, list):
        if (len(value) == 3 and isinstance(value[0], str) and
                isinstance(value[1], list) and isinstance(value[2], list)):
            yield value
        else:
            for item in value:
                yield from attributes(item)
    elif isinstance(value, dict):
        yield from attributes(value.get("c"))


def nested_origins(blocks, source, profile, origins):
    # Independently parsed manifests can contain the very same leaf. Its source,
    # not the enclosing manifest, determines whether an anchor may be repeated.
    for block in blocks:
        if block['t'] != 'Div':
            continue
        attr, body = block['c']
        keys = dict(attr[2])
        child = source
        if has_parameters(body) and ('renderer' in keys or 'layout' in keys):
            kind = 'renderer' if 'renderer' in keys else 'layout'
            child, _, body, _ = arguments(block, source, profile, kind=kind)
            if kind == 'layout':
                # A layout's source only identifies the container. Its content
                # remains relative to the enclosing renderer, as in _scan.
                if attr[0]:
                    origins[id(attr)] = child
                child = source
            elif child != source:
                origins.update((id(a), child) for a in attributes(block) if a[0])
        nested_origins(body, child, profile, origins)


def resolve_instance_ids(parts, origins):
    # Reserve every original ID first: a generated suffix must never steal one.
    reserved = {attr[0] for part in parts for attr in attributes(part.block) if attr[0]}
    owners = {}
    first_headings = {}
    for part in parts:
        wrapper, body = part.block["c"]
        # Parents precede children, so a link ID has already been resolved
        # in its parent's scope. Discard the temporary reader boundary ID.
        instance = wrapper[0]
        wrapper[0] = part.link_attr[0] if part.link_attr else part.template.identifier or ''
        instance = wrapper[0] or instance
        path = part.template.path
        local = set()
        renamed = {}
        for attr in attributes(body if part.link_attr else part.block):
            key = attr[0]
            if not key:
                continue
            origin = origins.get(id(attr), path)
            previous = owners.get(key)
            if key in local or (previous and previous[0] != origin):
                raise ValueError(f"Duplicate identifier #{key}: {previous[0]} (#{previous[1]}) "
                                 f"and {origin} (#{instance})")
            local.add(key)
            if previous is None:
                owners[key] = (origin, instance)
                continue
            candidate = f"{instance}--{key}"
            while candidate in reserved:
                candidate += "-2"
            attr[0] = renamed[key] = candidate
            reserved.add(candidate)
        # Pandoc already suffixes implicit headings in subsequent copies.
        # Rebind their local links just as for explicitly renamed anchors.
        current = [attrs[0] for _, attrs, _ in nodes(body, "Header")]
        first = first_headings.setdefault(path, current)
        for old, new in zip(first, current):
            if old != new:
                renamed.setdefault(old, new)
        for _, _, target in nodes(body, "Link"):
            fragment = unquote(target[0][1:]) if target[0].startswith("#") else None
            if fragment in renamed:
                target[0] = "#" + renamed[fragment]


def read_parts(sections, sources, base, reference_dirs):
    """Let Pandoc resolve cross-file definitions with the defining source name."""
    with TemporaryDirectory(prefix="pandoc-parts-") as folder:
        work = Path(folder)
        files, origins = {}, {}
        for index, (identifier, section) in enumerate(zip(sources, sections, strict=True)):
            path = sources[identifier]
            directory = path.parent
            alias = f"source{index}"
            origins[alias] = directory
            filename = f"{alias}/part{index}.md"
            (work / alias).mkdir(exist_ok=True)
            (work / filename).write_text(normalize_col_tags(section), encoding="utf-8")
            files[filename] = path
        # A defaults file avoids a command-line length limit for large assemblies.
        (work / "inputs.json").write_text(json.dumps({"input-files": list(files)}), encoding="utf-8")
        args = [pandoc_executable(), "--defaults=inputs.json", "-f", PANDOC_FORMAT + "+rebase_relative_paths",
                "-t", "json", "--log=reader.json"]
        result = subprocess.run(args, cwd=work, input=b"", capture_output=True)
        events = [] if result.returncode else json.loads((work / "reader.json").read_text(encoding="utf-8"))
        if result.returncode or any(e["verbosity"] == "WARNING" and e["type"] != "DuplicateIdentifier"
                                    for e in events):
            message = result.stderr.decode("utf-8", errors="replace").strip()
            for filename, path in files.items():
                message = message.replace(filename, str(path))
            raise ValueError(message)
        tree = json.loads(result.stdout)

    blocks = tree["blocks"]
    if [b["c"][0][0] if b["t"] == "Div" else None for b in blocks] != list(sources):
        raise ValueError("Expansion lost a template boundary")
    for index, block in enumerate(blocks):
        fragment = dict(tree, blocks=block['c'][1])
        normalized = normalize_html_blocks(fragment, base, pandoc)
        body = block['c'][1] = normalize_html_images(normalized)['blocks']
        for kind in ("Image", "Link"):
            for _, _, target in nodes(body, kind):
                alias, slash, remainder = target[0].partition("/")
                if slash and alias in origins:
                    # Inline paths use the nearest source. A definition in a
                    # different file belongs to that file, even inside a Div.
                    target[0] = remainder
                    if alias != f"source{index}":
                        reference_dirs[id(target)] = origins[alias]
    return tree
