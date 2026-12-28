"""Template dispatch and rendering of a single Pandoc document."""

from collections.abc import Callable
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import dataclass, field, replace
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from urllib.parse import quote, unquote, urlsplit

from .diagnostics import DiagnosticError, extension_boundary
from .execution import Execution, ExecutionTrace, emit_progress, extension_logger
from .extensions import HOOK_KINDS, hook_registration
from .html_blocks import normalize_col_tags, normalize_html_blocks
from .html_images import normalize_html_images
from .sources import SourceDiv, classes, source_name, take_source, with_source
from .scopes import Scopes
from .rules import Registration, RuleIndex, TransformPass
from .selectors import select
from .metadata import (build_metadata, local_parameters,
                       merge_metadata, merge_parser_meta, metadata_mapping, resolve_metadata_includes, resolve_profile,
                       same_value, to_meta, yaml_mapping)
from .options import bind_options
from .parameters import namespaces, view
from .providers import Scope, provided
from .styles import ResolvedStyles, StyleRegistry, StyleSet, explicit_style_keys
from .resources import image_target, relative_image
from .validation import validate_document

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
    params: dict  # YAML values, excluding the parser field
    body: str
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
        classes(meta, path)
        if 'parser' in meta and (not isinstance(meta['parser'], str) or not meta['parser'].strip()):
            raise DiagnosticError('invalid_parser', 'parser must be a nonempty name', field='parser', path=path)
        parser = meta.pop('parser', None)
        return cls(path, meta, text[header.end():] if header else text, parser=parser)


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
    """One Pandoc tree and per-occurrence source metadata."""

    ast: dict
    resource_base: Path
    sources: tuple = field(repr=False)

    _progress: Callable | None = field(default=None, kw_only=True, repr=False, compare=False)

    def select(self, selector):
        return select(self.ast, selector)

    def advance(self, name, current, total, *, path=None):
        """Report completed work for a bounded AST operation."""
        emit_progress(self._progress, 'work', name, current=current, total=total, path=path)


class PostParseContext(_AstContext):
    """Parsed document available to post-parse hooks before validation and rendering."""


class PreRenderContext(_AstContext):
    """Complete parsed document immediately before content rendering."""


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
            raise DiagnosticError('invalid_ast', f'Transform returned relative image {target[0]!r}',
                                  field='blocks', hint='Use image_target(resource_path(__file__, ...)) for a bundled image.')


def _queue_fields(stage):
    return (stage, 'pre-publish-append') if stage == 'pre-publish' else (stage,)


