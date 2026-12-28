"""Materialize independent occurrences and bind the jointly parsed Pandoc blocks."""
from copy import deepcopy
from dataclasses import dataclass, field
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from urllib.parse import unquote

from typeast.engine import PANDOC_FORMAT, Template, nodes, pandoc_executable, parse_markdown
from typeast.engine.bindings import (arguments, binding_name, has_parameters, owns_section,
                                     parameter_block, renderer_params, source_name, take_source, with_source)
from typeast.engine.diagnostics import DiagnosticError
from typeast.engine.html_blocks import normalize_col_tags
from typeast.engine.metadata import merge_parser_meta
from typeast.engine.pipeline import decode_markdown, read_markdown, relative_target
from typeast.engine.providers import provided
from typeast.engine.validation import validate_native_meta

from .composition import COMPOSABLE_MARKDOWN, directives, is_layout


# A generated Div would turn a leading Pandoc title block into body text.
# Only identify its extent here. Pandoc still parses the title, authors and date.
_TITLE = re.compile(r'\A(?:%[^\n]*(?:\n[ \t]+\S[^\n]*)*(?:\n|\Z)){1,3}')


@dataclass
class _Part:
    template: Template
    providers: tuple = ()
    children: list["_Part"] = field(default_factory=list)
    link_attr: list | None = None
    block: dict = field(default_factory=dict)


