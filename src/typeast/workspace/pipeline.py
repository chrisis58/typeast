"""Build any Markdown entry using a declarative workspace and optional plugins."""
from collections.abc import Callable, Iterable, Mapping
from contextlib import contextmanager, nullcontext
from copy import deepcopy
from dataclasses import replace
from datetime import datetime, timezone
from enum import Enum, auto
from hashlib import sha256
from itertools import count
import json
import os
from pathlib import Path
import subprocess
import stat
from tempfile import NamedTemporaryFile
from time import perf_counter
from types import MappingProxyType, ModuleType
from typing import Any, overload

from typeast import (
    DiagnosticError, ParameterLoader, PostPublishContext, PostPublishResult, PostRenderContext,
    RenderEngine, StyleSet, StyleSpec,
)
from typeast.engine.diagnostics import attach_diagnostic, attached_diagnostic, extension_boundary
from typeast.engine.docx_validation import validate_docx
from typeast.engine.execution import check_report, emit_progress, sync_result
from typeast.engine.extensions import Hook
from typeast.engine.json_values import InvalidJSONValue, check_json
from typeast.engine.options import OptionValues
from typeast.engine.pandoc_io import pandoc_executable

from ._contracts import PrePublishContext, _Overrides, _Profile, _Progress
from ._resources import declared_resources, resource_fingerprints, resource_paths, verify_resources
from ._versions import BUILD_REPORT_SCHEMA_VERSION, typeast_version
from .document import ParsedDocument
from .inputs import (
    InputProgress, NestedProgress, WorkspaceInputs, describe_input_error, failure_diagnostic, input_diagnostic, input_origin,
)
from .locking import publish_lock, writing_outputs
from .config import (
    PROJECT_FILE, build_options, default_output_path, load_callable,
    load_config, local_namespace, plugin_packages, queue_names, resolve_source,
)


def configure_pandoc() -> str:
    executable = pandoc_executable()
    line = subprocess.check_output([str(executable), '--version'], text=True).splitlines()[0]
    version = tuple(int(v) for v in line.split()[1].split('.')[:2])
    if version < (3, 7):
        raise ValueError('Pandoc 3.7+ required; install a compatible pypandoc-binary version')
    return line


@contextmanager
def _plugin_step(spec, path, index, *, initialize=False, directory=None, namespace=None):
    """Locate plugin failures at their declaration or the offending Python source."""
    with extension_boundary('plugin', spec, path):
        try:
            yield
        except DiagnosticError:
            raise
        except Exception as error:
            field = f'plugins[{index}]'
            if initialize:
                code, action = 'plugin_init_error', 'initialize'
                hint = 'Check the plugin factory signature, options and install method.'
            else:
                code, action = 'plugin_load_error', 'load'
                field += '.factory'
                hint = (f'Check the package and its relative imports under {directory}.' if directory else
                        'Check the module::callable and install the plugin in this environment.')
            detail = str(error) or type(error).__name__
            if namespace:
                detail = detail.replace(namespace + '.', '')
            line = column = None
            if isinstance(error, SyntaxError):
                path = error.filename or path
                line, column = error.lineno, error.offset
            raise DiagnosticError(code, f'Cannot {action} plugin: {detail}', path=path, field=field,
                                  line=line, column=column, hint=hint) from error


