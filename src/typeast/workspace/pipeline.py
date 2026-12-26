"""Build any Markdown entry using a declarative workspace and optional plugins."""
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import replace
from datetime import datetime, timezone
from hashlib import sha256
from itertools import count
import json
import os
from pathlib import Path
import subprocess
import stat
import warnings
from tempfile import NamedTemporaryFile
from time import perf_counter

from typeast.engine.diagnostics import DiagnosticError
from typeast.engine.execution import emit_progress
from typeast.engine import (PostPublishContext, PostPublishResult, PostRenderContext, PrePublishContext,
                            RenderEngine, pandoc_executable)
from typeast.engine.docx_writer import _render_docx_from_ast, rebase_docx_links
from typeast.engine.metadata import build_metadata, metadata_list, metadata_text
from typeast.builtins import WORKSPACE_EXTENSIONS
from .locking import publish_lock
from .config import (
    PROJECT_FILE, WorkspaceConfig, build_options, default_output_path, load_callable,
    load_config, local_namespace, merge_entry_defaults, queue_names, resolve_source, resolve_workspace,
)


def configure_pandoc():
    executable = pandoc_executable()
    line = subprocess.check_output([str(executable), '--version'], text=True).splitlines()[0]
    version = tuple(int(v) for v in line.split()[1].split('.')[:2])
    if version < (3, 7):
        raise ValueError('Pandoc 3.7+ required; install a compatible pypandoc-binary version')
    return line


def migrate_layout_groups(body, groups):
    """Translate named compose wrappers in a historical snapshot before expansion."""
    import re
    from typeast.engine.bindings import dump_params

    def convert(match):
        fence, name = match.groups()
        if name not in groups:
            return match[0]
        return (f'{fence} {{layout="page-layout"}}\n\n```{{.yaml .typeast-params}}\n'
                + dump_params(groups[name]) + '\n```\n')

    return re.sub(r'(?m)^(:{3,})[ \t]+([\w-]+)[ \t]*$', convert, body)


class _HistoricalQueue(list):
    """Mark a migrated DOCX queue across frontmatter/profile merges."""


