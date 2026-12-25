"""Resolve composition syntax and build a single document from Markdown sources."""
from copy import deepcopy
from dataclasses import dataclass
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


@dataclass(eq=False)
class LayoutWrapper:
    """A compose container, preserved verbatim until the assembled AST is scanned."""
    block: dict
    children: list


def template_paths(block):
    if block["t"] not in {"BulletList", "OrderedList"}:
        raise ValueError("Expected a Markdown list of template links")
    items = block["c"] if block["t"] == "BulletList" else block["c"][1]
    paths = []
    for index, item in enumerate(items, 1):
        if len(item) != 1 or item[0]["t"] not in {"Plain", "Para"}:
            raise ValueError(f"List item {index}: expected one template link")
        inline = item[0]["c"]
        if len(inline) != 1 or inline[0]["t"] != "Link":
            raise ValueError(f"List item {index}: expected one template link")
        url = urlsplit(inline[0]["c"][2][0])
        path = Path(unquote(url.path))
        if url.scheme or url.netloc or url.query or url.fragment or path.anchor or path.suffix.lower() != ".md":
            raise ValueError(f"List item {index}: expected a relative .md path")
        paths.append(path)
    return paths


def compose_templates(template):
    """Read template links inside arbitrary nested named layout scopes."""
    blocks = parse_markdown(template.body, template.path.parent)["blocks"]
    if not blocks:
        raise ValueError("Expected a Markdown list of template links")

    def children(items):
        for block in items:
            if block['t'] != 'Div':
                yield from template_paths(block)
                continue
            attr, body = block['c']
            if not any(k == 'layout' for k, _ in attr[2]):
                raise ValueError(f'Expected a layout Div in compose: {attr}')
            offset = int(has_parameters(body))
            members = list(children(body[offset:]))
            if not members:
                raise ValueError(f'Empty layout: {attr}')
            yield LayoutWrapper({'t': 'Div', 'c': [attr, body[:offset]]}, members)
    yield from children(blocks)


@parser("composable-markdown", docs="typeast::docs/compose.md")
def composable_markdown(ctx):
    """Parse a Markdown list of linked templates as a single document."""
    return assemble(ctx, compose_templates(ctx.template))


def assemble(ctx, children):
    """Use the same joint reader with paths or generated Template objects."""
    return _Assembly(ctx).read(children)