class WorkspaceEngine(RenderEngine):
    _tree_type = ParsedDocument

    def __init__(self, root: str | Path, entry: str | Path | None, config: Mapping[str, Any] | None = None, *,
                 progress: _Progress = None, config_path: Path | None = None, plugin_root: Path | None = None,
                 _host_providers: Mapping[str, Callable[..., Any]] | None = None) -> None:
        from typeast.builtins._defaults import workspace_extensions

        self.root = Path(root).resolve()
        self.entry = Path(entry).resolve() if entry is not None else None
        if config is None:
            config_path = config_path or self.root / PROJECT_FILE
            config = load_config(self.root, config_path)
        self.config_path = config_path
        self.config = config
        packages: dict[str, ModuleType | None] = {}
        defaults = self.root / config['defaults'] if self.entry and config.get('defaults') else None
        loader = ParameterLoader(defaults=defaults, entry=self.entry, packages=packages)
        self._register_inputs = _host_providers is None
        self.input_providers: Mapping[str, Callable[..., Any]] = (
            MappingProxyType({}) if _host_providers is None else _host_providers)
        super().__init__(progress=progress, parameter_loader=loader)
        self.output_subdir = None
        self.output_filename = None
        self.output_read_only = True
        self.publish_destination = None
        self.plugins = []
        self.local_packages = {}
        self.post_render: tuple[Hook, ...] = ()
        self.pre_publish: tuple[Hook, ...] = ()
        self.post_publish: tuple[Hook, ...] = ()
        self.input = None
        self.render_bytes = None
        self._nested = False
        self._in_memory = False
        self.register(*workspace_extensions())
        for index, declaration in enumerate(self.config.get('plugins', [])):
            spec = declaration['factory']
            directory = namespace = None
            if 'path' in declaration:
                base = plugin_root or self.root
                directory = (base / declaration['path']).resolve()
                if not directory.is_relative_to(base) or not directory.is_dir():
                    raise DiagnosticError('plugin_load_error', 'Invalid local plugin directory: ' + str(directory),
                                          stage='plugin', extension=spec, path=self.config_path,
                                          field=f'plugins[{index}].path',
                                          hint='Choose an existing import directory inside the workspace.')
                namespace = local_namespace(directory)
                package = spec.partition('::')[0].partition('.')[0]
                self.local_packages[package] = namespace
            with _plugin_step(spec, self.config_path, index, directory=directory, namespace=namespace):
                factory = load_callable(spec, namespace=namespace) if namespace else load_callable(spec)
                for name, module in plugin_packages(spec, namespace):
                    # Two local roots may expose the same name. Only an include using
                    # that name is ambiguous, not the existing plugin registrations.
                    if packages.setdefault(name, module) is not module:
                        packages[name] = None
            with _plugin_step(spec, self.config_path, index, initialize=True, namespace=namespace):
                # A second render can reuse the host configuration. Keep plugin edits local.
                options = deepcopy(declaration.get('options', {}))
                plugin = sync_result(factory(self.root, options), 'Plugin factory')
                install = getattr(plugin, 'install', None)
                if install is not None:
                    with self.plugin(spec, index + 1):
                        sync_result(install(self), 'Plugin.install')
            self.plugins.append(plugin)
        self._validate_extensions()

    def register(self, *handlers: Callable[..., Any] | StyleSet,
                 styles: Iterable[StyleSpec | StyleSet] = ()) -> None:
        """Commit a mixed batch only after all input and rendering declarations validate."""
        providers = {}
        rendering = []
        for handler in handlers:
            declaration = getattr(handler, '__typeast_input__', None)
            if declaration is None or not callable(handler):
                rendering.append(handler)
            elif self._register_inputs:
                # Plugins in the selected tree can configure rendering, never the host registry.
                name = declaration.name
                if name in self.input_providers or name in providers:
                    raise ValueError(f'duplicate input provider {name!r}')
                providers[name] = handler
        super().register(*rendering, styles=styles)
        if providers:
            self.input_providers = MappingProxyType({**self.input_providers, **providers})

    def _reset_execution(self):
        super()._reset_execution()
        self._published_meta = {}
        self._hook_states = {}

    def _hook_queue(self, params, where, stage, *, field=None):
        field = field or stage
        names = queue_names(params, where, field, self._diagnose)
        try:
            return tuple(self._bind_hooks(stage, names, field=field))
        except DiagnosticError as error:
            error.at(where)
            raise

    def _load(self, source, *, child=False, overrides=None, profile=None):
        template = super()._load(source, child=child, overrides=overrides, profile=profile)
        if child or template.path.resolve() != self.entry:
            # Local build queues are already stripped. Still diagnose retired
            # top-level options without applying anything to the entry.
            build_options(template.params, str(template.path))
        else:
            self._configure_output(template.params, template.path)
        return template

    def _configure_output(self, params, path):
        options = self._workspace_options(params, path)
        self.output_subdir = options['output-subdir']
        self.output_filename = options['output-filename']
        self.output_read_only = options['read-only']
        self.post_render = options['post-render']
        self.pre_publish = options['pre-publish']
        self.post_publish = options['post-publish']

    def _select_runtime(self, template, overrides):
        # Nested renders inherit defaults from their caller. They never request
        # publication or require the caller's hooks to exist in a different input.
        super()._select_runtime(template, None if self._nested else overrides)

    def _validate_source_settings(self, source):
        super()._validate_source_settings(source)
        self._workspace_options(source.params, source.path)

    def _workspace_options(self, params, path):
        """Resolve output settings and queue names without scheduling any work."""
        where = str(path)
        options = build_options(params, where, report=self._diagnose)
        options['post-render'] = self._hook_queue(params, where, 'post-render')
        # Isolated byte renders can read a historical input whose publication
        # extensions are no longer installed in the host workspace.
        if self._in_memory:
            options.update({'pre-publish': (), 'post-publish': ()})
        else:
            before = self._hook_queue(params, where, 'pre-publish')
            appended = self._hook_queue(params, where, 'pre-publish', field='pre-publish-append')
            options['pre-publish'] = before + tuple(step for step in appended if step not in before)
            options['post-publish'] = self._hook_queue(params, where, 'post-publish')
        return options

    def output_path(self, relative: Path, *, root: Path | None = None, retained: bool = False,
                    intermediate: bool = False) -> Path:
        subdir = self.output_subdir
        if retained or (subdir is None and intermediate):
            subdir = 'intermediate'
        return default_output_path(root if root is not None else self.root, self.config, relative,
                                   subdir=subdir, filename=self.output_filename)

    def _options(self, overrides):
        return overrides.resolve(self.cli_options) if isinstance(overrides, OptionValues) else overrides

    def _render_metadata(self, tree):
        # Freeze the effective content after AST hooks and style resolution, before
        # rule dispatch consumes providers or converts values to Pandoc metadata.
        meta = super()._render_metadata(tree)
        self._published_meta = deepcopy(meta)
        return meta

    def finish_docx(self, data: bytes, *,
                    measure: Callable[[str, Callable[[], bytes]], bytes] | None = None) -> bytes:
        """Run the entry's post-render queue, stopping at the render boundary."""
        validate_docx(data, path=self.entry)
        for step in self.post_render:
            if measure is None:
                data = _byte_step(step, data, self)
            else:
                data = measure(f'Post-render: {step.name}', lambda: _byte_step(step, data, self))
        return data