class WorkspaceEngine(RenderEngine):
    def __init__(self, root, entry, config=None, *, progress=None, config_path=None, plugin_root=None):
        super().__init__(progress=progress)
        self.root = Path(root).resolve()
        self.entry = Path(entry).resolve() if entry is not None else None
        if config is None:
            config_path = config_path or self.root / PROJECT_FILE
            config = load_config(self.root, config_path)
        self.config_path = config_path
        self.config = config
        self.output_subdir = None
        self.output_filename = None
        self.output_read_only = True
        self.publish_destination = None
        self.plugins = []
        self.local_packages = {}
        self.post_render = ()
        self.pre_publish = ()
        self.post_publish = ()
        self.historical_queues = False
        self._legacy_svg = False
        self.optional_profile = False
        self.render_only = False
        self.no_diff = False
        self.register(*WORKSPACE_EXTENSIONS)
        self.alias_sources = {name: 'typeast.builtins' for name in self._aliases}
        for index, declaration in enumerate(self.config.get('plugins', [])):
            spec = declaration['factory']
            namespace = None
            if 'path' in declaration:
                base = plugin_root or self.root
                directory = (base / declaration['path']).resolve()
                if not directory.is_relative_to(base) or not directory.is_dir():
                    raise DiagnosticError('plugin_load_error', 'Invalid local plugin directory: ' + str(directory),
                                          path=self.config_path, field=f'plugins[{index}].path',
                                          hint='Choose an existing import directory inside the workspace.')
                namespace = local_namespace(directory)
                package = spec.partition('::')[0].partition('.')[0]
                self.local_packages[package] = namespace
            try:
                factory = load_callable(spec, namespace=namespace) if namespace else load_callable(spec)
            except ValueError as error:
                hint = (f'Check the package and its relative imports under {directory}.' if namespace else
                        'Check the module::callable and install the plugin in this environment.')
                raise DiagnosticError('plugin_load_error', str(error), path=self.config_path,
                                      field=f'plugins[{index}].factory', hint=hint) from error
            try:
                plugin = factory(self.root, declaration.get('options', {}))
                install = getattr(plugin, 'install', None)
                if install is not None:
                    install(self)
                    for name in self._aliases.keys() - self.alias_sources.keys():
                        self.alias_sources[name] = spec
            except (KeyError, TypeError, AttributeError) as error:
                raise DiagnosticError('plugin_init_error', f'Cannot initialize {spec}: {error}',
                                      path=self.config_path, field=f'plugins[{index}]',
                                      hint='Check the plugin factory signature and options.') from error
            self.plugins.append(plugin)
        self._validate_extensions()

    def _reset_execution(self):
        super()._reset_execution()
        self.entry_metadata = {}

    def _hook_queue(self, params, where, stage, *, field=None):
        field = field or stage
        try:
            names = queue_names(params, where, field)
        except ValueError as error:
            raise DiagnosticError('invalid_queue', str(error), field=f'build.{field}', path=where,
                                  hint='Use a YAML list of hook names.') from error
        historical = field == 'pre-publish' and isinstance(
            build_metadata(params, where).get(field), _HistoricalQueue)
        try:
            return tuple(self._hooks[name] if historical and name in self._hooks
                         and self._hooks[name].stage == 'post-render' else self._require_hook(stage, name)
                         for name in names)
        except DiagnosticError as error:
            error.field = f'build.{field}'
            error.at(where)
            raise

    def _migrate_historical_queues(self, params, where, *, old_ast=False, old_docx=False):
        # Translate retired names before splitting old queues by today's hook stages.
        # Only current plugins run, never code from the historical revision.
        for plugin in self.plugins:
            migrate = getattr(plugin, 'migrate_historical_metadata', None)
            if migrate is not None:
                migrate(params, where)
        build = params.get('build', {})
        if isinstance(build, dict):
            values = build
            if 'postprocess' in values:
                values.setdefault('post-render', values.pop('postprocess'))
                old_docx = True
            if 'preprocess' in values:
                grouped = {'pre-parse': [], 'post-parse': [], 'pre-render': []}
                for item in metadata_list(values.pop('preprocess'), f'{where}: build.preprocess'):
                    name = metadata_text(item, f'{where}: build.preprocess item', nonempty=True)
                    step = self._hooks.get(name)
                    if step is None or step.stage not in grouped:
                        raise ValueError(f'{where}: Unknown preprocessor: {name!r}')
                    key = step.stage
                    if key == 'pre-parse' and (grouped['post-parse'] or grouped['pre-render']):
                        raise ValueError(f'{where}: source preprocessor {name!r} must precede AST preprocessors')
                    grouped[key].append(item)
                for key, items in grouped.items():
                    values.setdefault(key, items)
            if 'post-parse' in values and 'pre-render' not in values:
                retained, moved = [], []
                for item in metadata_list(values['post-parse'], f'{where}: build.post-parse'):
                    name = metadata_text(item, f'{where}: build.post-parse item', nonempty=True)
                    step = self._hooks.get(name)
                    steps = moved if step and step.stage == 'pre-render' else retained
                    steps.append(item)
                old_ast = old_ast or bool(moved)
                if old_ast:
                    values['post-parse'] = retained
                    values['pre-render'] = moved
            if 'post-render' in values and 'pre-publish' not in values:
                items = metadata_list(values['post-render'], f'{where}: build.post-render')
                split = len(items)
                for index, item in enumerate(items):
                    name = metadata_text(item, f'{where}: build.post-render item', nonempty=True)
                    step = self._hooks.get(name)
                    if step and step.stage == 'pre-publish':
                        split = index
                        break
                old_docx = old_docx or split < len(items)
                if old_docx:
                    values['post-render'] = items[:split]
                    values['pre-publish'] = _HistoricalQueue(items[split:])
        profiles = params.get('profiles', {})
        if isinstance(profiles, dict):
            for key, value in profiles.items():
                if isinstance(value, dict):
                    self._migrate_historical_queues(value, f'{where}: profiles.{key}',
                                                    old_ast=old_ast, old_docx=old_docx)

    def _resolve_template(self, template, *, child=False, overrides=None, profile=None):
        if child or template.path.resolve() != self.entry:
            if self.historical_queues:
                self._migrate_historical_queues(template.params, template.path)
            return super()._resolve_template(template, child=child, overrides=overrides, profile=profile)
        params = merge_entry_defaults(template.params, self.root, self.config)
        # Defaults can provide profiles, but only the entry or its selected profile
        # chooses the structural fields.
        params.pop('parser', None)
        params.pop('renderer', None)
        if self.historical_queues:
            self._migrate_historical_queues(params, template.path)
        template.params = params
        template = super()._resolve_template(template, optional_profile=self.optional_profile,
                                             overrides=overrides, profile=profile)
        if self.optional_profile and self.build_profile is not None and self.effective_profile is None:
            self.notify(f"Historical entry has no profile {self.build_profile!r}; using its default configuration")
        self._legacy_svg = False
        self._check_legacy_svg = (
            self.historical_queues
            and 'pre-render' not in build_metadata(template.params, template.path)
        )
        return template

    def _child_parameters(self, params, path):
        # Older snapshots opted into SVG conversion in individual chapters.
        # Do not schedule arbitrary hooks from historical child metadata.
        if self.historical_queues and self._check_legacy_svg and not self._legacy_svg:
            build = params.get('build', {})
            if isinstance(build, dict):
                for key in ('pre-render', 'post-parse', 'preprocess'):
                    items = build.get(key)
                    if isinstance(items, list) and 'svg-rasterize' in items:
                        self._legacy_svg = True
                        break
        return super()._child_parameters(params, path)

    def _finish_parse(self, root, tree, ast_steps, *, run_pre_render):
        if self._legacy_svg and not ast_steps['pre-render']:
            step = self._require_hook('pre-render', 'svg-rasterize')
            ast_steps['pre-render'].append((step.name, step.callback))
        return super()._finish_parse(root, tree, ast_steps, run_pre_render=run_pre_render)

    def _load(self, path, *, child=False, overrides=None, profile=None):
        template = super()._load(path, child=child, overrides=overrides, profile=profile)
        if self.historical_queues and isinstance(template.params.get('docx'), dict):
            groups = template.params['docx'].pop('layout-groups', {})
            if groups and template.parser == 'markdown':
                template.body = migrate_layout_groups(template.body, groups)
        if child:
            # Local build queues are already stripped. Still diagnose retired
            # top-level options without applying anything to the entry.
            build_options(template.params, str(template.path))
        else:
            self._apply_build_options(template)
        return template

    def _apply_build_options(self, template):
        where = str(template.path)
        options = build_options(template.params, where)
        if template.path.resolve() == self.entry:
            self.output_subdir = options['output-subdir']
            self.post_render = self._hook_queue(template.params, where, 'post-render')
            self.output_filename = options['output-filename']
            self.output_read_only = options['read-only']
            if self.render_only:
                return
            if self.no_diff:
                build = build_metadata(template.params, where)
                for key in ('pre-publish', 'pre-publish-append'):
                    if isinstance(build.get(key), list):
                        build[key] = [name for name in build[key] if name != 'git-review']
            self.pre_publish = self._hook_queue(template.params, where, 'pre-publish')
            appended = self._hook_queue(template.params, where, 'pre-publish', field='pre-publish-append')
            self.pre_publish += tuple(step for step in appended if step not in self.pre_publish)
            self.post_publish = self._hook_queue(template.params, where, 'post-publish')

    def output_path(self, relative, *, root=None, retained=False):
        subdir = self.output_subdir
        if retained or (subdir is None and self.render_only):
            subdir = 'intermediate'
        return default_output_path(root if root is not None else self.root, self.config, relative,
                                   subdir=subdir, filename=self.output_filename)

    def check_assembly(self, *, overrides=None):
        """Resolve the assembly and validate its effective template configuration."""
        self._parse_document(self.entry, run_pre_render=False, overrides=overrides)

    def _render_metadata(self, tree):
        # Freeze the effective content after AST hooks and style resolution, before
        # renderer dispatch consumes providers or converts values to Pandoc metadata.
        meta = super()._render_metadata(tree)
        self.entry_metadata = deepcopy(meta)
        return meta

    def finish_docx(self, data, *, measure=None):
        """Run the entry's post-render queue, stopping at the render boundary."""
        for step in self.post_render:
            if measure is None:
                data = _byte_step(step, data, self)
            else:
                data = measure(f'Post-render: {step.name}', lambda: _byte_step(step, data, self))
        return data


