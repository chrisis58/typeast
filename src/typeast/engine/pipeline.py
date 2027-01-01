"""Template dispatch and rendering of a single Pandoc document."""

from collections.abc import Callable, Iterable, Iterator, Mapping
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import dataclass, field, replace
import json
import os
from pathlib import Path
from typing import Any, TypeAlias
from urllib.parse import quote, unquote, urlsplit

from .diagnostics import DiagnosticError, extension_boundary
from .docx_options import check_docx_option, check_keys as check_docx_keys
from .execution import Execution, ExecutionTrace, emit_progress, sync_result
from .extensions import HOOK_KINDS, Hook, hook_registration
from .pandoc_io import nodes, pandoc
from .plan import BuildPlan, check_entry_config
from .template import Template
from .source_parameters import LoadedSource, ParameterLoader, SourceView
from .sources import ParsedTree, SourceDiv, classes, source_name, take_source, with_source
from .scopes import Scopes
from .rules import Registration, RuleIndex, TransformPass
from .selectors import Cursor, select
from .metadata import ProfileSelector, build_metadata, merge_metadata, merge_parser_meta, metadata_mapping, same_value, to_meta
from .options import bind_options
from .parameters import namespaces, view
from .providers import Scope, provided
from .styles import ResolvedStyles, StyleRegistry, StyleSet, StyleSpec, explicit_style_keys
from .resources import ResourceDeclarations, image_target, relative_image
from .validation import validate_document


@dataclass
class _SourceContext(Execution):
    template: Template
    resources: ResourceDeclarations = field(kw_only=True, repr=False, compare=False)


class PreParseContext(_SourceContext):
    """One source transformation, before parser dispatch."""


@dataclass
class _ParseSession:
    """State shared by readers and child parsers for one entry only."""

    reference_dirs: dict[int, Path] = field(default_factory=dict)
    _version: tuple[int, ...] | None = None
    _version_source: tuple[str, Path] | None = None

    def observe(self, tree: Mapping[str, Any], *, source: tuple[str, Path] | None = None) -> None:
        """Check API versions within one entry. Only direct Pandoc reads omit the parser source."""
        version = tuple(tree['pandoc-api-version'])
        if self._version is None:
            self._version, self._version_source = version, source
            return
        # Pandoc compares the first two components when reading JSON.
        if version[:2] == self._version[:2]:
            return

        expected = self._version
        context = ''
        if self._version_source is not None:
            if source is None:
                # The reader ran second. Point back to the incompatible parser.
                source = self._version_source
                version, expected = expected, version
            else:
                # With only custom results, either parser could need updating.
                first, origin = self._version_source
                context = f' from parser {first} ({origin})'
        name, path = source or (None, None)
        raise DiagnosticError(
            'invalid_parser_result',
            f'Pandoc API version {list(version)} is incompatible with {list(expected)}{context}.',
            extension=name, path=path, field='pandoc-api-version',
            hint='Use the same Pandoc API major and minor versions. Use ctx.document() for native blocks.')

    def api_version(self) -> list[int]:
        if self._version is None:
            empty = pandoc(('-f', 'native', '-t', 'json'), Path.cwd(), b'[]')
            self._version = tuple(json.loads(empty)['pandoc-api-version'])
        return list(self._version)


@dataclass
class ParserContext(_SourceContext):
    """One parser invocation. Child sources inherit the entry profile and lexical providers."""
    profile: str | None
    _load: Callable = field(repr=False)
    _parse: Callable = field(repr=False)
    _session: _ParseSession = field(repr=False, compare=False)
    _source_path: Path | None = field(default=None, kw_only=True, repr=False, compare=False)

    def document(self, blocks: Iterable[dict[str, Any]] = (), *,
                 meta: Mapping[str, Any] | None = None) -> dict[str, Any]:
        """Build Pandoc JSON from native blocks and tagged metadata, without parsing Markdown.

        Each call returns fresh containers. Nodes are used as supplied and checked
        by the same parser boundary as a hand-built document.
        """
        # A lazy block source may itself parse a child and supply the version.
        content = list(blocks)
        return {'pandoc-api-version': self._session.api_version(),
                'meta': {} if meta is None else dict(meta), 'blocks': content}

    def load_template(self, source: str | Path | Template, *, relative_to: Path | None = None) -> Template:
        """Load a relative path or copy a generated Template without running its build."""
        parent = self.template.path if relative_to is None else relative_to
        path = (parent.parent / (source.path if isinstance(source, Template) else source)).resolve()
        return self._load(path, source)

    def parse(self, template: Template, *, providers: Iterable[Mapping[str, Any]] = ()) -> dict[str, Any]:
        """Parse a child, optionally passing enclosing provide maps from outermost to innermost."""
        layers = tuple(provided({'provide': layer}, template.path) for layer in providers)
        return self._parse(template, layers)