def _docx_context(step, data, engine, run, *, document=None):
    meta = engine._hook_meta(step.name, engine._published_meta, engine.entry)
    if step.stage == 'post-render':
        return PostRenderContext(data=data, meta=meta, **run.context(engine.entry))
    return PrePublishContext(data=data, **run.context(engine.entry), entry=engine.entry,
                             meta=meta, profile=engine.effective_profile, input=engine.input,
                             render_bytes=engine.render_bytes, state=engine._hook_states.setdefault(step.name, {}),
                             destination=engine.publish_destination, config_path=engine.config_path,
                             writers=tuple(s.name for s in engine.pre_publish if not s.read_only),
                             document=document)


def _byte_step(step, data, engine):
    with (extension_boundary(step.stage, step.name, engine.entry),
          engine.trace.run(step.stage, step.name) as run):
        changed = sync_result(step.callback(_docx_context(step, data, engine, run)))
        return _validate_bytes(step, data, changed)


def _validate_bytes(step, data, changed):
    if not isinstance(changed, bytes):
        raise DiagnosticError('invalid_docx', f'Postprocessor {step.name!r} must return DOCX bytes', field='data')
    if changed != data:
        if step.read_only:
            raise DiagnosticError('read_only_violation', f'{step.name!r} declared read_only=True but changed the DOCX',
                                  field='data')
        validate_docx(changed)
    return changed


def _word_result(data, result, *, pagination=False):
    from .api import AppliedWordLayout

    if result is not None:
        changed = result.data if isinstance(result, AppliedWordLayout) else result
        if not isinstance(changed, bytes) or (pagination and changed == data):
            raise DiagnosticError('invalid_docx', 'Expected changed DOCX bytes, AppliedWordLayout or None',
                                  field='data')
        if changed != data:
            validate_docx(changed)
    return result


def _checked_pagination(callback, step, entry):
    if not callable(callback):
        raise DiagnosticError('invalid_pagination', 'Expected a pagination callback or None', field='pagination')

    def apply(saved, document):
        with extension_boundary(step.stage, step.name, entry):
            return _word_result(saved, sync_result(callback(saved, document)), pagination=True)

    for name in ('page_number_verification', 'accepts_loaded_docx', 'max_layout_changes'):
        if hasattr(callback, name):
            setattr(apply, name, getattr(callback, name))
    return apply


def _run_pre_publish(data, engine, measure):
    from itertools import groupby
    from .word import update_with_word

    def mode(step):
        return 'layout' if step.layout else 'word' if step.requires_word else 'bytes'

    def action(step, record):
        def apply(saved, document):
            engine.notify(f'Pre-publish in Word: {step.name}')
            with (extension_boundary(step.stage, step.name, engine.entry),
                  engine.trace.run(step.stage, step.name, record=record) as run):
                ctx = _docx_context(step, saved, engine, run, document=document)
                result = sync_result(step.callback(ctx))
                return _word_result(saved, result)
        return apply

    for kind, grouped in groupby(engine.pre_publish, mode):
        group = list(grouped)
        if kind == 'bytes':
            for step in group:
                data = measure(f'Pre-publish: {step.name}', lambda: _byte_step(step, data, engine))
            continue
        options = {'progress': engine.notify}
        if getattr(engine, 'display_style_ids', None):
            options['display_style_ids'] = engine.display_style_ids
        if kind == 'layout':
            for step in group:
                with (extension_boundary(step.stage, step.name, engine.entry),
                      engine.trace.run(step.stage, step.name) as run):
                    pagination = sync_result(step.callback(_docx_context(step, data, engine, run)))
                    if pagination is not None:
                        pagination = _checked_pagination(pagination, step, engine.entry)
                    updated, result = measure(f'Pre-publish: {step.name}',
                                              lambda: update_with_word(data, pagination=pagination, **options))
                    data = _validate_bytes(step, data, updated)
                    # A pagination hook owns its whole session. Keep explicit
                    # plugin statistics when they refine a Word default.
                    for key, value in result.items():
                        run.report.setdefault(key, value)
        else:
            # Adjacent direct callbacks share one session. Attach its totals
            # once to the first invocation, apart from each plugin's report.
            first = {}
            actions = tuple(action(step, first if i == 0 else None) for i, step in enumerate(group))
            owner = group[0].name if len(group) == 1 else None
            with extension_boundary('pre-publish', owner, engine.entry):
                updated, session = measure('Word pre-publish: ' + ', '.join(step.name for step in group),
                                           lambda: update_with_word(data, actions=actions, refresh=False, **options))
                first['word_session'] = session
                if updated is not data:
                    data = validate_docx(updated)
    return data


class _ReadOnlyPreparationError(PermissionError):
    """The staged output could not be made read-only before installation."""


def _stage_output(directory):
    # A concurrent clean can prune an empty directory between mkdir and open.
    for attempt in range(2):
        try:
            directory.mkdir(parents=True, exist_ok=True)
            return NamedTemporaryFile(dir=directory, suffix='.tmp', delete=False)
        except FileNotFoundError:
            if attempt:
                raise


def atomic_write(path, data, *, replace=True, read_only=False):
    temporary = None
    try:
        with _stage_output(path.parent) as stream:
            temporary = Path(stream.name)
            stream.write(data)
        if read_only:
            try:
                _make_read_only(temporary)
            except PermissionError as error:
                raise _ReadOnlyPreparationError(f'Cannot make output read-only: {path}: {error}') from error
        if replace:
            try:
                os.replace(temporary, path)
            except PermissionError as error:
                raise PermissionError(error.errno, 'Cannot replace output; it may be open or read-only',
                                      str(path)) from error
        elif os.name == 'nt':
            os.rename(temporary, path)  # Windows rename refuses to replace an existing name.
        else:
            os.link(temporary, path)  # POSIX rename replaces; a hard link does not.
    finally:
        if temporary is not None:
            try:
                temporary.unlink(missing_ok=True)
            except PermissionError:
                if os.name != 'nt' or not read_only:
                    raise
                temporary.chmod(stat.S_IWRITE)
                temporary.unlink()