def _docx_context(step, data, engine, run, *, document=None):
    # Historical queues can retain post-render hooks between publication steps.
    if step.stage == 'post-render':
        return PostRenderContext(data=data, log=run.log, report=run.report)
    return PrePublishContext(data=data, log=run.log, report=run.report, entry=engine.entry,
                             entry_metadata=deepcopy(engine.entry_metadata), profile=engine.effective_profile,
                             destination=engine.publish_destination, config_path=engine.config_path,
                             writers=tuple(s.name for s in engine.pre_publish if not s.read_only),
                             document=document)


def _byte_step(step, data, engine):
    with engine.trace.run(step.stage, step.name) as run:
        changed = step.callback(_docx_context(step, data, engine, run))
        return _validate_bytes(step, data, changed)


def _validate_bytes(step, data, changed):
    if not isinstance(changed, bytes):
        raise RuntimeError(f'Postprocessor {step.name!r} must return DOCX bytes')
    if step.read_only and changed != data:
        raise RuntimeError(f'Postprocessor {step.name!r} declared read_only=True but changed the DOCX')
    return changed


def _run_pre_publish(data, engine, measure):
    from itertools import groupby
    from .word import update_with_word

    word_report = None

    def mode(step):
        return 'layout' if step.layout else 'word' if step.requires_word else 'bytes'

    def action(step):
        def apply(saved, document):
            engine.notify(f'Pre-publish in Word: {step.name}')
            with engine.trace.run(step.stage, step.name) as run:
                return step.callback(_docx_context(step, saved, engine, run, document=document))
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
                with engine.trace.run(step.stage, step.name) as run:
                    pagination = step.callback(_docx_context(step, data, engine, run))
                    data, result = measure(f'Pre-publish: {step.name}',
                                           lambda: update_with_word(data, pagination=pagination, **options))
                    run.report['word_export'] = result
                if word_report is None or result['status'] != 'not-applicable':
                    word_report = result
        else:
            data, word_report = measure('Word pre-publish: ' + ', '.join(step.name for step in group),
                                        lambda: update_with_word(data, actions=tuple(map(action, group)),
                                                                 refresh=False, **options))
    return data, word_report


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
                raise PermissionError('Cannot replace output; it may be open or read-only: ' + str(path)) from error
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
        atomic_write(path, data, read_only=read_only)
    except BaseException:
        if mode is not None:
            path.chmod(mode)
        raise