class Assembly:
    def __init__(self, ctx):
        self.ctx = ctx
        self.base = ctx.template.path.parent
        self.parts = []
        self.slots = {}

    def _instantiate(self, node, *, include=True):
        # The graph shares source nodes. Parser callbacks and bindings can mutate
        # their own instance without changing another occurrence of the same file.
        part = _Part(deepcopy(node.template))
        if include:
            self.parts.append(part)
        part.children = [self._instantiate(child) for child in node.children]
        return part

    def read(self, graph, *, include_entry=False):
        root = self.ctx.template
        entry = self._instantiate(graph, include=include_entry)
        self.ctx.report['sources'] = sum(not part.children for part in self.parts)
        sources, sections, suffixes = {}, [], {}
        for part in self.parts:
            leaf = part.template
            origin = leaf.path
            stem = "part-" + (re.sub(r"[^\w-]+", "-", origin.stem).strip("-") or "item")
            stem = leaf.identifier or stem
            identifier, suffix = stem, suffixes.get(stem, 1)
            while identifier in sources:
                suffix += 1
                identifier = f"{stem}-{suffix}"
            suffixes[stem] = suffix
            sources[identifier] = origin
            renderer = f' renderer="{leaf.renderer}"'
            # A longer outer fence also encloses tables, figures and nested Divs.
            text = leaf.body if leaf.parser == COMPOSABLE_MARKDOWN else ''
            title = _TITLE.match(text)
            prefix = ''
            if title:
                # The entry's title shares footnotes and link definitions with the body.
                if part is entry:
                    prefix = title[0].rstrip('\n') + '\n\n'
                text = text[title.end():]
            inner = re.findall(r"^[ \t]*(:{3,})", text, re.M)
            fence = ":" * max(3, 1 + max(map(len, inner), default=0))
            sections.append(f"{prefix}{fence} {{#{identifier}{renderer}}}\n\n{text}\n\n{fence}")
        tree = (read_parts(sections, sources, self.base, self.ctx._reference_dirs)
                if sections else parse_markdown("", self.base))
        self._local_metadata(tree, entry, sections, sources)
        # Include independently parsed blocks in the same anchor and link pass.
        origins = {}
        for part, block in zip(self.parts, tree["blocks"], strict=True):
            part.block = block
            leaf = part.template
            if leaf.parser != COMPOSABLE_MARKDOWN:
                block['c'][1] = self.ctx.parse(leaf, providers=part.providers)['blocks']
                nested_origins(block['c'][1], leaf.path, self.ctx.profile, origins)
            else:
                # The joint read resolves references and notes across files. Match
                # original slots. The ID belongs to the declaring source until
                # repeated anchors and local links have been disambiguated.
                # Parts are in preorder. The entry's providers already live on ctx.meta.
                layers = part.providers
                if part is not entry and part.children and (local := provided(leaf.params, leaf.path)):
                    layers = (*layers, local)
                slots = directives(block['c'][1], leaf.path, providers=layers, profile=self.ctx.profile)
                for (slot, path, link, providers), child in zip(slots, part.children, strict=True):
                    if (leaf.path.parent / path).resolve() != child.template.path:
                        raise DiagnosticError('invalid_template', 'Composition changed during joint reading',
                                              path=leaf.path)
                    self.slots[id(slot)] = child
                    child.providers = providers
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

    def _local_metadata(self, tree, entry, sections, sources):
        """A joint Pandoc read combines YAML blocks from every file. Undo that scope only."""
        cache = {}
        shadowed = set()
        for part in self.parts:
            leaf = part.template
            if part is entry or leaf.parser != COMPOSABLE_MARKDOWN:
                continue
            yaml_block = tree['meta'] and re.search(r'^---[ \t]*$', leaf.body, re.M)
            if not leaf.body.startswith('%') and not yaml_block:
                continue
            key = leaf.path, leaf.body
            if key not in cache:
                # The joint read already checked cross-file notes and references.
                local, _ = read_markdown(leaf.body, leaf.path.parent, fail_on_warnings=False)
                try:
                    validate_native_meta(local['meta'])
                except DiagnosticError as error:
                    raise error.at(leaf.path)
                cache[key] = local['meta']
            merge_parser_meta(leaf.params, cache[key])
            if yaml_block:
                shadowed.update(cache[key].keys() & tree['meta'].keys())

        # Only child YAML can overwrite entry metadata in the joint document.
        # Preserve all other original nodes, including cross-file references.
        if not shadowed:
            return
        own = {}
        if self.parts and entry is self.parts[0]:
            text = entry.template.body
            if text.startswith('%') and shadowed.intersection(('title', 'author', 'date')):
                # A child may have replaced the whole title node. Reading the
                # entry alone would lose notes and links defined in other files.
                own = read_parts(sections, sources, self.base, {}, title_only=True)
            if re.search(r'^---[ \t]*$', text, re.M):
                local, _ = read_markdown(_TITLE.sub('', text), self.base, fail_on_warnings=False)
                own.update(local['meta'])
        for key in shadowed:
            if key in own:
                tree['meta'][key] = own[key]
            else:
                del tree['meta'][key]

    def _insert(self, blocks, in_layout, base):
        result = []
        for block in blocks:
            child = self.slots.get(id(block))
            if child:
                result.extend(self._bind(child, in_layout, base, ()))
            else:
                if is_layout(block):
                    block['c'][1] = self._insert(block['c'][1], True, base)
                result.append(block)
        return result

    def _bind(self, part, in_layout, base, providers):
        leaf = part.template
        block = part.block
        attr, body = block['c']
        values = dict(leaf.params)
        origin = take_source(values, leaf.path)
        in_layout = in_layout or 'layout' in values
        if leaf.renderer == self.ctx._default_renderer:
            flow = self._has_document_flow(body, origin, in_layout)
            if part.children:
                self.ctx._check(leaf.renderer, leaf.params, leaf.path)
            # Keep layout scopes and child sections at document level.
            if flow or part.children:
                self._relocate_flow(body, leaf, origin, providers, base, in_layout)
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

    def _relocate_flow(self, blocks, template, source, providers, base, in_layout):
        """Lift document-level layouts out of transparent Markdown templates."""
        local = provided(template.params, template.path)
        layers = providers + ((local,) if local else ())

        def relocate(items, inherited, scoped):
            result, pending = [], []

            def flush():
                if pending:
                    values = {k: v for k, v in template.params.items() if k not in ('layout', 'provide', 'typeast')}
                    values = with_source(values, source_name(source, base), inherited)
                    result.append({'t': 'Div', 'c': [['', [], [['renderer', template.renderer]]],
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
        if not renamed:
            continue
        for _, _, target in nodes(body, "Link"):
            fragment = unquote(target[0][1:]) if target[0].startswith("#") else None
            if fragment in renamed:
                target[0] = "#" + renamed[fragment]


def read_parts(sections, sources, base, reference_dirs, *, title_only=False):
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
        reader = PANDOC_FORMAT + "+rebase_relative_paths"
        if title_only:
            reader += "-yaml_metadata_block"
        args = [pandoc_executable(), "--defaults=inputs.json", "-f", reader,
                "-t", "json", "--log=reader.json"]
        result = subprocess.run(args, cwd=work, input=b"", capture_output=True)
        events = [] if result.returncode else json.loads((work / "reader.json").read_text(encoding="utf-8"))
        warnings = any(e["verbosity"] == "WARNING" and e["type"] != "DuplicateIdentifier" for e in events)
        if result.returncode or (warnings and not title_only):
            message = result.stderr.decode("utf-8", errors="replace").strip()
            for filename, path in files.items():
                message = message.replace(filename, str(path))
            raise ValueError(message)

    tree = json.loads(result.stdout) if title_only else decode_markdown(result.stdout, base)
    # Metadata is emitted at entry scope and does not pass through the binding scan.
    for kind in ('Image', 'Link'):
        for _, _, target in nodes(tree['meta'], kind):
            alias, slash, remainder = target[0].partition('/')
            if slash and alias in origins:
                target[0] = relative_target(remainder, origins[alias], base)
    if title_only:
        return tree['meta']
    blocks = tree["blocks"]
    if [b["c"][0][0] if b["t"] == "Div" else None for b in blocks] != list(sources):
        raise ValueError("Expansion lost a template boundary")
    for index, block in enumerate(blocks):
        body = block['c'][1]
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