def _occupied(path):
    # A dangling symlink also owns its name. Never follow it when creating a new output.
    return path.exists() or path.is_symlink()


def _new_output_path(path):
    return path.parent.resolve() / path.name


def _write_output(path, data, *, field='output', **options):
    """Associate an I/O failure with the requested file, even when staging failed in its parent."""
    try:
        atomic_write(path, data, **options)
    except OSError as error:
        detail = DiagnosticError('io_error', str(error) or type(error).__name__, path=path, field=field,
                                 hint='Check the output directory and file permissions.')
        attach_diagnostic(error, detail)
        raise


def _make_read_only(path):
    path.chmod(stat.S_IMODE(path.stat().st_mode) & ~0o222)


def _is_read_only_publication(path):
    try:
        report = json.loads(path.with_suffix('.build.json').read_text(encoding='utf-8'))
        return (isinstance(report, dict) and report.get('output_read_only') is True
                and Path(str(report.get('output', ''))) == path
                and report.get('output_sha256') == sha256(path.read_bytes()).hexdigest())
    except (OSError, ValueError):
        return False


@contextmanager
def _guard_rollback(failure, document, *, report=None):
    """Keep the original exception and report an unsuccessful rollback after it."""
    try:
        yield
    except OSError as rollback:
        if isinstance(failure, Exception):
            primary = failure_diagnostic(failure, path=report or document)
            primary.stage = 'publish'
            primary.field = 'build_report' if report is not None else 'output'
            message = ('Could not roll back the DOCX. The document and report may not match.'
                       if report is not None else 'Could not restore the read-only attribute of the original DOCX.')
            primary.related += (DiagnosticError(
                'output_rollback_failed', f'{message} {rollback}', stage='publish', path=document, field='output',
                hint='Check the DOCX, its permissions and the build report before publishing again.'),)
        if failure.__cause__ is None:
            raise failure from rollback
        raise failure


def _replace_published_docx(path, data, *, read_only):
    # On Windows our previously published read-only file needs its write bit
    # restored before it can be atomically replaced. Keep externally protected
    # files on the normal numbered-fallback path.
    mode = None
    if os.name == 'nt' and path.is_file():
        previous = stat.S_IMODE(path.stat().st_mode)
        if not previous & stat.S_IWRITE:
            if _is_read_only_publication(path):
                path.chmod(previous | stat.S_IWRITE)
                mode = previous
    try:
        _write_output(path, data, read_only=read_only)
    except BaseException as failure:
        if mode is not None:
            with _guard_rollback(failure, path):
                path.chmod(mode)
        raise


def _retain_intermediate(path, data, destination, *, read_only):
    """Keep the render-stage bytes without replacing any previous result."""
    for number in count():
        candidate = path.with_stem(f'{path.stem}-{number}') if number else path
        if candidate == destination:
            continue
        try:
            _write_output(candidate, data, replace=False, read_only=read_only)
        except FileExistsError:
            if not _occupied(candidate):
                raise
            continue
        return candidate


def _rollback_document(path, previous, *, read_only):
    if os.name == 'nt' and read_only:
        path.chmod(stat.S_IREAD | stat.S_IWRITE)
    if previous is None:
        path.unlink()
    else:
        original, mode = previous
        atomic_write(path, original)
        path.chmod(mode)


@contextmanager
def publish_document(path, data, *, workspace=None, read_only=False, write_report=None):
    """Hold the actual output name through report writing and post-publish actions."""
    path = path.resolve()
    for number in count():
        candidate = path.with_stem(f'{path.stem}-{number}') if number else path
        with publish_lock(candidate, workspace=workspace) as acquired:
            if not acquired:
                continue
            report_path = candidate.with_suffix('.build.json')
            if number and (_occupied(candidate) or _occupied(report_path)):
                continue
            previous = None
            try:
                if number:
                    _write_output(candidate, data, replace=False, read_only=read_only)
                else:
                    if write_report is not None and candidate.is_file():
                        # Keep the previous bytes until the matching report is committed.
                        previous = candidate.read_bytes(), stat.S_IMODE(candidate.stat().st_mode)
                    _replace_published_docx(candidate, data, read_only=read_only)
            except _ReadOnlyPreparationError:
                raise
            except FileExistsError:
                if not number or not _occupied(candidate):
                    raise
                continue
            except PermissionError as failure:
                # A failed rollback must not turn into a successful numbered publication.
                detail = attached_diagnostic(failure)
                if number or (detail is not None and detail.related) or not path.is_file():
                    raise
                continue

            if write_report is not None:
                try:
                    write_report(candidate)
                except BaseException as failure:
                    with _guard_rollback(failure, candidate, report=report_path):
                        _rollback_document(candidate, previous, read_only=read_only)
                    # A concurrent writer claimed the report. Retry only after removing our DOCX.
                    if number and isinstance(failure, FileExistsError) and _occupied(report_path):
                        continue
                    raise
            del previous
            yield candidate
            return