def _retain_intermediate(path, data, destination, *, read_only):
    """Keep the render-stage bytes without replacing any previous result."""
    for number in count():
        candidate = path.with_stem(f'{path.stem}-{number}') if number else path
        if candidate == destination:
            continue
        try:
            atomic_write(candidate, data, replace=False, read_only=read_only)
        except FileExistsError:
            continue
        return candidate


@contextmanager
def publish_document(path, data, *, workspace=None, read_only=False, write_report=None):
    """Hold the actual output name through report writing and post-publish actions."""
    path = path.resolve()
    number = 0
    while True:
        candidate = path.with_stem(f'{path.stem}-{number}') if number else path
        with publish_lock(candidate, workspace=workspace) as acquired:
            if acquired:
                previous = None
                try:
                    if write_report is not None and not number and candidate.is_file():
                        # Keep the previous bytes until the matching report is committed.
                        previous = candidate.read_bytes(), stat.S_IMODE(candidate.stat().st_mode)
                    if number:
                        atomic_write(candidate, data, replace=False, read_only=read_only)
                    else:
                        _replace_published_docx(candidate, data, read_only=read_only)
                except _ReadOnlyPreparationError:
                    raise
                except FileExistsError:
                    if not number:
                        raise
                except PermissionError:
                    if number or not path.is_file():
                        raise
                else:
                    if write_report is not None:
                        try:
                            write_report(candidate)
                        except BaseException:
                            if os.name == 'nt' and read_only:
                                candidate.chmod(stat.S_IREAD | stat.S_IWRITE)
                            if previous is None:
                                candidate.unlink()
                            else:
                                original, mode = previous
                                atomic_write(candidate, original)
                                candidate.chmod(mode)
                            raise
                    del previous
                    if number:
                        warnings.warn(f'Could not replace {path} (it may be publishing, open or read-only). '
                                      f'The original was kept; new document saved to {candidate}.',
                                      RuntimeWarning, stacklevel=2)
                    yield candidate
                    return
        number += 1