class RenderPipeline:
    """Parse one document, resolve selectors and execute rules with build-local state."""

    def __init__(self, *handlers, progress=None, default_parser=None):
        self._default_parser = default_parser
        self._plugin_source, self._plugin_order = 'python', 0
        self.rules = ()
        self._progress = progress
        self.build_profile = None  # Requested by the caller, independent of the last entry.
        self.parsers = {}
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
    def skip_hooks(self):
        return self._skip_hooks

    @skip_hooks.setter
    def skip_hooks(self, names):
        if isinstance(names, (str, bytes)):
            raise TypeError('skip_hooks must contain hook names, e.g. {"name"}')
        self._skip_hooks = tuple(names)

    def _reset_execution(self):
        self.trace = ExecutionTrace(self.notify, progress=self._progress)
        self.planned_layouts = []
        self.state = {}
        self.scopes = self.layout_plan = None
        self.parts = []
        self._reference_dirs = {}
        self.effective_profile = None
        self._entry_build = {}
        self._entry_params = {}
        self._native_meta = None
        self._rule_overrides = set()
        self._style_rules = set()
        self._style_keys = set()

    def notify(self, message):
        """Report work through an optional callback; library use is silent by default."""
        if self._progress is not None:
            self._progress(message)

    def register(self, *handlers, styles=()):
        """Atomically add declarations. Re-registering the same rule is idempotent."""
        parsers, hooks = self.parsers.copy(), self._hooks.copy()
        inputs, rules, registry = self.input_providers.copy(), list(self.rules), self._styles.copy()
        registry.add(styles)
        for handler in handlers:
            if isinstance(handler, StyleSet):
                registry.add((handler,))
                continue
            declaration = getattr(handler, '__typeast_rule__', None)
            if declaration is not None:
                if any(r.callback == handler for r in rules):
                    continue
                rule = Registration(declaration, handler, self._plugin_source, self._plugin_order)
                if any(r.identifier == rule.identifier for r in rules):
                    raise ValueError(f'duplicate {declaration.stage} rule {declaration.name!r} in {rule.source}')
                registry.add(declaration.styles, (rule.identifier,))
                rules.append(rule)
                continue
            provider = getattr(handler, '__typeast_input__', None)
            if provider is not None:
                if provider.name in inputs:
                    raise ValueError(f'duplicate input provider {provider.name!r}')
                inputs[provider.name] = handler
                continue
            declaration = getattr(handler, '__typeast_parser__', None)
            if declaration is not None:
                if declaration.name in parsers:
                    raise ValueError(f'duplicate parser {declaration.name!r}')
                parsers[declaration.name] = handler
                continue
            step = hook_registration(handler)
            if step is None:
                raise ValueError(f'{handler!r}: expected a parser, rule, input provider, style set or hook')
            previous = hooks.get(step.name)
            if previous is not None:
                raise ValueError(f'duplicate lifecycle hook {step.name!r} in {previous.stage} and {step.stage}')
            hooks[step.name] = step
        self.cli_options = bind_options(parsers, rules, hooks)
        self.input_providers, self.parsers, self._hooks = inputs, parsers, hooks
        self.rules, self._styles = tuple(rules), registry
        self._index = RuleIndex(rules)

    @contextmanager
    def plugin(self, source, order):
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

    def register_parameter_check(self, callback):
        """Validate each source occurrence with its classes, effective fields and path."""
        if not callable(callback):
            raise TypeError('parameter check must be callable')
        self._parameter_checks.append(callback)

    def register_styles(self, *specs):
        registry = self._styles.copy()
        registry.add(specs)
        self._styles = registry

    @property
    def active_style_sets(self):
        return self._styles.active_names(self._style_rules, self._style_keys)

    def _style_defaults(self, tree, *, apply=True):
        styles = self._styles.metadata(self._style_rules, self.active_style_sets)
        docx = metadata_mapping(tree['meta'].get('docx', {}), 'docx')
        overrides = metadata_mapping(docx.get('styles', {}), 'docx.styles')
        resolved = merge_metadata(styles, overrides, path=('docx', 'styles'))
        self.resolved_styles = ResolvedStyles(resolved)
        if apply and styles:
            tree['meta']['docx'] = {**docx, 'styles': resolved}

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
        """Load the a template and select its parser."""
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
        # parameters survive inclusion.
        return local_parameters(params, self.effective_profile, path)

    def resolve_template(self, template):
        """Resolve structural fields after profile selection."""
        if 'parser' in template.params:
            template.parser = template.params.pop('parser')
            if template.parser is None:
                raise DiagnosticError('invalid_parser', 'parser must be a nonempty name',
                                      field='parser', path=template.path)
        resolved = self._resolve_names(template)
        emit_progress(self._progress, 'template', template.path.name, path=template.path)
        return resolved

    def _resolve_names(self, template):
        classes(template.params, template.path)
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
        return template

    def _select_runtime(self, template, overrides, *, excluded=()):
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
                        raise DiagnosticError(f'unknown_{kind}', f'Unknown {kind}: {name!r}', path=template.path,
                                              field=f'params.{kind}.{name}',
                                              hint='List installed extensions with typeast inspect.')
                    if kind == 'hook':
                        requested.add(name)
                    elif kind in ('transform', 'write', 'layout'):
                        self._rule_overrides.add((kind, name))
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
        return template

    def _hook_meta(self, name, fields, path):
        return view(fields, 'hook', name, Scope(provided(fields, path)), entry=namespaces(fields, path))

    def _scan(self, root, tree, *, resolve_resources=False, previous=None):
        plan = Scopes(tree, self._source, self.effective_profile, previous=previous)
        if resolve_resources:
            for frame in plan.frames.values():
                if frame.kind in ('Image', 'Link'):
                    target = frame.node['c'][2]
                    origin = self._reference_dirs.get(id(target), frame.path.parent)
                    target[0] = relative_target(target[0], origin, root.path.parent)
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
        for frame in scopes.frames.values():
            try:
                self._index.resolve(frame, stages)
                if not frame.rules and not isinstance(frame.node, SourceDiv):
                    continue
                for phase, rules in frame.rules.items():
                    self._style_rules.update(rule.identifier for rule in rules)
                    if phase == 'write':
                        validate_target(frame)
                if self.layout_plan:
                    self.layout_plan.add(frame)
            except DiagnosticError as error:
                error.at(frame.path)
                error.match = dict(ast_stage=ast_stage, **self._index.explain(frame, stages))
                raise
        if self.layout_plan:
            self.planned_layouts = self.layout_plan.describe()

    def _validate_rules(self, parsed, *, preview=False):
        root, tree, scopes = parsed
        for source in (root, *scopes.sources):
            path = source.path if isinstance(source, Template) else source.source_path
            for check in self._parameter_checks:
                with extension_boundary('parameter-check', getattr(check, '__qualname__', type(check).__name__), path):
                    check(tuple(source.params.get('classes', ())), source.params, path)
        self._plan_rules(scopes, ('transform', 'write', 'layout') if preview else ('transform',),
                         ast_stage='post-parse' if preview else 'pre-render')
        return parsed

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
                                  hint='Set build options and profiles on the source entry before parsing.')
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
                                self._reference_dirs,
                                meta=meta, log=run.log, report=run.report)
            structural = {'parser': name, 'path': template.path}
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
        root, tree, plan = parsed
        context_type = {'post-parse': PostParseContext, 'pre-render': PreRenderContext}[stage]
        for name, prepare in steps:
            with extension_boundary(stage, name, root.path), self.trace.run(stage, name) as run:
                meta = self._hook_meta(name, tree['meta'], root.path)
                ctx = context_type(tree, root.path.parent, tuple(plan.sources), meta=meta, log=run.log, report=run.report,
                                   _progress=self._progress)
                if prepare(ctx) is not None or ctx.ast is not tree:
                    raise DiagnosticError('invalid_ast', 'AST hooks must edit ctx.ast in place and return None',
                                          field='ast', hint='Edit ctx.ast["blocks"] or ctx.ast["meta"] directly.')
                validate_document(tree)
                self._check_entry_config(tree['meta'], root.path, stage, name)
                root.params = tree['meta']
                # Rebuild inside this hook's trace. The next consumer can use
                # this plan until another callback has had access to the AST.
                plan = self._scan(root, tree)
        return root, tree, plan

    def _prepare_render(self, parsed, steps):
        parsed = self._apply_ast_steps('pre-render', steps, parsed)
        return self._validate_rules(parsed)

    def _load_entry(self, target, *, overrides=None, profile=None):
        self._reset_execution()
        self._validate_extensions()
        return self._load(Path(target).resolve(), overrides=overrides, profile=profile)

    def _parse_document(self, target, *, overrides=None, profile=None, run_pre_render=True):
        root = self._load_entry(target, overrides=overrides, profile=profile)
        parsed, steps = self._parse_loaded_template(root)
        if run_pre_render:
            return self._prepare_render(parsed, steps)
        return self._validate_rules(parsed, preview=True)

    def _parse_loaded_template(self, root):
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
        parsed = self._apply_ast_steps('post-parse', ast_steps['post-parse'], parsed)
        return parsed, ast_steps['pre-render']

    def _parse_source(self, root):
        """Run the entry source hooks and parser. Only the parser assembles children."""
        root = self._prepare_source(root)
        self._source = take_source(root.params, root.path)
        tree = self._parse_input(root)
        tree['meta'] = root.params
        if names := classes(root.params, root.path):
            attr = ['', names, []]
            tree['blocks'] = [dict(t='Div', c=[attr, tree['blocks']])]
        plan = self._scan(root, tree, resolve_resources=True)
        self._reference_dirs.clear()
        return root, tree, plan

    def parse(self, target, *, source_base=None, overrides=None, profile=None):
        """Return Pandoc JSON after source hooks and parsing, before AST hooks and rendering."""
        entry = self._load_entry(target, overrides=overrides, profile=profile)
        root, tree, _ = self._parse_source(entry)
        base = Path(source_base).resolve() if source_base else Path(target).resolve().parent
        meta = with_source(tree['meta'], source_name(self._source, base))
        tree['meta'] = to_meta(meta, native=self._native_meta)['c']
        return tree

    def render(self, target, *, overrides=None, profile=None):
        """Return the transformed Pandoc document without invoking any DOCX callbacks."""
        return self._render_ast(self._parse_document(target, overrides=overrides, profile=profile))

    def _render_metadata(self, tree):
        self._style_defaults(tree)
        return tree['meta']

    check_images = staticmethod(_check_images)

    def _render_ast(self, parsed):
        root, tree, scopes = parsed
        _resolve_images(tree['blocks'], root.path.parent)
        self._style_defaults(tree, apply=False)
        TransformPass(self).run()
        validate_document(tree)
        _check_images(tree['blocks'])
        self._check_entry_config(tree['meta'], root.path, 'transform', 'document')
        final = self._scan(root, tree, previous=scopes)
        self._plan_rules(final, ('write', 'layout'), ast_stage='final')
        self.layout_plan.collect_exports(final)
        active = {(r.declaration.stage, r.declaration.name) for r in self.rules if r.identifier in self._style_rules}
        for kind, name in sorted(self._rule_overrides - active):
            extension_logger(self.notify, progress=self._progress).warning(
                'Unused override: params.%s.%s has no match in this document', kind, name)
        meta = self._render_metadata(tree).copy()
        meta.pop('provide', None)
        meta.pop('params', None)
        meta.pop('classes', None)
        tree['meta'] = to_meta(meta, native=self._native_meta)['c']
        return tree