def initialize_workspace(inputs, selected, project, *, profile=None, progress=None, measure=None, engine_type=None):
    """Register extensions using the selected content and host plugin directory."""
    if progress is not None:
        progress('Read workspace configuration')
    root, settings = project.path.parent, project.settings
    # WorkspaceInputs checks the file for a fresh parse. A saved AST needs only its logical location.
    source_path, source_root = resolve_source(root, selected.source, settings, require_file=False)
    version = configure_pandoc() if measure is None else measure('Check Pandoc', configure_pandoc)
    engine = (engine_type or WorkspaceEngine)(root, source_path, settings, progress=progress,
                                               config_path=project.path, plugin_root=project.plugin_root,
                                               _host_providers=inputs.providers)
    if inputs.providers is None:
        inputs.providers = engine.input_providers
    engine.build_profile = profile
    engine.input = selected
    return engine, source_root, version


class _Phase(Enum):
    """The shared build advances in order to the requested terminal phase."""

    INIT = auto()
    LOAD = auto()
    PARSE = auto()
    RENDER = auto()
    PUBLISH = auto()


def _output_exists(destination, *, ast=False, native=False):
    message = 'AST output already exists' if ast else 'render output already exists'
    hint = 'Choose an unused JSON path.' if ast else 'Choose an unused DOCX path.'
    detail = DiagnosticError('output_exists', message, path=destination, field='output', hint=hint)
    if not native:
        return detail
    # Default paths and late races have always raised FileExistsError in Python.
    return attach_diagnostic(FileExistsError(f'{message}: {destination}'), detail)


def _write_ast(destination, tree):
    """Write standard Pandoc JSON without changing the live AST or exporting workspace controls."""
    try:
        data = json.dumps(tree._pandoc(), ensure_ascii=False, allow_nan=False, separators=(',', ':')) + '\n'
        atomic_write(destination, data.encode('utf-8'), replace=False)
    except OSError as error:
        if isinstance(error, FileExistsError) and _occupied(destination):
            raise _output_exists(destination, ast=True) from error
        raise DiagnosticError('io_error', str(error), path=destination, field='output',
                              hint='Choose a writable directory for the AST.') from error
    except (TypeError, ValueError, RecursionError) as error:
        raise DiagnosticError('invalid_ast', f'Cannot encode Pandoc JSON: {error}', path=destination,
                              field='output', hint='Check the parser and post-parse callbacks.') from error


def parse(source: str | Path, *, config: str | Path | None = None, progress: _Progress = None,
          profile: _Profile = None, overrides: _Overrides = None, input: str | None = None,
          skip_hooks: Iterable[str] = ()) -> ParsedDocument:
    """Return the live AST after post-parse and parameter validation, before pre-render.

    Use the result directly with read_source, render or render_bytes. Its to_json()
    method preserves lexical scopes, typed values and local resource fingerprints
    alongside the CLI's Pandoc JSON.
    """
    return _build(source, until=_Phase.PARSE, config=config, progress=progress, profile=profile, capture_resources=True,
                  overrides=overrides, input=input, skip_hooks=skip_hooks)


def _parse_entry(source, **options):
    """Report the effective input of the same parse that optionally wrote the file."""
    return _build(source, until=_Phase.PARSE, **options)


@overload
def render(source: ParsedDocument, *, output: str | Path | None = None, progress: _Progress = None) -> Path: ...


@overload
def render(source: str | Path, *, output: str | Path | None = None, config: str | Path | None = None,
           profile: _Profile = None, overrides: _Overrides = None, progress: _Progress = None,
           input: str | None = None, skip_hooks: Iterable[str] = ()) -> Path: ...


def render(source: str | Path | ParsedDocument, *, output: str | Path | None = None,
           config: str | Path | None = None, profile: _Profile = None, overrides: _Overrides = None,
           progress: _Progress = None, input: str | None = None, skip_hooks: Iterable[str] = ()) -> Path:
    """Write the RENDER-stage DOCX from an entry path or a reusable ParsedDocument."""
    return _build(source, output=output, config=config, profile=profile, overrides=overrides,
                  input=input, skip_hooks=skip_hooks, until=_Phase.RENDER, progress=progress)


@overload
def render_bytes(source: ParsedDocument, *, progress: _Progress = None) -> bytes: ...


@overload
def render_bytes(source: str | Path, *, config: str | Path | None = None, profile: _Profile = None,
                 overrides: _Overrides = None, progress: _Progress = None, input: str | None = None,
                 skip_hooks: Iterable[str] = ()) -> bytes: ...


def render_bytes(source: str | Path | ParsedDocument, *, config: str | Path | None = None,
                 profile: _Profile = None, overrides: _Overrides = None, progress: _Progress = None,
                 input: str | None = None, skip_hooks: Iterable[str] = ()) -> bytes:
    """Return post-render bytes from an entry path or ParsedDocument without writing files."""
    return _build(source, config=config, profile=profile, overrides=overrides, progress=progress,
                  input=input, skip_hooks=skip_hooks, until=_Phase.RENDER, in_memory=True)