def initialize_workspace(source, config_path=None, *, profile=None, progress=None, measure=None, engine_type=None):
    """Register extensions using the selected TOML project or a resolved Git snapshot."""
    if progress is not None:
        progress('Read workspace configuration')
    project = config_path if isinstance(config_path, WorkspaceConfig) else resolve_workspace(source, config_path)
    root, settings = project.path.parent, project.settings
    source_path, source_root = resolve_source(root, source, settings)
    version = configure_pandoc() if measure is None else measure('Check Pandoc', configure_pandoc)
    engine = (engine_type or WorkspaceEngine)(root, source_path, settings, progress=progress,
                                               config_path=project.path, plugin_root=project.plugin_root)
    engine.build_profile = profile
    return engine, source_root, version


def _checked_entry(source, *, config=None, profile=None, overrides=None):
    engine, _, _ = initialize_workspace(source, config, profile=profile)
    engine.check_assembly(overrides=overrides)
    return engine.entry, engine.effective_profile


def check(source, *, config=None, profile=None, overrides=None):
    """Check the entry with the same configuration as a default build."""
    entry, _ = _checked_entry(source, config=config, profile=profile, overrides=overrides)
    return entry


def render(source, *, output=None, config=None, profile=None, overrides=None, progress=None):
    """Export the RENDER-stage DOCX using the configured output or an explicit override."""
    return _build(source, output=output, config=config, profile=profile, overrides=overrides,
                  render_only=True, progress=progress)


def render_bytes(source, *, config=None, profile=None, overrides=None, progress=None, historical=False) -> bytes:
    """Return post-render bytes without publishing or resolving publication hooks.

    Historical inputs may predate the profile or publication safeguards. Their
    output is for comparisons only and does not receive output validation.
    """
    return _build(source, config=config, profile=profile, overrides=overrides, progress=progress,
                  historical=historical, render_only=True, in_memory=True)


def _run_post_publish(engine, context, report, notify):
    steps = engine.post_publish
    if not steps:
        return
    executed = report['post_publish'] = []
    try:
        for step in steps:
            name = step.name
            notify(f'Post-publish: {name}')
            try:
                with engine.trace.run(step.stage, name) as run:
                    try:
                        result = step.callback(replace(context, log=run.log, report=run.report))
                        if result is not None and not isinstance(result, PostPublishResult):
                            raise TypeError('expected PostPublishResult or None')
                        record = {'name': name, 'status': 'completed'}
                        if result is not None:
                            record.update(message=result.message, outputs=[str(path) for path in result.outputs])
                            run.report.setdefault('message', result.message)
                            run.report.setdefault('outputs', record['outputs'])
                            json.dumps(record, allow_nan=False)
                        json.dumps(run.report, allow_nan=False)
                    except Exception:
                        # Invalid plugin data must not prevent writing the failure record.
                        try:
                            json.dumps(run.report, allow_nan=False)
                        except (TypeError, ValueError, RecursionError):
                            run.report.clear()
                        raise
                executed.append(record)
                for output in record.get('outputs', ()):
                    path = Path(output)
                    emit_progress(engine.trace.progress, 'output', path.suffix[1:].upper() or name, path=path)
            except Exception as error:
                executed.append({'name': name, 'status': 'failed', 'error': str(error)})
                detail = f'Post-publish {name!r} failed for {context.docx}: {error}'
                if isinstance(error, OSError):
                    raise OSError(detail) from error
                raise RuntimeError(detail) from error
    finally:
        report['hooks']['post-publish'] = engine.trace.hooks.get('post-publish', [])
        atomic_write(context.build_report, json.dumps(report, ensure_ascii=False, indent=2).encode())


