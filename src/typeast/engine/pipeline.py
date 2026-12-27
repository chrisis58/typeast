"""Template dispatch and rendering of a single Pandoc document."""

from collections.abc import Callable, Mapping
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import dataclass, field, replace
from inspect import ismethod
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from types import MappingProxyType
from urllib.parse import quote, unquote, urlsplit

from .diagnostics import DiagnosticError, extension_boundary
from .execution import Execution, ExecutionTrace, emit_progress, extension_logger
from .extensions import HOOK_KINDS, TemplateAlias, extension_handlers, hook_registration
from .html_blocks import normalize_col_tags, normalize_html_blocks
from .html_images import normalize_html_images
from .bindings import (Binding, BindingPlan, arguments, binding_name, hook_views, owns_section,
                       source_name, sync_edits, take_source, with_source)
from .metadata import (build_metadata, local_parameters,
                       merge_metadata, merge_parser_meta, metadata_mapping, resolve_metadata_includes, resolve_profile,
                       same_value, to_meta, yaml_mapping)
from .options import bind_options
from .parameters import Metadata, namespaces, view
from .providers import Scope, provided
from .sections import SectionNode, SectionWriter
from .styles import ResolvedStyles, StyleRegistry, StyleSet, explicit_style_keys
from .resources import image_target, relative_image
from .validation import validate_blocks, validate_document

PANDOC_FORMAT = "markdown+fenced_divs"
FRONT_MATTER = re.compile(r"\A(?:[ \t]*\n)*---[ \t]*\n(?P<yaml>.*?)^(?:---|\.\.\.)[ \t]*(?:\n|\Z)", re.M | re.S)


def pandoc_executable():
    """Resolve the same executable for every frontend without mutating PATH."""
    import pypandoc

    try:
        candidate = pypandoc.get_pandoc_path()
    except OSError as error:
        raise DiagnosticError("pandoc_unavailable", str(error),
                              hint="Install pypandoc-binary or configure PYPANDOC_PANDOC.") from error
    return str(Path(shutil.which(candidate) or candidate).resolve())


def _run_pandoc(args, source_dir, data=None, *, fail_on_warnings=True):
    flags = ["--fail-if-warnings"] if fail_on_warnings else []
    process = subprocess.run(
        [pandoc_executable(), *flags, *args], input=data, cwd=source_dir,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
    )
    if process.returncode:
        raise ValueError(process.stderr.decode("utf-8", errors="replace").strip())
    return process


def pandoc(args, source_dir, data=None, *, fail_on_warnings=True):
    return _run_pandoc(args, source_dir, data, fail_on_warnings=fail_on_warnings).stdout


def decode_markdown(data, directory):
    """Decode a Pandoc document, skipping whole-tree rewrites it cannot need."""
    kinds = set()

    def record(node):
        kind = node.get('t')
        if isinstance(kind, str):
            kinds.add(kind)
        return node

    tree = json.loads(data, object_hook=record)
    if 'RawBlock' in kinds:
        tree = normalize_html_blocks(tree, directory, pandoc)
    # Raw HTML can produce images. Native images can also set data-docx-width.
    if kinds.intersection(('RawBlock', 'RawInline', 'Image')):
        tree = normalize_html_images(tree)
    return tree


def read_markdown(text, directory, *, fail_on_warnings=True):
    """Keep reader diagnostics so a speculative read can be reused when clean."""
    process = _run_pandoc(["-f", PANDOC_FORMAT, "-t", "json"], directory, normalize_col_tags(text).encode(),
                          fail_on_warnings=fail_on_warnings)
    return decode_markdown(process.stdout, directory), process.stderr


def parse_markdown(text, directory, *, fail_on_warnings=True):
    tree, _ = read_markdown(text, directory, fail_on_warnings=fail_on_warnings)
    return tree


def nodes(value, kind):
    """Yield each matching Pandoc payload in document order, or None for a tag without c."""
    if isinstance(value, dict):
        if value.get("t") == kind:
            yield value.get("c")
        # Metadata maps have arbitrary keys. Only containers can hold more nodes.
        children = value.values()
    elif isinstance(value, list):
        children = value
    else:
        return
    for child in children:
        if isinstance(child, (dict, list)):
            yield from nodes(child, kind)


@dataclass
class Template:
    path: Path
    params: dict  # YAML values, excluding structural parser and renderer fields
    body: str
    renderer: str | None = None
    parser: str | None = None
    identifier: str | None = None

    @classmethod
    def load(cls, path, *, packages=None):
        text = path.read_text(encoding="utf-8-sig")
        header = FRONT_MATTER.match(text)
        meta = {}
        if header:
            raw = header.group('yaml')
            # A thematic break followed by ordinary prose is still Markdown.
            if ':' not in raw and parse_markdown(header[0], path.parent)['blocks']:
                header = None
            else:
                meta = resolve_metadata_includes(yaml_mapping(raw, path), path, packages=packages)
        if 'renderer' in meta and (not isinstance(meta['renderer'], str) or not meta['renderer'].strip()):
            raise DiagnosticError('invalid_renderer', 'renderer must be a nonempty name',
                                  field='renderer', path=path)
        name = meta.pop('renderer', None)
        if 'parser' in meta and (not isinstance(meta['parser'], str) or not meta['parser'].strip()):
            raise DiagnosticError('invalid_parser', 'parser must be a nonempty name', field='parser', path=path)
        parser = meta.pop('parser', None)
        return cls(path, meta, text[header.end():] if header else text, name, parser=parser)