def _post_publish_fields(result: object) -> dict:
    """Validate the entire return value before registering any of its outputs."""
    if result is None:
        return {}

    def invalid(field, reason):
        return DiagnosticError(
            'invalid_post_publish_result', f'Invalid post-publish result at {field}: {reason}', field=field,
            hint='Return None or PostPublishResult("Saved", (path,)) with UTF-8 text and a tuple of pathlib.Path objects.',
        )

    if not isinstance(result, PostPublishResult):
        raise invalid('result', 'expected PostPublishResult or None')
    if not isinstance(result.message, str):
        raise invalid('result.message', 'expected a string')
    if not isinstance(result.outputs, tuple):
        raise invalid('result.outputs', 'expected a tuple of paths')
    outputs = []
    for index, path in enumerate(result.outputs):
        if not isinstance(path, Path):
            raise invalid(f'result.outputs[{index}]', 'expected a pathlib.Path')
        output = str(path)
        if '\0' in output:
            raise invalid(f'result.outputs[{index}]', 'path contains a null character')
        outputs.append(output)
    fields = dict(message=result.message, outputs=outputs)
    try:
        check_json(fields, 'result')
    except InvalidJSONValue as error:
        raise invalid(error.field, str(error)) from error
    return fields


def _finish_action_report(run, failure=None):
    # A bad statistic must not mask a hook failure or leave the report running.
    try:
        with extension_boundary(run.stage, run.extension, run.path):
            check_report(run.report)
            run.report = json.loads(json.dumps(run.report, allow_nan=False))
    except DiagnosticError as error:
        run.report = {}
        if failure is None:
            raise
        failure.related += (error,)


def _emit_action_outputs(progress, name, record, failure):
    # Keep progress delivery outside the hook timer, including on invalid statistics.
    for output in record.get('outputs', ()):
        path = Path(output)
        try:
            emit_progress(progress, 'output', path.suffix[1:].upper() or name, path=path)
        except Exception as cause:
            if failure is None:
                raise
            failure.related += (failure_diagnostic(cause, path=path, hint='Check the progress observer.'),)
            break


def _run_post_publish(engine, context, notify):
    for step in engine.post_publish:
        name = step.name
        notify(f'Post-publish: {name}')
        record = {}
        failure = None
        try:
            with engine.trace.run(step.stage, name, record=record) as run:
                try:
                    with extension_boundary(step.stage, name, context.docx):
                        meta = engine._hook_meta(name, engine._published_meta, engine.entry)
                        ctx = replace(context, meta=meta, **run.context(context.docx))
                        result = sync_result(step.callback(ctx))
                        record.update(_post_publish_fields(result))
                except DiagnosticError as error:
                    _finish_action_report(run, error)
                    raise
                _finish_action_report(run)
        except DiagnosticError as error:
            failure = error

        _emit_action_outputs(engine.trace.progress, name, record, failure)
        if failure is not None:
            # The failure report is saved before the input context unwinds.
            describe_input_error(failure, engine.input)
            record.update(error=failure.message, diagnostic=failure.as_dict())
            raise failure


def _record_post_publish(report, records):
    report['hooks']['post-publish'] = records
    timings = report['timings_seconds']
    for record in records:
        (name, details), = record.items()
        key = f'Post-publish: {name}'
        timings[key] = round(timings.get(key, 0) + details['elapsed_seconds'], 6)


def _report_bytes(report):
    """Keep the outcome above long execution records in every publication snapshot."""
    order = (
        'status', 'schema_version', 'typeast_version', 'source', 'output', 'build_profile',
        'elapsed_seconds', 'generated_utc',
        'bytes', 'output_read_only', 'stage_timings_seconds',
        'input', 'intermediate_output', 'output_sha256', 'pandoc',
        'warnings', 'timings_seconds', 'style_sets',
        'parsers', 'hooks', 'renderer',
    )
    ordered = {key: report[key] for key in order if key in report}
    # Keep any new fields without reordering existing keys or nested plugin data.
    ordered.update(report)
    return json.dumps(ordered, ensure_ascii=False, allow_nan=False, indent=2).encode()


class _BuildStages:
    """Use one clock for stage transitions, report snapshots and progress events."""

    def __init__(self, progress):
        self.progress = progress
        self.started = self.since = perf_counter()
        self.current = _Phase.INIT.name
        self.completed = {}
        self.finished = None
        emit_progress(progress, 'stage', self.current)

    def _end(self, now, status):
        elapsed = round(now - self.since, 6)
        self.completed[self.current] = elapsed
        emit_progress(self.progress, 'stage-end', self.current, status=status, elapsed=elapsed)

    def enter(self, phase: _Phase):
        now = perf_counter()
        self._end(now, 'completed')
        self.since, self.current = now, phase.name
        emit_progress(self.progress, 'stage', self.current)

    def snapshot(self, now):
        durations = {**self.completed, self.current: round(now - self.since, 6)}
        return dict(elapsed_seconds=round(now - self.started, 6), stage_timings_seconds=durations)

    def finish(self, status):
        now = self.finished if self.finished is not None else perf_counter()
        self._end(now, status)
        if self.finished is not None:
            emit_progress(self.progress, 'build', 'publish', status=status, elapsed=round(now - self.started, 6))