@dataclass
class _AstContext(Execution):
    """Use view for scoped queries before editing the AST. Each callback receives a fresh index."""

    ast: dict
    resource_base: Path
    sources: tuple[SourceDiv, ...] = field(repr=False)
    view: SourceView = field(kw_only=True, repr=False, compare=False)

    _progress: Callable | None = field(default=None, kw_only=True, repr=False, compare=False)

    def select(self, selector: str) -> list[dict[str, Any]]:
        return select(self.ast, selector)

    def advance(self, name: str, current: int, total: int, *, path: Path | None = None) -> None:
        """Report completed work for a bounded AST operation."""
        emit_progress(self._progress, 'work', name, current=current, total=total, path=path)


@dataclass(kw_only=True)
class PostParseContext(_AstContext):
    """Parsed document available to post-parse hooks before validation and rendering."""
    resources: ResourceDeclarations = field(repr=False, compare=False)


class PreRenderContext(_AstContext):
    """Complete parsed document immediately before content rendering."""


def relative_target(target, directory, base):
    url = urlsplit(target)
    if directory == base or not url.path or target.startswith("/"):
        return target
    if url.scheme:
        if url.scheme != 'file' or not relative_image(target):
            return target
        # Rebase file:plot.png with its declaring chapter. Keeping the scheme
        # in urlunsplit would turn a relative filename into a rooted file URI.
        url = url._replace(scheme='')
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
            # A relative file: URI is now a native absolute image target.
            target[0] = url._replace(scheme='', path=image_target(path)).geturl()


def _check_images(blocks: list[dict[str, Any]]) -> None:
    for _, _, target in nodes(blocks, 'Image'):
        if relative_image(target[0]):
            raise DiagnosticError('invalid_ast', f'Transform returned relative image {target[0]!r}',
                                  field='blocks',
                                  hint='Use toolkit.image_target(toolkit.resource_path(__file__, ...)) '
                                       'for a bundled image.')


def _queue_fields(stage):
    return (stage, 'pre-publish-append') if stage == 'pre-publish' else (stage,)


_ParameterCheck: TypeAlias = Callable[[tuple[str, ...], dict[str, Any], Path], object]