@dataclass
class RendererContext(Execution):
    """Inputs and runtime services for one content renderer invocation."""

    path: Path
    blocks: list
    styles: ResolvedStyles = field(default_factory=lambda: ResolvedStyles({}))
    section: SectionWriter | None = field(default=None, init=False, repr=False, compare=False)
    state: dict = field(default_factory=dict)  # transient state shared within this render
    _pending: list = field(default_factory=list, repr=False)  # shared, in renderer completion order
    _deferred: list | None = field(default=None, init=False, repr=False)

    def defer(self, callback):
        """Run a check or finish existing AST nodes after all parts are rendered."""
        if not callable(callback):
            raise TypeError('deferred callback must be callable')
        if self._deferred is None:
            raise RuntimeError('defer is only available during renderer execution')
        self._deferred.append(callback)


@dataclass(eq=False)
class LayoutScope:
    name: str
    path: Path
    params: dict
    meta: Metadata
    blocks: list
    index: int
    writes: tuple = ()


@dataclass
class PreParseContext(Execution):
    """One source transformation, before parser dispatch."""
    template: Template


@dataclass
class ParserContext(Execution):
    """One parser invocation. Child sources inherit the entry profile and lexical providers."""
    template: Template
    profile: str | None
    _load: Callable = field(repr=False)
    _parse: Callable = field(repr=False)
    _check: Callable = field(repr=False)
    _renderers: Mapping = field(repr=False)
    _default_renderer: str | None = field(repr=False)
    _reference_dirs: dict = field(repr=False)

    def load_template(self, source, *, relative_to=None):
        """Load a relative path or copy a generated Template without running its build."""
        parent = self.template.path if relative_to is None else relative_to
        path = (parent.parent / (source.path if isinstance(source, Template) else source)).resolve()
        return self._load(path, source)

    def parse(self, template, *, providers=()):
        """Parse a child, optionally passing enclosing provide maps from outermost to innermost."""
        layers = tuple(provided({'provide': layer}, template.path) for layer in providers)
        return self._parse(template, layers)


@dataclass
class _AstContext(Execution):
    """One complete Pandoc tree. Binding edits are opt-in."""

    ast: dict
    resource_base: Path
    _plan: BindingPlan = field(repr=False)
    _progress: Callable | None = field(default=None, kw_only=True, repr=False, compare=False)

    def advance(self, name, current, total, *, path=None):
        """Report completed work for a bounded AST operation."""
        emit_progress(self._progress, 'work', name, current=current, total=total, path=path)


class PostParseContext(_AstContext):
    """Complete parsed document before the check and expansion exit points."""


class PreRenderContext(_AstContext):
    """Complete parsed document immediately before content rendering."""


@contextmanager
def edit_bindings(ctx):
    """Edit top-level (renderer, params, blocks) views during an AST hook."""
    parts, edits = hook_views(ctx._plan.root.name, ctx.ast, ctx._plan.values())
    yield parts
    for edit in edits:
        sync_edits(*edit)


def relative_target(target, directory, base):
    url = urlsplit(target)
    if directory == base or url.scheme or not url.path or target.startswith("/"):
        return target
    path = directory / unquote(url.path)
    try:
        relative = Path(os.path.relpath(path, base)).as_posix()
    except ValueError:  # Different Windows drives.
        return urlsplit(path.as_uri())._replace(query=url.query, fragment=url.fragment).geturl()
    return url._replace(path=quote(relative, safe="/:")).geturl()


def rebase_resources(blocks, directory, base, *, kinds=("Image", "Link")):
    for kind in kinds:
        for _, _, target in nodes(blocks, kind):
            target[0] = relative_target(target[0], directory, base)


def _resolve_images(blocks, base):
    for _, _, target in nodes(blocks, 'Image'):
        if relative_image(target[0]):
            url = urlsplit(target[0])
            path = (base / unquote(url.path)).resolve()
            target[0] = url._replace(path=image_target(path)).geturl()


def _check_images(blocks):
    for _, _, target in nodes(blocks, 'Image'):
        if relative_image(target[0]):
            raise DiagnosticError('invalid_ast', f'Renderer returned relative image {target[0]!r}',
                                  field='blocks', hint='Use image_target(resource_path(__file__, ...)) for a bundled image.')


def _unbind(div, blocks):
    """Consume the binding, preserving Pandoc anchors, classes and other attributes."""
    identifier, classes, attrs = div['c'][0]
    attrs = [pair for pair in attrs if pair[0] not in ('renderer', 'layout', 'render-disable-section')]
    if identifier or classes or attrs:
        return [{'t': 'Div', 'c': [[identifier, classes, attrs], blocks]}]
    return blocks


@contextmanager
def _layout_parameters(item):
    """Keep a failing declaration distinct from the AST hook that bound it."""
    with extension_boundary('layout', item.name, item.path):
        try:
            yield
        except DiagnosticError:
            raise
        except (KeyError, TypeError, ValueError) as error:
            raise DiagnosticError('invalid_layout_params', f'layout {item.name}: {error}',
                                  field='layout', path=item.path) from error


def _queue_fields(stage):
    return (stage, 'pre-publish-append') if stage == 'pre-publish' else (stage,)