def _build(source, *, until: _Phase, output=None, config=None, progress=None, profile=None, overrides=None,
           input=None, skip_hooks=(), keep_intermediate=False, in_memory=False, capture_resources=False, _inputs=None):
    if until not in (_Phase.PARSE, _Phase.RENDER, _Phase.PUBLISH):
        raise ValueError('A build must end at PARSE, RENDER or PUBLISH')
    document = source if isinstance(source, ParsedDocument) else None
    if isinstance(source, dict):
        if document is None or until is not _Phase.RENDER:
            raise DiagnosticError('invalid_parsed_document', 'Only render and render_bytes accept a ParsedDocument',
                                  field='source', hint='Pass a Markdown path or restore a ParsedDocument first.')
        if config is not None or input is not None or profile is not None or overrides is not None or skip_hooks:
            raise DiagnosticError('invalid_parsed_options', 'The parsed document already has its build options',
                                  field='source', hint='Apply options at parse time and bind config in from_json().')
        source, config = document.entry, document.config
    writes_files = not in_memory and (until is not _Phase.PARSE or output is not None)
    stages = _BuildStages(progress)
    status = 'failed'
    try:
        inputs = _inputs if _inputs is not None else WorkspaceInputs(source, config)
        with (inputs.open(input, resume=document) as (selected, project),
              writing_outputs(selected.original.root) if writes_files else nullcontext()):
            result = _build_document(inputs, selected, project, stages=stages, output=output, profile=profile,
                                     document=document, overrides=overrides, skip_hooks=skip_hooks, until=until,
                                     keep_intermediate=keep_intermediate, in_memory=in_memory,
                                     capture_resources=capture_resources, nested=_inputs is not None)
        status = 'completed'
        return result
    finally:
        stages.finish(status)