def _build(source, *, output=None, config=None, progress=None, profile=None, overrides=None, no_diff=False,
           configure=None, output_root=None, historical=False, render_only=False,
           keep_intermediate=False, in_memory=False):
    started = perf_counter()
    timings = {}
    emit_progress(progress, 'stage', 'INIT')

    def notify(message):
        if progress is not None:
            progress(message)

    def measure(name, action):
        notify(name)
        before = perf_counter()
        result = action()
        timings[name] = round(timings.get(name, 0) + perf_counter() - before, 3)
        return result

    destination = Path(output).resolve() if output else None
    if destination is not None:
        if destination.suffix.lower() != '.docx':
            raise ValueError('output must use .docx')
        if render_only and destination.exists():
            raise ValueError(f'render output already exists: {destination}')
    engine, source_root, pandoc_version = initialize_workspace(
        source, config, profile=profile, progress=progress, measure=measure)
    root, source_path = engine.root, engine.entry
    engine.render_only = render_only
    engine.no_diff = no_diff
    engine.historical_queues = historical
    engine.optional_profile = historical and in_memory
    emit_progress(progress, 'stage', 'LOAD')
    template = measure('Load entry template', lambda: engine._load(source_path, overrides=overrides))
    if engine.effective_profile is not None:
        emit_progress(progress, 'profile', engine.effective_profile)
    if configure is not None:
        configure(engine)
    emit_progress(progress, 'stage', 'PARSE')
    parsed = measure('Parse document', lambda: engine._parse_loaded_template(template))
    relative = source_path.relative_to(source_root)
    output_root = output_root or root
    if destination is None and not in_memory:
        destination = engine.output_path(relative, root=output_root).resolve()
    # Temporary source trees must not leave ephemeral paths in published links.
    link_base = source_path.parent
    if output_root != root:
        link_base = (output_root / os.path.relpath(link_base, root)).resolve()
    data = measure('Render document', lambda: _render_docx_from_ast(
        parsed, engine=engine, output_dir=destination.parent if destination else None, link_base=link_base))
    data = engine.finish_docx(data, measure=measure)
    if in_memory:
        return data
    if render_only:
        # Another render may create the destination after the initial check.
        try:
            atomic_write(destination, data, replace=False, read_only=engine.output_read_only)
        except FileExistsError as error:
            raise FileExistsError(f'render output already exists: {destination}') from error
        emit_progress(progress, 'output', 'DOCX', path=destination)
        return destination
    emit_progress(progress, 'stage', 'PUBLISH')
    if keep_intermediate:
        path = engine.output_path(relative, root=output_root, retained=True).resolve()
        saved = measure('Keep intermediate DOCX', lambda: _retain_intermediate(
            path, rebase_docx_links(data, destination.parent, path.parent), destination,
            read_only=engine.output_read_only))
        emit_progress(progress, 'output', 'Intermediate', path=saved)
        notify(f'Intermediate DOCX: {saved}')

    engine.publish_destination = destination
    data, word_report = _run_pre_publish(data, engine, measure)
    from .word import index_results
    has_indices = bool(index_results(data))
    if word_report is None:
        word_report = {'status': 'pending' if has_indices else 'not-applicable'}
    # Snapshot extension data before replacing the final publication. This
    # also prevents later mutation of a plugin-owned nested value.
    try:
        payload = dict(hooks=engine.trace.hooks, parsers=engine.trace.parsers, renderers=engine.trace.renderers,
                       layouts=engine.trace.layouts, style_sets=engine.active_style_sets)
        if keep_intermediate:
            payload['intermediate_output'] = str(saved)
        report = json.loads(json.dumps(payload, ensure_ascii=False, allow_nan=False))
    except (TypeError, ValueError) as error:
        raise ValueError(f'Invalid build report: expected JSON-compatible values: {error}') from error

    def write_report(destination):
        timings['Write DOCX'] = round(perf_counter() - before, 3)
        report.update({
            'source': str(source_path.relative_to(source_root)),
            'output': str(destination), 'output_read_only': engine.output_read_only,
            'output_sha256': sha256(data).hexdigest(), 'pandoc': pandoc_version, 'bytes': len(data),
            'generated_utc': datetime.now(timezone.utc).isoformat(),
            'build_profile': engine.effective_profile, 'timings_seconds': timings,
            'elapsed_seconds': round(perf_counter() - started, 3),
            'word_toc_update': word_report['status'], 'word_export': word_report,
            'word_navigation': 'pending' if has_indices else 'not-applicable',
        })
        atomic_write(destination.with_suffix('.build.json'), json.dumps(report, ensure_ascii=False, indent=2).encode())

    notify('Write DOCX')
    before = perf_counter()
    with publish_document(destination, data, workspace=output_root, read_only=engine.output_read_only,
                          write_report=write_report) as destination:
        context = PostPublishContext(destination, destination.with_suffix('.build.json'), output_root, engine.effective_profile)
        emit_progress(progress, 'output', 'DOCX', path=destination)
        emit_progress(progress, 'output', 'Report', path=context.build_report)
        _run_post_publish(engine, context, report, notify)
    notify(f"Complete in {perf_counter() - started:.1f}s: {destination}")
    return destination