class _Assembly:
    def __init__(self, ctx):
        self.ctx = ctx
        self.base = ctx.template.path.parent

    def _visit(self, template, children, parents=(), scope=(), inherited=()):
        local = provided(template.params, template.path)
        layers = inherited + ((local,) if local else ()) if parents else ()

        def visit(children, scopes=scope, inherited=layers):
            for child in children:
                if isinstance(child, LayoutWrapper):
                    if parents:
                        arguments(child.block, template.path, self.ctx.profile, kind='layout',
                                  inherited=inherited, relocate_to=self.base)
                    yield from visit(child.children, (*scopes, child), ())
                    continue
                path = (template.path.parent / (child.path if isinstance(child, Template) else child)).resolve()
                chain = (*parents, template.path)
                if path in chain:
                    detail = " -> ".join(map(str, (*chain, path)))
                    raise DiagnosticError("template_cycle", f"Circular template reference: {detail}", path=path,
                                          hint="Remove a circular template link or dynamic expansion.")
                leaf = self.ctx.load_template(child, relative_to=template.path)
                if (leaf.parser == 'composable-markdown' and leaf.renderer == 'markdown'
                        and not is_expanded(leaf.params)):
                    # Keep Markdown sources together so definitions can cross file boundaries.
                    try:
                        yield from self._visit(leaf, compose_templates(leaf), chain, scopes, inherited)
                    except DiagnosticError as error:
                        error.at(path)
                        raise
                    except ValueError as error:
                        raise DiagnosticError('invalid_template', str(error), path=path) from error
                else:
                    yield leaf, scopes, inherited

        parts = list(visit(children))
        if parents:
            if 'layout' in template.params:
                wrapper = self._layout_wrapper(template.params, template.path, inherited)
                group = LayoutWrapper(wrapper, [])
                parts = [(leaf, (*scope, group, *stack[len(scope):]), layers)
                         for leaf, stack, layers in parts]
            self.ctx._check(template.renderer, template.params, template.path)
        return parts

    def read(self, children):
        root = self.ctx.template
        parts = self._visit(root, children)
        self.ctx.report['sources'] = len(parts)
        sources, sections = {}, []
        for leaf, _, _ in parts:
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
        for (leaf, _, _), block in zip(parts, tree["blocks"], strict=True):
            if leaf.parser != 'markdown':
                block['c'][1] = self.ctx.parse(leaf)['blocks']
                nested_origins(block['c'][1], leaf.path, self.ctx.profile, origins)
        resolve_instance_ids(tree['blocks'], sources, origins)
        grouped = []
        previous = ()
        containers = [grouped]
        for (leaf, scope, providers), block in zip(parts, tree["blocks"], strict=True):
            attr, body = block['c']
            # Reader-only instance IDs disambiguate repeated anchors without
            # creating extra Word bookmarks for generated wrappers.
            attr[0] = leaf.identifier or ''
            values = dict(leaf.params)
            replay = is_expanded(values)
            if replay:
                values['typeast'] = dict(values['typeast'])
                values['typeast'].pop('expanded')
            origin = take_source(values, leaf.path)
            in_layout = bool(scope) or 'layout' in values or 'layout' in root.params
            has_flow = leaf.renderer == 'markdown' and self._has_document_flow(body, origin, in_layout)
            flatten = (leaf.renderer == 'markdown' and (replay or has_flow)
                       and self._relocate_flow(body, leaf, origin, providers, plain_blocks=has_flow))
            if flatten and 'layout' in values:
                wrapper = self._layout_wrapper(values, origin, providers)
                wrapper['c'][1].extend(body)
                body = [wrapper]
            if not flatten:
                values = with_source(values, source_name(origin, self.base), providers)
                body.insert(0, parameter_block(values))
            common = 0
            for old, new in zip(previous, scope):
                if old is not new:
                    break
                common += 1
            containers = containers[:common + 1]
            for group in scope[common:]:
                wrapper = deepcopy(group.block)
                containers[-1].append(wrapper)
                containers.append(wrapper['c'][1])
            containers[-1].extend(body if flatten else [block])
            previous = scope
        tree["blocks"] = grouped
        return tree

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

    def _layout_wrapper(self, values, source, providers):
        params = renderer_params(values)
        if 'provide' in values:
            params['provide'] = values['provide']
        params = with_source(params, source_name(source, self.base), providers)
        return {'t': 'Div', 'c': [['', [], [['layout', values['layout']]]], [parameter_block(params)]]}

    def _relocate_flow(self, blocks, template, source, providers, *, plain_blocks):
        """Lift document-level layouts out of transparent Markdown templates."""
        local = provided(template.params, template.path)
        layers = providers + ((local,) if local else ())
        if not plain_blocks and not (blocks and all(
                b['t'] == 'Div' and binding_name(self.ctx._renderers, b['c'][0], source) for b in blocks)):
            return False

        def relocate(items, inherited):
            result, pending = [], []

            def flush():
                if pending:
                    values = {k: v for k, v in template.params.items() if k not in ('layout', 'provide', 'typeast')}
                    values = with_source(values, source_name(source, self.base), inherited)
                    result.append({'t': 'Div', 'c': [['', [], [['renderer', 'markdown']]],
                                                      [parameter_block(values), *pending]]})
                    pending.clear()

            for block in items:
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
                          relocate_to=self.base)
                if kind == 'layout':
                    offset = int(has_parameters(body))
                    body[offset:] = relocate(body[offset:], ())
                result.append(block)
            flush()
            return result

        blocks[:] = relocate(blocks, () if 'layout' in template.params else layers)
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


def resolve_instance_ids(blocks, sources, origins):
    # Reserve every original ID first: a generated suffix must never steal one.
    reserved = {attr[0] for attr in attributes(blocks) if attr[0]}
    owners = {}
    first_headings = {}
    for block in blocks:
        wrapper, body = block["c"]
        instance = wrapper[0]
        path = sources[instance]
        local = set()
        renamed = {}
        for attr in (wrapper, *attributes(body)):
            key = attr[0]
            if not key:
                continue
            if attr is not wrapper and key in sources:
                raise ValueError(f"Duplicate identifier #{key}: {path} (#{instance}) and "
                                 f"the part wrapper of {sources[key]} (#{key})")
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