def _build_document(inputs, selected, project, *, stages, output, profile, overrides, skip_hooks, document,
                    until, keep_intermediate, in_memory, capture_resources, nested):
    progress = stages.progress
    if selected.is_relocated or progress is not None:
        progress = InputProgress(selected, progress)
    timings = {}

    def notify(message):
        if progress is not None:
            progress(message)

    def measure(name, action):
        notify(name)
        before = perf_counter()
        result = action()
        timings[name] = round(timings.get(name, 0) + (perf_counter() - before), 6)
        return result

    destination = None
    if output:
        destination = Path(output).resolve() if until is _Phase.PUBLISH else _new_output_path(Path(output))
    if destination is not None and until is _Phase.PARSE:
        if _occupied(destination):
            raise _output_exists(destination, ast=True)
    elif destination is not None:
        if destination.suffix.lower() != '.docx':
            raise DiagnosticError('invalid_output', 'output must use .docx', path=destination,
                                  field='output', hint='Choose a DOCX path.')
        if until is _Phase.RENDER and _occupied(destination):
            raise _output_exists(destination)
    engine, source_root, pandoc_version = initialize_workspace(
        inputs, selected, project, profile=profile, progress=progress, measure=measure)
    root, source_path = engine.root, engine.entry
    engine.skip_hooks = skip_hooks
    engine._nested = nested
    engine._in_memory = in_memory
    if document is None:
        stages.enter(_Phase.LOAD)
        overrides = engine._options(overrides)
        loaded = measure('Load entry template', lambda: engine._load_for_build(source_path, overrides=overrides))
        if engine.effective_profile is not None:
            emit_progress(progress, 'profile', engine.effective_profile)
        if until is _Phase.PUBLISH:
            engine.trace.collect_reports()
        stages.enter(_Phase.PARSE)
        tree, scopes = measure('Parse document', lambda: engine._parse_loaded_template(*loaded))
        if until is _Phase.PARSE:
            if destination is not None:
                _write_ast(destination, tree)
                emit_progress(progress, 'output', 'AST', path=destination)
            # Fingerprint the selected input before releasing a temporary provider.
            resources = {}
            if capture_resources:
                tree._dependencies = declared_resources(engine._resource_dependencies, selected)
                resources = resource_fingerprints(resource_paths(tree, root), root, engine.trace)
            tree._capture(selected, scopes, resources)
            return tree
    else:
        tree, scopes = document._working_copy(selected), None
        engine._configure_output({'build': tree.plan.settings()}, tree.path)
        if tree.profile is not None:
            emit_progress(progress, 'profile', tree.profile)

    stages.enter(_Phase.RENDER)
    if document is not None and document._resources:
        verify_resources(tree, root, engine.trace, document._resources)
    from typeast.engine.docx_writer import _render_docx_from_ast, rebase_docx_links

    relative = source_path.relative_to(source_root)
    output_root = selected.original.root
    if destination is None and not in_memory:
        path = engine.output_path(relative, root=output_root, intermediate=until is _Phase.RENDER)
        destination = _new_output_path(path) if until is _Phase.RENDER else path.resolve()
        if until is _Phase.RENDER and _occupied(destination):
            raise _output_exists(destination, native=True)
    # Temporary source trees must not leave ephemeral paths in published links.
    link_base = source_path.parent
    if output_root != root:
        link_base = (output_root / os.path.relpath(link_base, root)).resolve()
    data = measure('Render document', lambda: _render_docx_from_ast(
        engine._prepare_render(tree, scopes), engine=engine,
        output_dir=destination.parent if destination else None, link_base=link_base))
    data = engine.finish_docx(data, measure=measure)
    if until is _Phase.RENDER:
        if in_memory:
            return data
        # Another render may create the destination after the initial check.
        try:
            _write_output(destination, data, replace=False, read_only=engine.output_read_only)
        except FileExistsError as error:
            if not _occupied(destination):
                raise
            raise _output_exists(destination, native=True) from error
        emit_progress(progress, 'output', 'DOCX', path=destination)
        return destination
    stages.enter(_Phase.PUBLISH)
    if keep_intermediate:
        path = _new_output_path(engine.output_path(relative, root=output_root, retained=True))
        intermediate = rebase_docx_links(data, destination.parent, path.parent)
        if intermediate is not data:
            validate_docx(intermediate, path=path)
        saved = measure('Keep intermediate DOCX', lambda: _retain_intermediate(
            path, intermediate, destination, read_only=engine.output_read_only))
        emit_progress(progress, 'output', 'Intermediate', path=saved)
        notify(f'Intermediate DOCX: {saved}')

    def render_input(*, input: str | None = None, profile: _Profile = None, role: str | None = None) -> bytes:
        # Nested renders share the host, but own their input identity and build stages.
        if role is not None and (not isinstance(role, str) or not role.strip()):
            raise ValueError('Input role must be a nonempty string')
        try:
            return _build(inputs.source, input=input,
                          profile=profile, overrides=overrides, skip_hooks=engine.skip_hooks,
                          until=_Phase.RENDER, in_memory=True, progress=NestedProgress(engine.trace, role),
                          _inputs=inputs)
        except Exception as cause:
            error = attached_diagnostic(cause)
            if role and error is not None:
                for item in (error, *error.related):
                    if item.input:
                        item.input.setdefault('role', role)
            raise

    engine.render_bytes = render_input

    engine.publish_destination = destination
    data = _run_pre_publish(data, engine, measure)
    engine.trace.validate_reports()
    # Snapshot extension data before replacing the final publication. This
    # also prevents later mutation of a plugin-owned nested value.
    try:
        payload = dict(schema_version=BUILD_REPORT_SCHEMA_VERSION, typeast_version=typeast_version(),
                       hooks=engine.trace.hooks, parsers=engine.trace.parsers,
                       renderer=engine.trace.renderer_report(), style_sets=engine.active_style_sets)
        if keep_intermediate:
            payload['intermediate_output'] = str(saved)
        report = json.loads(json.dumps(payload, ensure_ascii=False, allow_nan=False))
    except (TypeError, ValueError) as error:
        raise ValueError(f'Invalid build report: expected JSON-compatible values: {error}') from error

    def save_report(path, status, *, pending=None, replace=True):
        # Stage the rename in the initial snapshot. Only a committed pair can announce it.
        notices = engine.trace.warnings
        if pending is not None:
            notices = [*notices, pending]
        if notices:
            report['warnings'] = [input_diagnostic(selected, item) for item in notices]
        now = perf_counter()
        report.update(status=status, **stages.snapshot(now), generated_utc=datetime.now(timezone.utc).isoformat())
        _write_output(path, _report_bytes(report), field='build_report', replace=replace)
        # Commit the snapshot time only after a successful final write.
        if status != 'running':
            stages.finished = now

    renamed = None

    def write_report(actual):
        nonlocal renamed
        timings['Write DOCX'] = round(perf_counter() - before, 6)
        if actual != destination:
            renamed = dict(
                code='output_renamed',
                message=f'Could not replace {destination}. Another process may be publishing it, '
                        f'or the file may be open or read-only. The original was kept. Saved to {actual}.',
                path=str(destination), field='output',
                hint='Use the numbered output or release the requested path before publishing again.',
                stage='publish', actual_path=str(actual),
            )
        report.update({
            'source': str(source_path.relative_to(source_root)), 'input': input_origin(selected),
            'output': str(actual), 'output_read_only': engine.output_read_only,
            'output_sha256': sha256(data).hexdigest(), 'pandoc': pandoc_version, 'bytes': len(data),
            'build_profile': engine.effective_profile, 'timings_seconds': timings,
        })
        save_report(actual.with_suffix('.build.json'), 'running' if engine.post_publish else 'completed',
                    pending=renamed, replace=actual == destination)

    def finish_report(path, failure=None):
        try:
            _record_post_publish(report, engine.trace.hooks.get('post-publish', []))
            save_report(path, 'failed' if failure is not None else 'completed')
        except (OSError, TypeError, ValueError, RecursionError) as cause:
            if isinstance(cause, OSError):
                code, hint = 'io_error', 'Check write access to the report.'
            else:
                code, hint = 'validation_error', 'Check that post-publish data can be encoded as UTF-8 JSON.'
            diagnostic = DiagnosticError(code, str(cause), path=path, field='build_report', stage='publish',
                                         hint=f'The DOCX was saved. The report may still show "running". {hint}')
            describe_input_error(diagnostic, selected)
            if failure is None:
                raise diagnostic from cause
            if isinstance(failure, Exception):
                primary = failure_diagnostic(failure, path=published)
                describe_input_error(primary, selected)
                primary.related += (diagnostic,)

    notify('Write DOCX')
    before = perf_counter()
    with publish_document(destination, data, workspace=output_root, read_only=engine.output_read_only,
                          write_report=write_report) as published:
        context = PostPublishContext(published, published.with_suffix('.build.json'),
                                     output_root, engine.effective_profile)
        emit_progress(progress, 'output', 'DOCX', path=published)
        emit_progress(progress, 'output', 'Report', path=context.build_report)
        if renamed is not None:
            try:
                engine.trace.warn(**renamed)
            except UserWarning:
                # A library caller's warning filter cannot undo an already committed publication.
                if stages.progress is not None:
                    raise
        if engine.post_publish:
            try:
                _run_post_publish(engine, context, notify)
            except BaseException as error:
                finish_report(context.build_report, error)
                raise
            finish_report(context.build_report)
    notify(f"Complete in {report['elapsed_seconds']:.1f}s: {published}")
    return published