class RenderPipeline:
    """Load templates, run their ordered preprocessing, then render the leaves."""

    _docx_defaults = None

    def __init__(self, *handlers, progress=None, default_parser=None, default_renderer=None):
        self._default_parser = default_parser
        self._default_renderer = default_renderer
        self._progress = progress
        self.build_profile = None  # Requested by the caller, independent of the last entry.
        self.parsers = {}
        self.renderers = {}
        self.layouts = {}
        self._aliases = {}
        self._hooks = {}
        self.input_providers = {}
        self._include_packages = {}
        self.skip_hooks = ()
        self._styles = StyleRegistry()
        self._parameter_checks = []
        self._reset_execution()
        self.register(*handlers)

    @property
    def default_parser(self):
        if self._default_parser is None and len(self.parsers) == 1:
            return next(iter(self.parsers))
        return self._default_parser

    @property
    def default_renderer(self):
        if self._default_renderer is None and len(self.renderers) == 1:
            return next(iter(self.renderers))
        return self._default_renderer

    @property
    def skip_hooks(self):
        return self._skip_hooks

    @skip_hooks.setter
    def skip_hooks(self, names):
        if isinstance(names, (str, bytes)):
            raise TypeError('skip_hooks must contain hook names, e.g. {"name"}')
        self._skip_hooks = tuple(names)

    def _reset_execution(self):
        self.trace = ExecutionTrace(self.notify, progress=self._progress)
        self.layout_bindings = []
        self.bindings = []
        self.parts = []
        self._reference_dirs = {}
        self.effective_profile = None
        self._entry_build = {}
        self._entry_params = {}
        self._native_meta = None
        self._binding_overrides = set()
        self._style_renderers = set()
        self._style_keys = set()

    def notify(self, message):
        """Report work through an optional callback; library use is silent by default."""
        if self._progress is not None:
            self._progress(message)

    def load_extensions(self, *paths):
        """Load a batch of decorated extension files or directories into this engine."""
        self.register(*extension_handlers(paths))

    def register(self, *handlers, styles=(), scoped_styles=None):
        """Register inputs, parsers, renderers, aliases, layouts, hooks and styles as one batch."""
        parsers, renderers, hooks, aliases, layouts, inputs = self._extension_registry(
            handler for handler in handlers if not isinstance(handler, StyleSet))
        registry = self._styles.copy()
        registry.add(handler for handler in handlers if isinstance(handler, StyleSet))
        registry.add(styles)
        for name, handler in renderers.items():
            if name not in self.renderers:
                registry.add(handler.__typeast_renderer__.styles, (name,))
        for name, handler in layouts.items():
            if name not in self.layouts:
                registry.add(handler.__typeast_layout__.styles, ('layout:' + name,))
        for name, specs in (scoped_styles or {}).items():
            if name not in renderers:
                raise ValueError(f'Unknown style renderer: {name}')
            registry.add(specs, (name,))
        self.cli_options = bind_options(parsers, renderers, layouts, hooks)
        self.input_providers = inputs
        self.parsers, self.layouts = parsers, layouts
        self.renderers, self._hooks, self._aliases, self._styles = renderers, hooks, aliases, registry

    def _resolve_alias(self, alias):
        # Infer defaults from the complete registry, including later batches.
        if alias.parser is not None and alias.renderer is not None:
            return alias
        return replace(alias, parser=alias.parser or self.default_parser,
                       renderer=alias.renderer or self.default_renderer)

    def _validate_extensions(self):
        for kind, name, registry in (('parser', self.default_parser, self.parsers),
                                     ('renderer', self.default_renderer, self.renderers)):
            if name is not None and (not isinstance(name, str) or name not in registry):
                raise DiagnosticError(f'unknown_{kind}', f'Unknown default {kind}: {name!r}', field=kind)
        for declaration in self._aliases.values():
            alias = self._resolve_alias(declaration)
            for kind, name, registry in (('renderer', alias.renderer, self.renderers),
                                         ('parser', alias.parser, self.parsers)):
                if name is None:
                    raise DiagnosticError(f'missing_{kind}', f'Select a {kind} for template alias {alias.name!r}',
                                          field=kind)
                if name not in registry:
                    raise DiagnosticError(f'unknown_{kind}',
                                          f"template alias {alias.name!r} targets unregistered {kind} {name!r}",
                                          field=kind)

    def register_parameter_check(self, callback):
        """Check local configuration, including templates removed by expansion."""
        if not callable(callback):
            raise TypeError('parameter check must be callable')
        self._parameter_checks.append(callback)

    def _check_parameters(self, name, params, path, *, renderers=()):
        for check in self._parameter_checks:
            with extension_boundary('parameter-check', getattr(check, '__qualname__', type(check).__name__), path):
                check(name, params, path, renderers=renderers)

    def register_styles(self, *specs, renderers=()):
        """Register styles before rendering, optionally limited to named renderers."""
        if isinstance(renderers, str):
            raise TypeError('renderers must be a collection of renderer names')
        scope = frozenset(renderers)
        unknown = scope - self.renderers.keys()
        if unknown:
            raise ValueError(f'Unknown style renderer: {", ".join(sorted(unknown))}')
        registry = self._styles.copy()
        registry.add(specs, scope)
        self._styles = registry

    @property
    def active_style_sets(self):
        """Names selected for the last parsed document, including nested bindings."""
        return self._styles.active_names(self._style_renderers, self._style_keys)

    def _style_defaults(self, tree):
        active = self.active_style_sets
        styles = self._styles.metadata(self._style_renderers, active)
        if not styles:
            return
        docx = metadata_mapping(tree['meta'].get('docx', {}), 'docx')
        overrides = metadata_mapping(docx.get('styles', {}), 'docx.styles')
        resolved = merge_metadata(styles, overrides, path=('docx', 'styles'))
        tree['meta']['docx'] = {**docx, 'styles': resolved}

    def _extension_registry(self, handlers):
        parsers = self.parsers.copy()
        renderers = self.renderers.copy()
        hooks = self._hooks.copy()
        aliases = self._aliases.copy()
        layouts = self.layouts.copy()
        inputs = self.input_providers.copy()
        for handler in handlers:
            provider = getattr(handler, '__typeast_input__', None)
            if provider is not None:
                if provider.name in inputs:
                    raise ValueError(f'duplicate input provider {provider.name!r}')
                inputs[provider.name] = handler
                continue
            declaration = getattr(handler, "__typeast_parser__", None)
            if declaration is not None:
                if declaration.name in parsers:
                    raise ValueError(f"duplicate parser {declaration.name!r}")
                parsers[declaration.name] = handler
                continue
            if isinstance(handler, TemplateAlias):
                if handler.name in renderers or handler.name in aliases:
                    raise ValueError(f"duplicate renderer or alias {handler.name!r}")
                aliases[handler.name] = handler
                continue
            declaration = getattr(handler, "__typeast_renderer__", None)
            if declaration is not None:
                name = declaration.name
                if name in renderers or name in aliases:
                    raise ValueError(f"duplicate renderer or alias {name!r}")
                renderers[name] = handler() if isinstance(handler, type) else handler
                continue
            declaration = getattr(handler, "__typeast_layout__", None)
            if declaration is not None:
                if declaration.name in layouts:
                    raise ValueError(f"duplicate layout {declaration.name!r}")
                layouts[declaration.name] = handler
                continue
            step = hook_registration(handler)
            if step is None:
                raise ValueError(f"{handler!r}: expected a parser, renderer, template alias, layout or hook declaration")
            previous = hooks.get(step.name)
            if previous is not None:
                raise ValueError(f"duplicate lifecycle hook {step.name!r} in {previous.stage} and {step.stage}")
            hooks[step.name] = step
        return parsers, renderers, hooks, aliases, layouts, inputs

    def _require_hook(self, stage, name):
        step = self._hooks.get(name)
        if step is not None:
            if step.stage != stage:
                raise DiagnosticError("wrong_hook_stage",
                                      f"build.{stage}: {HOOK_KINDS[step.stage]} {name!r} belongs in build.{step.stage}",
                                      field=f"build.{stage}", hint=f"Move {name!r} to build.{step.stage}.")
            return step
        kind = HOOK_KINDS[stage]
        message = f"Unknown preprocessor: {name!r}" if kind == 'preprocessor' else f"unknown {kind} {name!r}"
        raise DiagnosticError("unknown_hook", f"build.{stage}: {message}", field=f"build.{stage}",
                              hint="Check the hook name and registered plugins with typeast inspect hooks.")

    def _load(self, path, *, child=False, overrides=None, profile=None):
        """Load the template, its configuration and its structural alias."""
        self.notify(f"Read template: {path}")
        try:
            template = Template.load(path, packages=self._include_packages)
            if child:
                template.params = self._child_parameters(template.params, path)
            return self.resolve_template(self._resolve_template(template, child=child, overrides=overrides,
                                                                profile=profile))
        except DiagnosticError as error:
            error.at(path)
            raise
        except (ValueError, OSError) as exc:
            raise DiagnosticError("template_io" if isinstance(exc, OSError) else "invalid_template",
                                  str(exc), path=path, hint="Check the template path, frontmatter and includes.") from exc

    def _child_parameters(self, params, path):
        # A child may also be a standalone entry. Only the selected business
        # parameters survive inclusion. Resolve structural aliases afterwards.
        return local_parameters(params, self.effective_profile, path)

    def resolve_template(self, template):
        """Resolve structural fields after profile selection. Divs never resolve aliases."""
        if 'parser' in template.params:
            template.parser = template.params.pop('parser')
            if template.parser is None:
                raise DiagnosticError('invalid_parser', 'parser must be a nonempty name',
                                      field='parser', path=template.path)
        resolved = self._resolve_names(template)
        emit_progress(self._progress, 'template', template.path.name, path=template.path)
        return resolved

    def _resolve_names(self, template):
        if template.renderer is None:
            template.renderer = self.default_renderer
        if template.renderer is None:
            raise DiagnosticError('missing_renderer', 'Select a renderer or set default_renderer on the pipeline',
                                  field='renderer', path=template.path)
        if not isinstance(template.renderer, str) or not template.renderer.strip():
            raise DiagnosticError('invalid_renderer', 'renderer must be a nonempty name',
                                  field='renderer', path=template.path)
        alias = self._aliases.get(template.renderer)
        if alias is not None:
            alias = self._resolve_alias(alias)
            if template.parser is not None and template.parser != alias.parser:
                raise DiagnosticError('parser_conflict',
                                      f'parser {template.parser!r} conflicts with alias {alias.name!r} '
                                      f'which selects {alias.parser!r}', field='parser', path=template.path)
            template.parser, template.renderer = alias.parser, alias.renderer
        if template.parser is None:
            template.parser = self.default_parser
        if template.parser is None:
            raise DiagnosticError('missing_parser', 'Select a parser or set default_parser on the pipeline',
                                  field='parser', path=template.path)
        if not isinstance(template.parser, str) or not template.parser.strip():
            raise DiagnosticError('invalid_parser', 'parser must be a nonempty name',
                                  field='parser', path=template.path)
        if template.parser not in self.parsers:
            raise DiagnosticError('unknown_parser', f'Unknown parser: {template.parser!r}',
                                  field='parser', path=template.path, hint='List registered parsers with typeast inspect parsers.')
        if template.renderer not in self.renderers:
            raise DiagnosticError("unknown_renderer", f"Unknown renderer: {template.renderer!r}", path=template.path,
                                  field="renderer", hint="Check the renderer name and registered plugins.")
        return template

    def _select_runtime(self, template, overrides, *, excluded=()):
        """Check explicitly targeted extensions before running any callbacks."""
        owners = {'parser': self.parsers, 'renderer': self.renderers, 'layout': self.layouts, 'hook': self._hooks}
        overrides = overrides or {}
        profile = overrides.get('profiles', {}).get(self.effective_profile, {})
        requested = set()
        # Only explicit runtime values require registration. Presets can supply
        # defaults shared by several workspaces with different plugin sets.
        for source in (profile, overrides):
            for kind, entries in namespaces(source, template.path).items():
                for name in entries:
                    if name not in owners[kind]:
                        raise DiagnosticError(f'unknown_{kind}', f'Unknown {kind}: {name!r}', path=template.path,
                                              field=f'params.{kind}.{name}',
                                              hint=f'List registered {kind}s with typeast inspect {kind}s.')
                    if kind == 'hook':
                        requested.add(name)
                    elif kind in ('renderer', 'layout'):
                        self._binding_overrides.add((kind, name))
        if not self.skip_hooks and not requested:
            return
        build = build_metadata(template.params, template.path)
        for name in self.skip_hooks:
            if not isinstance(name, str) or name not in self._hooks:
                raise DiagnosticError('unknown_hook', f'Unknown hook to skip: {name!r}',
                                      path=template.path, field='skip_hooks')
            stage = self._hooks[name].stage
            for key in _queue_fields(stage):
                if isinstance(build.get(key), list):
                    build[key] = [item for item in build[key] if item != name]

        # YAML can keep defaults for inactive hooks. An explicit runtime request
        # must have an owner in this build so mistakes fail before any callbacks.
        for name in sorted(requested):
            step = self._hooks[name]
            if step.stage in excluded or not any(isinstance(build.get(key), list) and name in build[key]
                                                  for key in _queue_fields(step.stage)):
                raise DiagnosticError('inactive_hook', f'{name} is not scheduled in build.{step.stage}',
                                      path=template.path, field=f'params.hook.{name}',
                                      hint=f'Schedule {name!r} in build.{step.stage} or remove the override.')

    def _resolve_template(self, template, *, child=False, overrides=None, profile=None):
        if not child:
            template.params, self.effective_profile = resolve_profile(
                template.params, template.path, self.build_profile if profile is None else profile,
                overrides=overrides, packages=self._include_packages)
            self._entry_params = namespaces(template.params, template.path)
            self._select_runtime(template, overrides)
            if 'renderer' in template.params:
                template.renderer = template.params.pop('renderer')
                if template.renderer is None:
                    raise DiagnosticError('invalid_renderer', 'renderer must be a nonempty name',
                                          field='renderer', path=template.path)
        return template

    def _hook_meta(self, name, fields, path):
        return view(fields, 'hook', name, Scope(provided(fields, path)), entry=namespaces(fields, path))

    def source_parameters(self, template, tree):
        """Resolve local resources and return source/parameter pairs without running hooks."""
        source = take_source(dict(template.params), template.path)
        plan, _ = self._scan(template, tree, resources='load', source=source)
        return [(source, template.params), *((b.path, b.params) for b in plan.values())]

    def _scan(self, root, tree, *, resources=None, source=None):
        """Collect the renderer tree and layout scopes before assigning section ownership."""
        provided(root.params, root.path)
        self._entry_params = namespaces(root.params, root.path)
        declaration = getattr(self.renderers.get(root.renderer), '__typeast_renderer__', None)
        entry = SectionNode(root.renderer, root.path, owns_section(declaration, root.params, root.path))
        bindings = BindingPlan(entry)
        containers = {}
        base = root.path.parent
        entry_scope = Scope(root.params.get('provide'))

        def bind(key, name, path, params, scope, blocks, parents=()):
            if not isinstance(name, str) or name not in self.layouts:
                raise DiagnosticError('unknown_layout', f'Unknown layout: {name!r}', path=path,
                                      field='layout', hint='See typeast inspect layouts.')
            meta = view(params, 'layout', name, scope, entry=self._entry_params,
                        local=namespaces(params, path) if key is not None else None)
            item = LayoutScope(name, path, meta._layout_options(), meta, blocks, len(containers))
            declaration = self.layouts[name].__typeast_layout__
            with _layout_parameters(item):
                item.writes = declaration.targets(deepcopy(item.params))
            for parent in parents:
                for outer in parent.writes:
                    for inner in item.writes:
                        if outer == inner or outer.startswith(inner + '.') or inner.startswith(outer + '.'):
                            raise DiagnosticError('layout_conflict',
                                f'Layouts {parent.name!r} (scope {parent.index}, {parent.path}) and '
                                f'{name!r} (scope {item.index}) both write {outer!r} / {inner!r}',
                                path=path, field='layout', hint='Use disjoint layout targets or sibling bindings.')
            containers[key] = item
            return item

        initial = ()
        if 'layout' in root.params:
            initial = (bind(None, root.params['layout'], source or self._source, root.params,
                            entry_scope, tree['blocks']),)

        def visit(value, path, scopes=(), flow=False, parent_node=entry, enclosure=None):
            if isinstance(value, list):
                for item in value:
                    visit(item, path, scopes, flow, parent_node, enclosure)
                return
            if not isinstance(value, dict):
                return
            kind = value.get('t')
            if kind == 'Div':
                attr, body = value['c']
                name = binding_name(self.renderers, attr, path)
                layouts = [v for k, v in attr[2] if k == 'layout']
                if layouts or name:
                    kind = 'renderer' if name else 'layout'
                    child, params, blocks, providers = arguments(value, path, self.effective_profile, kind=kind)
                    namespaces(params, child)
                    if name:
                        declaration = self.renderers[name].__typeast_renderer__
                        section = owns_section(declaration, params, child)
                    if layouts or 'layout' in params:
                        if not flow or len(layouts) > 1:
                            raise DiagnosticError('invalid_layout', 'Expected one layout at a document boundary',
                                                  field='layout', path=path)
                        target = params.get('layout') if name else layouts[0]
                        if not blocks and not name:
                            raise DiagnosticError('invalid_layout', f'Empty layout {target!r}', path=child, field='layout')
                        parent = scopes[-1].meta._scope if scopes else entry_scope
                        scope = parent.child(*providers, params.get('provide'))
                        item = bind(id(value), target, child, params, scope, blocks, scopes)
                        scopes = (*scopes, item)
                        if not name:
                            visit(blocks, path, scopes, True, parent_node, enclosure)
                            return
                        providers = ()
                    page_break = declaration.pagination(section)
                    if not section and page_break != 'none' and enclosure in ('Table', 'Note'):
                        raise DiagnosticError('invalid_page_boundary',
                                              f'Renderer {name!r} cannot request a page break inside {enclosure}',
                                              field='page_break', path=child)
                    node = SectionNode(name, child, section, enclosure is None, ordinal=len(bindings) + 1)
                    parent_node.children.append(node)
                    bindings[id(value)] = Binding(name, child, params, blocks, value,
                                                  scopes, flow, providers, node, page_break)
                    visit(blocks, child, scopes, False, node, enclosure)
                    return
            if resources and kind in ('Image', 'Link'):
                target = value['c'][2]
                src, dst = (path.parent, base) if resources == 'load' else (base, path.parent)
                if resources == 'load':
                    src = self._reference_dirs.get(id(target), src)
                target[0] = relative_target(target[0], src, dst)
            # Word cannot split inside a table cell, list item or footnote.
            if kind in ('Table', 'Note') or (enclosure is None and kind not in ('Div', 'BlockQuote')):
                enclosure = kind
            visit(value.get('c'), path, scopes, False, parent_node, enclosure)

        visit(tree['blocks'], source or self._source, initial, flow=not entry.explicit)
        entry.assign()
        return bindings, containers

    def _validate_bindings(self, parsed):
        from .layouts import mark_flow

        root, tree, plan, containers = mark_flow(parsed, self)
        self._style_renderers.add(root.renderer)
        names = frozenset([root.renderer, *(item.name for item in plan.values())])
        self._check_parameters(root.renderer, root.params, root.path, renderers=names)
        self._style_keys = set(explicit_style_keys(tree['meta'], defaults=self._docx_defaults))
        self.layout_bindings = []
        self.bindings = []
        self.parts = []
        for item in containers.values():
            self._style_renderers.add('layout:' + item.name)
            self.layout_bindings.append(dict(layout=item.name, path=str(item.path), scope_index=item.index,
                                             writes=list(item.writes)))
            declaration = self.layouts[item.name].__typeast_layout__
            with _layout_parameters(item):
                if declaration.validate:
                    declaration.validate(deepcopy(item.params))
                if declaration.style_keys:
                    self._style_keys.update(declaration.style_keys(deepcopy(item.params)))
        for item in plan.values():
            self._check_parameters(item.name, item.params, item.path)
            self._style_renderers.add(item.name)
            self._style_keys.update(explicit_style_keys(item.params, part=True, defaults=self._docx_defaults))
            self.bindings.append(dict(renderer=item.name,
                                      section=item.node.explicit, page_break=item.page_break,
                                      section_role=item.node.role, section_id=item.node.section_id,
                                      id=item.identifier, path=str(item.path)))
            if item.outer:
                self.parts.append(dict(id=item.identifier, path=str(item.path), renderer=item.name))
        if not self.parts:
            self.parts.append(dict(path=str(self._source), renderer=root.renderer))
        return root, tree, plan, containers

    def _load_input(self, path, source):
        if isinstance(source, Template):
            params = self._child_parameters(deepcopy(source.params), path)
            template = self.resolve_template(replace(source, params=params, path=path))
        else:
            template = self._load(path, child=True)
        return template

    def _check_entry_config(self, params, path, stage, name, *, child=False):
        """Extensions may rewrite content, but cannot reschedule a loaded entry."""
        if not isinstance(params, dict):
            raise DiagnosticError('invalid_template', f'{stage} {name!r} must leave entry parameters as a mapping',
                                  path=path)
        field = next((key for key in ('profiles', 'include', 'parser', 'renderer') if key in params), None)
        build = params.get('build', {})
        expected = {} if child else self._entry_build
        if not same_value(expected, build):
            field = 'build'
            if isinstance(build, dict) and 'build' in params:
                for key in sorted(expected.keys() | build.keys(), key=str):
                    if key not in build or key not in expected or not same_value(build[key], expected[key]):
                        field = f'build.{key}'
                        break
        if field:
            raise DiagnosticError('frozen_entry_config', f'{stage} {name!r} changed {field} after loading',
                                  field=field, path=path,
                                  hint='Set build options and profiles on the source entry before expansion.')
        # Source callbacks can edit the template directly. Diagnose a bad edit
        # before the next extension reads it. AST hooks are rescanned immediately.
        if stage in ('pre-parse', 'parser'):
            namespaces(params, path)
            provided(params, path)

    def _prepare_source(self, template):
        try:
            build = build_metadata(template.params, template.path)
            steps = self._parse_queue(build, "pre-parse")
            self._entry_build = deepcopy(build)
            if not build:
                template.params.pop("build", None)
            for name, prepare in steps:
                with extension_boundary('pre-parse', name, template.path), self.trace.run('pre-parse', name) as run:
                    meta = self._hook_meta(name, template.params, template.path)
                    result = prepare(PreParseContext(template, meta=meta, log=run.log, report=run.report))
                    if not isinstance(result, Template):
                        raise DiagnosticError('invalid_source_result', f'{name}: pre-parse must return a Template',
                                              field='build.pre-parse', path=template.path)
                    self._check_entry_config(result.params, template.path, 'pre-parse', name)
                    template = self._resolve_names(result)
            return template
        except DiagnosticError as error:
            error.at(template.path)
            raise
        except ValueError as exc:
            raise DiagnosticError("invalid_template", str(exc), path=template.path,
                                  hint="Check the template and its configured preprocessing steps.") from exc

    def _parse_input(self, template, parents=(), scope=None):
        path = template.path.resolve()
        if path in parents:
            raise DiagnosticError.template_cycle((*parents, path))
        name = self._resolve_names(template).parser
        with (extension_boundary('parser', name, path),
              self.trace.parser(name, source=source_name(path, self._source.parent)) as run):
            options = namespaces(template.params, path)
            if not parents:
                self._entry_params = options
            scope = (scope or Scope()).child(provided(template.params, path))
            meta = view(template.params, 'parser', name, scope, entry=self._entry_params,
                        local=options if parents else None)

            def parse_child(child, providers):
                return self._parse_input(child, (*parents, path), scope.child(*providers))

            ctx = ParserContext(template, self.effective_profile, self._load_input, parse_child,
                                self._check_parameters, self._parser_renderers, self.default_renderer,
                                self._reference_dirs,
                                meta=meta, log=run.log, report=run.report)
            structural = {'parser': name, 'renderer': template.renderer, 'path': template.path}
            tree = self.parsers[name](ctx)
            for field, expected in structural.items():
                if getattr(template, field) != expected:
                    raise DiagnosticError('frozen_entry_config', f'Parser {name!r} changed {field} after loading',
                                          field=field, hint='Choose the source and its handlers before parsing.')
            self._check_entry_config(template.params, path, 'parser', name, child=bool(parents))
            validate_document(tree, native=True)
            retained = merge_parser_meta(template.params, tree['meta'])
            if not parents and retained:
                self._native_meta = {'t': 'MetaMap', 'c': retained}
            return tree

    def _parse_queue(self, build, stage):
        queue = build.pop(stage, [])
        if not isinstance(queue, list):
            raise DiagnosticError("invalid_queue", f"build.{stage} must be a list of names", field=f"build.{stage}",
                                  hint="Use a YAML list of hook names.")
        steps = []
        for name in queue:
            if not isinstance(name, str):
                raise DiagnosticError("invalid_queue", f"build.{stage}: Unknown preprocessor: {name!r}",
                                      field=f"build.{stage}", hint="Use a YAML list of hook names.")
            step = self._require_hook(stage, name)
            steps.append((step.name, step.callback))
        return steps

    def _apply_ast_steps(self, stage, steps, parsed):
        root, tree, plan, containers = parsed
        context_type = {'post-parse': PostParseContext, 'pre-render': PreRenderContext}[stage]
        for name, prepare in steps:
            with extension_boundary(stage, name, root.path), self.trace.run(stage, name) as run:
                meta = self._hook_meta(name, tree['meta'], root.path)
                ctx = context_type(tree, root.path.parent, plan, meta=meta, log=run.log, report=run.report,
                                   _progress=self._progress)
                if prepare(ctx) is not None or ctx.ast is not tree:
                    raise DiagnosticError('invalid_ast', 'AST hooks must edit ctx.ast in place and return None',
                                          field='ast', hint='Edit ctx.ast["blocks"] or ctx.ast["meta"] directly.')
                validate_document(tree)
                self._check_entry_config(tree['meta'], root.path, stage, name)
                root.params = tree['meta']
                # Rebuild inside this hook's trace. The next consumer can use
                # this plan until another callback has had access to the AST.
                plan, containers = self._scan(root, tree)
        return root, tree, plan, containers

    def _finish_parse(self, parsed, ast_steps, *, run_pre_render):
        parsed = self._apply_ast_steps('post-parse', ast_steps['post-parse'], parsed)
        if run_pre_render:
            emit_progress(self._progress, 'stage', 'RENDER')
            parsed = self._apply_ast_steps('pre-render', ast_steps['pre-render'], parsed)
        return self._validate_bindings(parsed)

    def _load_entry(self, target, *, overrides=None, profile=None):
        self._reset_execution()
        self._validate_extensions()
        return self._load(Path(target).resolve(), overrides=overrides, profile=profile)

    def _parse_document(self, target, *, overrides=None, profile=None, run_pre_render=True):
        root = self._load_entry(target, overrides=overrides, profile=profile)
        return self._parse_loaded_template(root, run_pre_render=run_pre_render)

    def _parse_loaded_template(self, root, *, run_pre_render=True):
        parsed = self._parse_source(root)
        root = parsed[0]
        build = build_metadata(root.params, root.path)
        try:
            ast_steps = {stage: self._parse_queue(build, stage) for stage in ('post-parse', 'pre-render')}
        except DiagnosticError as error:
            error.at(root.path)
            raise
        if not build:
            root.params.pop('build', None)
        self._entry_build = deepcopy(build)
        return self._finish_parse(parsed, ast_steps, run_pre_render=run_pre_render)

    def _parse_source(self, root):
        """Run the entry source hooks and parser. Only the parser assembles children."""
        root = self._prepare_source(root)
        self._source = take_source(root.params, root.path)
        self._parser_renderers = MappingProxyType({n: h.__typeast_renderer__ for n, h in self.renderers.items()})
        tree = self._parse_input(root)
        tree['meta'] = root.params
        plan, containers = self._scan(root, tree, resources='load')
        self._reference_dirs.clear()
        return root, tree, plan, containers

    def _parser_output(self, target, base, *, overrides=None, profile=None):
        """Keep pending AST queues in the document and stop at the parser boundary."""
        entry = self._load_entry(target, overrides=overrides, profile=profile)
        root, tree, _, _ = self._parse_source(entry)
        meta = with_source(tree['meta'], source_name(self._source, base))
        if root.renderer != self.default_renderer:
            meta['renderer'] = root.renderer
        tree['meta'] = meta
        return root, tree

    def expand(self, target, *, source_base=None, overrides=None, profile=None):
        """Return the parser's Pandoc JSON without running AST hooks or renderers."""
        base = Path(source_base).resolve() if source_base else Path(target).resolve().parent
        _, tree = self._parser_output(target, base, overrides=overrides, profile=profile)
        tree['meta'] = to_meta(tree['meta'], native=self._native_meta)['c']
        return tree

    def _dispatch_divs(self, value, ctx, base, plan, containers, wrap):
        """One bottom-up dispatcher for every explicit renderer binding."""
        if isinstance(value, dict):
            self._dispatch_divs(value.get('c'), ctx, base, plan, containers, wrap)
        elif isinstance(value, list):
            output = []
            for item in value:
                if id(item) in containers and id(item) not in plan:
                    body = containers[id(item)].blocks
                    self._dispatch_divs(body, ctx, base, plan, containers, wrap)
                    output.extend(_unbind(item, body))
                    continue
                binding = plan.get(id(item))
                if binding is None:
                    self._dispatch_divs(item, ctx, base, plan, containers, wrap)
                    output.append(item)
                    continue
                parent = binding.scopes[-1].meta._scope if binding.outer and binding.scopes else ctx.meta._scope
                scope = parent.child(*binding.providers, binding.params.get('provide'))
                meta = view(binding.params, 'renderer', binding.name, scope, entry=self._entry_params,
                            local=binding.params.get('params', {}))
                child = replace(ctx, blocks=binding.blocks, meta=meta, path=binding.path)
                blocks = self._invoke_renderer(binding.node, child, base, plan, containers, wrap,
                                               div_id=binding.identifier)
                blocks = _unbind(item, blocks)
                output.extend(wrap(binding, child, blocks) if wrap else blocks)
            value[:] = output

    def _invoke_renderer(self, node, ctx, base, plan, containers, wrap, *, div_id=None):
        name = node.name
        details = dict(source=source_name(ctx.path, base), exports={},
                       section_role=node.role, section_id=node.section_id)
        if div_id is not None:
            details['div_id'] = div_id
        source = ctx.path
        with self.trace.renderer(name, details) as callback_timer:
            if plan or containers:
                self._dispatch_divs(ctx.blocks, ctx, base, plan, containers, wrap)
            with extension_boundary('renderer', name, ctx.path), callback_timer as run:
                ctx.log, ctx.report = run.log, run.report
                writer = ctx.section = SectionWriter() if node.data is not None else None
                callbacks = ctx._deferred = []
                try:
                    blocks = self._call_renderer(name, ctx)
                except AttributeError as error:
                    if writer is None and error.name == 'export' and error.obj is None:
                        raise DiagnosticError('missing_section', f'Renderer {name!r} has no section to export to',
                                              path=ctx.path, field='exports',
                                              hint='Declare section=True or export from an owned descendant.') from error
                    raise
                finally:
                    ctx._deferred = None
                    exports = writer._close() if writer is not None else {}
                if callbacks:
                    ctx._pending.append((name, source, details, callbacks))
                if exports:
                    origin = f'{name!r} ({ctx.path}, invocation {node.ordinal}, div {div_id!r})'
                    node.data.include(origin, ctx.path, exports)
                    details['exports'].update(exports)
                self._rendered += 1
                emit_progress(self._progress, 'work', 'Renderers', current=self._rendered, total=len(plan) + 1)
                return blocks

    def _call_renderer(self, name, ctx):
        self.notify(f"Render {name}: {ctx.path}")
        handler = self.renderers[name]
        # A decorated method's .render attribute is the original unbound function.
        callback = handler if ismethod(handler) else handler.render
        blocks = validate_blocks(callback(ctx))
        _check_images(blocks)
        return blocks

    def _finish_deferred(self, tree, pending):
        """Allow callbacks to complete one another's edits. Validate once after all of them."""
        for name, path, record, callbacks in pending:
            with self.trace.deferred(record, len(callbacks)), extension_boundary('defer', name, path):
                for callback in callbacks:
                    callback()

        # Without deferred edits the root renderer already validated the final blocks.
        if not pending:
            return
        # With multiple producers there is no reliable way to attribute a bad
        # shared node to the last callback. Report the document boundary instead.
        name, path, owner = None, self._source, None
        if len(pending) == 1:
            name, path, owner, _ = pending[0]
        try:
            with extension_boundary('defer', name, path):
                validate_document(tree)
                _check_images(tree['blocks'])
        except DiagnosticError as error:
            if owner is not None:
                owner.update(status='failed', error=str(error))
                owner['deferred'].update(status='failed', error=str(error))
            raise

    def render(self, target, *, wrap_part=None, overrides=None, profile=None):
        """Render a source document to Pandoc JSON."""
        def outer(binding, ctx, blocks):
            return wrap_part(ctx, blocks) if binding.outer else blocks

        wrap = outer if wrap_part else None
        parsed = self._parse_document(target, overrides=overrides, profile=profile)
        return self._render_ast(parsed, wrap_part=wrap)

    def _render_metadata(self, tree):
        self._style_defaults(tree)
        meta = tree['meta']
        meta.pop('render-disable-section', None)
        return meta

    def _render_ast(self, parsed, *, wrap_part=None):
        root, tree, plan, containers = parsed
        # A pre-render hook can still introduce a binding after preflight.
        if self._binding_overrides:
            active = {('renderer', root.renderer)}
            active.update(('renderer', b.name) for b in plan.values())
            active.update(('layout', scope.name) for scope in containers.values())
            for kind, name in sorted(self._binding_overrides - active):
                extension_logger(self.notify, progress=self._progress).warning(
                    'Unused override: params.%s.%s has no binding in this document', kind, name)
        meta = self._render_metadata(tree)
        styles = ResolvedStyles(meta.get('docx', {}).get('styles', {}))
        fields = view(meta, 'renderer', root.renderer, Scope(meta.pop('provide', {})), entry=self._entry_params)
        meta.pop('params', None)
        ctx = RendererContext(self._source, tree['blocks'], styles=styles, meta=fields)
        self._rendered = 0
        emit_progress(self._progress, 'work', 'Renderers', current=0, total=len(plan) + 1)
        # Resolve entry-relative inputs once, before the first renderer can copy them.
        _resolve_images(tree['blocks'], root.path.parent)
        try:
            tree['blocks'] = self._invoke_renderer(plan.root, ctx, root.path.parent, plan, containers, wrap_part)
            self.notify("Resolve references and deferred renderers")
            self._finish_deferred(tree, ctx._pending)
        finally:
            ctx._pending.clear()
        tree['meta'] = to_meta(tree['meta'], native=self._native_meta)['c']
        return tree