class RenderPipeline:
    """Parse one document, resolve selectors and execute rules with build-local state."""

    _tree_type = ParsedTree
    _resource_dependencies: dict[tuple[Path, Path], None]

    def __init__(self, *handlers: Callable[..., Any] | StyleSet, progress: Callable[[str], object] | None = None,
                 default_parser: str | None = None, parameter_loader: ParameterLoader | None = None) -> None:
        self.parameter_loader = parameter_loader if parameter_loader is not None else ParameterLoader()
        self._default_parser = default_parser
        self._plugin_source, self._plugin_order = 'python', 0
        self.rules: tuple[Registration, ...] = ()
        self._progress = progress
        self.parsers: dict[str, Callable[[ParserContext], dict]] = {}
        self._hooks: dict[str, Hook] = {}
        self.skip_hooks = ()
        self._styles = StyleRegistry()
        self._parameter_checks: list[tuple[_ParameterCheck, str | None]] = []
        self._reset_execution()
        self.register(*handlers)

    @property
    def build_profile(self) -> str | ProfileSelector | None:
        """The requested profile, independent of the last resolved entry."""
        return self.parameter_loader.profile

    @build_profile.setter
    def build_profile(self, profile: str | ProfileSelector | None) -> None:
        self.parameter_loader = replace(self.parameter_loader, profile=profile)

    @property
    def default_parser(self) -> str | None:
        if self._default_parser is None and len(self.parsers) == 1:
            return next(iter(self.parsers))
        return self._default_parser

    @property
    def skip_hooks(self) -> tuple[str, ...]:
        return self._skip_hooks

    @skip_hooks.setter
    def skip_hooks(self, names: Iterable[str]) -> None:
        if isinstance(names, (str, bytes)):
            raise TypeError('skip_hooks must contain hook names, e.g. {"name"}')
        self._skip_hooks = tuple(names)

    def _reset_execution(self):
        self.trace = ExecutionTrace(self.notify, progress=self._progress)
        self.planned_layouts = []
        self.state = {}
        self.scopes = self.layout_plan = None
        self.parts = []
        self._parse_session = _ParseSession()
        self._resource_dependencies = {}
        self.effective_profile = None
        self._entry_build = {}
        self._rule_overrides = set()
        self._style_rules = set()
        self._style_keys = set()

    def notify(self, message: str) -> None:
        """Report work through an optional callback; library use is silent by default."""
        if self._progress is not None:
            self._progress(message)

    def register(self, *handlers: Callable[..., Any] | StyleSet,
                 styles: Iterable[StyleSpec | StyleSet] = ()) -> None:
        """Atomically add declarations. Re-registering the same rule is idempotent."""
        parsers, hooks = self.parsers.copy(), self._hooks.copy()
        rules, registry = list(self.rules), self._styles.copy()
        # Parameters are addressed by stage and name, independent of plugin and selector.
        registered = {r.identifier: r for r in rules}
        registry.add(styles)
        for handler in handlers:
            if isinstance(handler, StyleSet):
                registry.add((handler,))
                continue
            declaration = getattr(handler, '__typeast_rule__', None)
            if declaration is not None:
                rule = Registration(declaration, handler, self._plugin_source, self._plugin_order)
                stage, name = declaration.stage, declaration.name
                previous = registered.get(rule.identifier)
                if previous is not None:
                    if previous.matches_callback(handler):
                        continue
                    owner = previous.source
                    sources = owner if owner == rule.source else f'{owner} and {rule.source}'
                    raise DiagnosticError('duplicate_rule', f'Duplicate renderer {rule.identifier!r} in {sources}',
                                          field=f'params.{stage}.{name}',
                                          hint='Use distinct names within each stage. Share a key to override a rule.')
                registered[rule.identifier] = rule
                registry.add(declaration.styles, (rule.identifier,))
                rules.append(rule)
                continue
            declaration = getattr(handler, '__typeast_parser__', None)
            if declaration is not None:
                if declaration.name in parsers:
                    raise ValueError(f'duplicate parser {declaration.name!r}')
                parsers[declaration.name] = handler
                continue
            step = hook_registration(handler)
            if step is None:
                raise ValueError(f'{handler!r}: expected a parser, rule, style set or hook')
            previous = hooks.get(step.name)
            if previous is not None:
                raise ValueError(f'duplicate lifecycle hook {step.name!r} in {previous.stage} and {step.stage}')
            hooks[step.name] = step
        docx_keys = frozenset(key for rule in rules for key in rule.declaration.docx_keys)
        self.cli_options = bind_options(parsers, rules, hooks)
        self._docx_keys = docx_keys
        self.parsers, self._hooks = parsers, hooks
        self.rules, self._styles = tuple(rules), registry
        self._index = RuleIndex(rules)

    @contextmanager
    def plugin(self, source: str, order: int) -> Iterator[None]:
        """Group registrations from one plugin, in host-declared order."""
        previous = self._plugin_source, self._plugin_order
        self._plugin_source, self._plugin_order = source, order
        try:
            yield
        finally:
            self._plugin_source, self._plugin_order = previous

    def _validate_extensions(self):
        name = self.default_parser
        if name is not None and (not isinstance(name, str) or name not in self.parsers):
            raise DiagnosticError('unknown_parser', f'Unknown default parser: {name!r}', field='parser')

    def register_parameter_check(self, callback: _ParameterCheck, *,
                                 root_layout: Callable[..., Any] | None = None) -> None:
        """Check each source occurrence, optionally only while a root layout wins."""
        if not callable(callback):
            raise TypeError('parameter check must be callable')
        owner = None
        if root_layout is not None:
            owner = next((r.identifier for r in self.rules if r.declaration.stage == 'layout'
                          and r.matches_callback(root_layout) and Cursor({}).matches(r.declaration.selector)), None)
            if owner is None:
                raise ValueError('root_layout must be a registered layout that matches :root')
        self._parameter_checks.append((callback, owner))

    def validate_parameters(self, source: LoadedSource | str | Path, params: dict | None = None) -> None:
        """Validate one loaded source or an already resolved (path, params) declaration.

        No file reads, parser dispatch, AST traversal or queue execution. Each
        parameter check receives its own values so it cannot change a later run.
        """
        if isinstance(source, LoadedSource):
            if params is not None:
                raise TypeError('A LoadedSource already has parameters')
            try:
                self._validate_source_settings(source)
            except DiagnosticError as error:
                error.at(source.path)
                raise
            params = source.params.copy()
            path = take_source(params, source.path)
        else:
            if not isinstance(params, dict):
                raise TypeError('Pass a LoadedSource or a path and its resolved parameter mapping')
            path = Path(source)

        names = tuple(classes(params, path))
        if 'docx' in params:
            options = params['docx']
            with self._parameter_check(path):
                check_docx_keys(options, path, self._docx_keys)
            if isinstance(options, dict):
                for key, value in options.items():
                    with self._parameter_check(path):
                        check_docx_option(key, value, path)
        for check, owner in self._parameter_checks:
            if owner is not None and owner not in self._index.root_layouts:
                continue
            name = getattr(check, '__qualname__', type(check).__name__)
            with self._parameter_check(path, name):
                sync_result(check(names, deepcopy(params), path), 'Parameter check')

    @contextmanager
    def _parameter_check(self, path, name=None):
        try:
            with extension_boundary('parameter-check', name, path):
                yield
        except DiagnosticError as error:
            self._diagnose(error)

    def _validate_source_settings(self, source):
        # A build already resolved these declarations when loading the entry.
        # A standalone validation has no live queue to consume or update.
        if source.parser is not None:
            self._require_parser(source.parser, source.path)
        self._ast_queues(source)

    def _ast_queues(self, entry):
        """Bind the entry's queues before any source or AST callback runs."""
        build = build_metadata(entry.params, entry.path)
        try:
            return {stage: self._queue_steps(stage, build.get(stage, []))
                    for stage in ('pre-parse', 'post-parse', 'pre-render')}
        except DiagnosticError as error:
            raise error.at(entry.path)

    def register_styles(self, *specs: StyleSet | StyleSpec) -> None:
        registry = self._styles.copy()
        registry.add(specs)
        self._styles = registry

    @property
    def active_style_sets(self) -> list[str]:
        return self._styles.active_names(self._style_rules, self._style_keys)

    def _style_defaults(self, tree, *, apply=True):
        styles = self._styles.metadata(self._style_rules, self.active_style_sets)
        docx = metadata_mapping(tree['meta'].get('docx', {}), 'docx')
        overrides = metadata_mapping(docx.get('styles', {}), 'docx.styles')
        resolved = merge_metadata(styles, overrides, path=('docx', 'styles'))
        self.resolved_styles = ResolvedStyles(resolved)
        if apply and styles:
            tree['meta']['docx'] = {**docx, 'styles': resolved}

    def _diagnose(self, error, *, conflict=False):
        """Builds stop immediately. A planner may collect independent findings."""
        raise error

    def _bind_hooks(self, stage, names, *, field=None):
        for name in names:
            try:
                if not isinstance(name, str):
                    raise DiagnosticError('invalid_queue', f'build.{stage}: Unknown preprocessor: {name!r}',
                                          hint='Use a YAML list of hook names.')
                step = self._require_hook(stage, name)
            except DiagnosticError as error:
                error.field = f'build.{field or stage}'
                self._diagnose(error)
                continue
            yield step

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

    def _load(self, source, *, child=False, overrides=None, profile=None):
        """Load shared parameters, then select the extensions for this run."""
        path = source.path if isinstance(source, Template) else source
        self.notify(f"Read template: {path}")
        if child:
            loaded = self.parameter_loader.load_child(source, profile=self.effective_profile)
        else:
            loaded = self.parameter_loader.load(source, profile=profile, overrides=overrides)
        template = loaded._as_template()
        try:
            if not child:
                self.effective_profile = loaded.profile
                namespaces(template.params, template.path)
                self._select_runtime(template, overrides)
            return self.resolve_template(template)
        except DiagnosticError as error:
            error.at(path)
            raise

    def resolve_template(self, template: Template) -> Template:
        """Resolve structural fields after profile selection."""
        resolved = self._resolve_names(template)
        emit_progress(self._progress, 'template', template.path.name, path=template.path)
        return resolved

    def _resolve_names(self, template):
        classes(template.params, template.path)
        if template.parser is None:
            template.parser = self.default_parser
        self._require_parser(template.parser, template.path)
        return template

    def _require_parser(self, name, path):
        if name is None:
            raise DiagnosticError('missing_parser', 'Select a parser or set default_parser on the pipeline',
                                  field='parser', path=path)
        if not isinstance(name, str) or not name.strip():
            raise DiagnosticError('invalid_parser', 'parser must be a nonempty name',
                                  field='parser', path=path)
        if name not in self.parsers:
            raise DiagnosticError('unknown_parser', f'Unknown parser: {name!r}', field='parser', path=path,
                                  hint='List registered parsers with typeast inspect parsers.')

    def _select_runtime(self, template, overrides):
        """Check explicitly targeted extensions before running any callbacks."""
        owners = {'parser': self.parsers, 'hook': self._hooks}
        for stage in ('transform', 'write', 'layout'):
            owners[stage] = {r.declaration.name for r in self.rules if r.declaration.stage == stage}
        overrides = overrides or {}
        profile = overrides.get('profiles', {}).get(self.effective_profile, {})
        requested = set()
        # Only explicit runtime values require registration. Presets can supply
        # defaults shared by several workspaces with different plugin sets.
        for source in (profile, overrides):
            for kind, entries in namespaces(source, template.path).items():
                for name in entries:
                    if name not in owners[kind]:
                        self._diagnose(DiagnosticError(f'unknown_{kind}', f'Unknown {kind}: {name!r}',
                                                       path=template.path, field=f'params.{kind}.{name}',
                                                       hint='List installed extensions with typeast inspect.'))
                        continue
                    if kind == 'hook':
                        requested.add(name)
                    elif kind in ('transform', 'write', 'layout'):
                        self._rule_overrides.add((kind, name))
        if not self.skip_hooks and not requested:
            return
        build = build_metadata(template.params, template.path)
        for name in self.skip_hooks:
            if not isinstance(name, str) or name not in self._hooks:
                self._diagnose(DiagnosticError('unknown_hook', f'Unknown hook to skip: {name!r}',
                                               path=template.path, field='skip_hooks'))
                continue
            stage = self._hooks[name].stage
            for key in _queue_fields(stage):
                if isinstance(build.get(key), list):
                    build[key] = [item for item in build[key] if item != name]

        # YAML can keep defaults for inactive hooks. An explicit runtime request
        # must have an owner in this build so mistakes fail before any callbacks.
        for name in sorted(requested):
            step = self._hooks[name]
            if not any(isinstance(build.get(key), list) and name in build[key]
                       for key in _queue_fields(step.stage)):
                self._diagnose(DiagnosticError(
                    'inactive_hook', f'{name} is not scheduled in build.{step.stage}', path=template.path,
                    field=f'params.hook.{name}', hint=f'Schedule {name!r} in build.{step.stage} or remove the override.'))

    def _hook_meta(self, name, fields, path):
        return view(fields, 'hook', name, Scope(provided(fields, path)), entry=namespaces(fields, path))

    def _scan(self, tree, *, resolve_resources=False, previous=None):
        plan = Scopes(tree, tree.source_path, tree.profile, previous=previous)
        if resolve_resources:
            for frame in plan.frames.values():
                if frame.kind in ('Image', 'Link'):
                    target = frame.node['c'][2]
                    origin = self._parse_session.reference_dirs.get(id(target), frame.path.parent)
                    target[0] = relative_target(target[0], origin, tree.path.parent)
        return plan

    def _plan_rules(self, scopes, stages, *, ast_stage):
        from .layouts import LayoutPlan
        from .tracking import validate_target

        self.scopes = scopes
        self.parts = [dict(path=str(f.path),
                           classes=list(f.node['c'][0][1] if f.parent else f.fields.values.get('classes', [])),
                           id=f.node['c'][0][0] if f.parent else '')
                      for f in scopes.frames.values() if not f.parent or isinstance(f.node, SourceDiv)]
        self._style_keys = set(explicit_style_keys(scopes.root.fields.values))
        self.layout_plan = LayoutPlan(self, scopes) if 'layout' in stages else None

        def report(frame, error, *, conflict=False, key=None, when=None):
            error.at(frame.path)
            matched = ('transform',) if error.stage == 'transform' else stages
            error.match = dict(ast_stage=ast_stage, **self._index.explain(frame, matched))
            if key is not None:
                error.match['key'] = key
            if when is not None:
                error.match['when'] = when
            self._diagnose(error, conflict=conflict)

        for frame in scopes.frames.values():
            self._index.resolve(frame, stages, report=report)
            if not (frame.rules or frame.section_mark or isinstance(frame.node, SourceDiv)):
                continue
            for phase, rules in frame.rules.items():
                self._style_rules.update(rule.identifier for rule in rules)
                if phase == 'write':
                    try:
                        validate_target(frame)
                    except DiagnosticError as error:
                        report(frame, error)
            if self.layout_plan:
                self.layout_plan.add(frame, report)
        if self.layout_plan:
            self.planned_layouts = self.layout_plan.describe()

    @staticmethod
    def _declarations(parsed):
        tree, scopes = parsed
        yield id(tree), scopes.root.path, tree['meta']
        for source in scopes.sources:
            yield id(source), source.source_path, source.params

    def _validate_declarations(self, parsed, previous=None):
        for key, path, params in self._declarations(parsed):
            if previous and key in previous:
                old_path, old_params = previous[key]
                if path == old_path and same_value(params, old_params):
                    continue
            try:
                self.validate_parameters(path, params)
            except DiagnosticError as error:
                self._diagnose(error.at(path))

    def _load_input(self, path, source):
        child = replace(source, path=path) if isinstance(source, Template) else path
        return self._load(child, child=True)

    def _check_entry_config(self, params, path, stage, name, *, child=False):
        check_entry_config(params, path, stage, name, {} if child else self._entry_build)
        # Source callbacks can edit the template directly. Diagnose a bad edit
        # before the next extension reads it. AST hooks are rescanned immediately.
        if stage in ('pre-parse', 'parser'):
            namespaces(params, path)
            provided(params, path)

    def _prepare_source(self, template, steps):
        try:
            build = build_metadata(template.params, template.path)
            declared = build.pop("pre-parse", [])
            if steps is None:  # Direct parser output only needs source hooks.
                steps = self._queue_steps("pre-parse", declared)
            self._entry_build = deepcopy(build)
            if not build:
                template.params.pop("build", None)
            for name, prepare in steps:
                with extension_boundary('pre-parse', name, template.path), self.trace.run('pre-parse', name) as run:
                    meta = self._hook_meta(name, template.params, template.path)
                    resources = ResourceDeclarations(template.path, self._resource_dependencies)
                    ctx = PreParseContext(template, resources=resources, meta=meta, **run.context(template.path))
                    result = sync_result(prepare(ctx))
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

    def _parse_input(self, template, parents=(), scope=None, *, entry=None):
        path = template.path.resolve()
        if path in parents:
            raise DiagnosticError.template_cycle((*parents, path))
        name = self._resolve_names(template).parser
        with (extension_boundary('parser', name, path),
              self.trace.parser(name, source=source_name(path, self._source.parent)) as run):
            options = namespaces(template.params, path)
            if not parents:
                entry = options
            scope = (scope or Scope()).child(provided(template.params, path))
            meta = view(template.params, 'parser', name, scope, entry=entry,
                        local=options if parents else None)

            def parse_child(child, providers):
                parsed, _ = self._parse_input(child, (*parents, path), scope.child(*providers), entry=entry)
                return parsed

            ctx = ParserContext(template, self.effective_profile, self._load_input, parse_child,
                                self._parse_session,
                                _source_path=None if parents else self._source,
                                resources=ResourceDeclarations(path, self._resource_dependencies),
                                meta=meta, **run.context(path))
            structural = {'parser': name, 'path': template.path}
            tree = sync_result(self.parsers[name](ctx))
            for field, expected in structural.items():
                if getattr(template, field) != expected:
                    raise DiagnosticError('frozen_entry_config', f'Parser {name!r} changed {field} after loading',
                                          field=field, hint='Choose the source and its handlers before parsing.')
            self._check_entry_config(template.params, path, 'parser', name, child=bool(parents))
            validate_document(tree, native=True)
            retained = merge_parser_meta(template.params, tree['meta'])
            self._parse_session.observe(tree, source=(name, path))
            return tree, retained

    def _queue_steps(self, stage, queue):
        """Resolve names without consuming a live queue or recording an inspection plan."""
        if not isinstance(queue, list):
            self._diagnose(DiagnosticError("invalid_queue", f"build.{stage} must be a list of names",
                                            field=f"build.{stage}", hint="Use a YAML list of hook names."))
            return []

        return [(step.name, step.callback) for step in self._bind_hooks(stage, queue)]

    def _apply_ast_steps(self, stage, steps, parsed: tuple[ParsedTree, Scopes]):
        tree, plan = parsed
        for name, prepare in steps:
            with extension_boundary(stage, name, tree.path), self.trace.run(stage, name) as run:
                options = dict(meta=plan.root.fields.metadata('hook', name), **run.context(tree.path),
                               view=plan.view, _progress=self._progress)
                ctx: _AstContext
                if stage == 'post-parse':
                    ctx = PostParseContext(tree, tree.path.parent, tuple(plan.sources), **options,
                                           resources=ResourceDeclarations(tree.path, self._resource_dependencies))
                else:
                    ctx = PreRenderContext(tree, tree.path.parent, tuple(plan.sources), **options)
                if sync_result(prepare(ctx)) is not None or ctx.ast is not tree:
                    raise DiagnosticError('invalid_ast', 'AST hooks must edit ctx.ast in place and return None',
                                          field='ast', hint='Edit ctx.ast["blocks"] or ctx.ast["meta"] directly.')
                validate_document(tree)
                self._check_entry_config(tree['meta'], tree.path, stage, name)
                # Rescan here so the next callback sees updated source boundaries.
                plan = self._scan(tree)
        return tree, plan

    def _prepare_render(self, tree: ParsedTree, scopes: Scopes | None = None):
        """Bind the saved declarations to this run. Never rerun source or post-parse hooks."""
        if scopes is None:
            self._source = tree.source_path
            self.effective_profile = tree.profile
            self._entry_build = tree.plan.settings()
            scopes = self._scan(tree)
            self._validate_declarations((tree, scopes))
        parsed = tree, scopes
        if tree.plan.pre_render:
            try:
                steps = self._queue_steps('pre-render', list(tree.plan.pre_render))
            except DiagnosticError as error:
                raise error.at(tree.path)
            # Check only declarations changed by pre-render.
            previous = {key: (path, deepcopy(params)) for key, path, params in self._declarations(parsed)}
            parsed = self._apply_ast_steps('pre-render', steps, parsed)
        self.trace.ast_steps.append('pre-render')
        if tree.plan.pre_render:
            self._validate_declarations(parsed, previous)
        self._plan_rules(parsed[1], ('transform',), ast_stage='pre-render')
        return parsed

    def _load_entry(self, target, *, overrides=None, profile=None):
        self._reset_execution()
        self._validate_extensions()
        return self._load(Path(target).resolve(), overrides=overrides, profile=profile)

    def _load_for_build(self, target, *, overrides=None, profile=None):
        root = self._load_entry(target, overrides=overrides, profile=profile)
        queues = self._ast_queues(root)
        plan = BuildPlan.capture(self.effective_profile, build_metadata(root.params, root.path),
                                 (name for name, _ in queues['pre-render']), self._rule_overrides)
        return root, queues, plan

    def _parse_document(self, target, *, overrides=None, profile=None):
        loaded = self._load_for_build(target, overrides=overrides, profile=profile)
        return self._parse_loaded_template(*loaded)

    def _parse_loaded_template(self, root, queues, plan):
        """Complete PARSE without selecting rules against an intermediate tree."""
        tree, scopes = self._parse_source(root, queues['pre-parse'], plan=plan)
        build = build_metadata(tree['meta'], tree.path)
        build.pop('post-parse', None)
        build.pop('pre-render', None)
        if not build:
            tree['meta'].pop('build', None)
        self._entry_build = plan.settings()
        parsed = self._apply_ast_steps('post-parse', queues['post-parse'], (tree, scopes))
        self.trace.ast_steps.append('post-parse')
        self._validate_declarations(parsed)
        return parsed

    def _parse_source(self, root, steps=None, *, plan=None):
        """Run the entry source hooks and parser. Only the parser assembles children."""
        root = self._prepare_source(root, steps)
        self.trace.ast_steps.append('pre-parse')
        self._source = take_source(root.params, root.path)
        raw, retained = self._parse_input(root)
        native = {'t': 'MetaMap', 'c': retained} if retained else None
        tree = self._tree_type(raw, path=root.path, source_path=self._source, parser=root.parser,
                               native_meta=native, plan=plan or BuildPlan(self.effective_profile))
        tree['meta'] = root.params
        if names := classes(root.params, root.path):
            attr = ['', names, []]
            tree['blocks'] = [dict(t='Div', c=[attr, tree['blocks']])]
        scopes = self._scan(tree, resolve_resources=True)
        self._parse_session.reference_dirs.clear()
        self.trace.ast_steps.append('parse')
        return tree, scopes

    def parse(self, target: str | Path, *, source_base: str | Path | None = None,
              overrides: Mapping | None = None, profile: str | ProfileSelector | None = None) -> dict[str, Any]:
        """Return Pandoc JSON after source hooks and parsing, before AST hooks and rendering."""
        entry = self._load_entry(target, overrides=overrides, profile=profile)
        tree, _ = self._parse_source(entry)
        base = Path(source_base).resolve() if source_base else Path(target).resolve().parent
        meta = with_source(tree['meta'], source_name(tree.source_path, base))
        tree['meta'] = to_meta(meta, native=tree.native_meta)['c']
        return dict(tree)

    def render(self, target: str | Path, *, overrides: Mapping | None = None,
               profile: str | ProfileSelector | None = None) -> dict[str, Any]:
        """Return the transformed Pandoc document without invoking any DOCX callbacks."""
        tree, scopes = self._parse_document(target, overrides=overrides, profile=profile)
        return dict(self._render_ast(self._prepare_render(tree, scopes)))

    def _render_metadata(self, tree):
        self._style_defaults(tree)
        return tree['meta']

    def _finalize_layout_plan(self, scopes):
        self.layout_plan.validate_ranges(scopes.root.node['blocks'])
        self.layout_plan.collect_exports(scopes)

    check_images = staticmethod(_check_images)

    def _render_ast(self, parsed):
        tree, scopes = parsed
        _resolve_images(tree['blocks'], tree.path.parent)
        self._style_defaults(tree, apply=False)
        TransformPass(self).run()
        validate_document(tree)
        _check_images(tree['blocks'])
        self._check_entry_config(tree['meta'], tree.path, 'transform', 'document')
        final = self._scan(tree, previous=scopes)
        self._plan_rules(final, ('write', 'layout'), ast_stage='final')
        self._finalize_layout_plan(final)
        active = {(r.declaration.stage, r.declaration.name) for r in self.rules if r.identifier in self._style_rules}
        for kind, name in sorted(tree.plan.rule_overrides - active):
            field = f'params.{kind}.{name}'
            self.trace.on_warning(DiagnosticError(
                'unused_override', f'Unused override: {field} has no match in this document',
                path=tree.path, stage='render', field=field,
                hint='Check the selector or omit this override for the current document.'))
        meta = self._render_metadata(tree).copy()
        meta.pop('provide', None)
        meta.pop('params', None)
        meta.pop('classes', None)
        tree['meta'] = to_meta(meta, native=tree.native_meta)['c']
        return tree
