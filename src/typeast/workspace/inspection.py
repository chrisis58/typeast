"""Discover installed extensions and describe the effective workspace pipeline."""
from collections.abc import Iterable, Mapping
from contextlib import ExitStack
import inspect
import json
import unicodedata
from importlib import import_module, resources
from pathlib import Path
from typing import Any, Literal, TypedDict

from typeast import DiagnosticError
from typeast.engine.diagnostics import match_trail
from typeast.engine.extensions import HOOK_KINDS
from typeast.engine.selectors import compile_selector
from ._contracts import _Language, _Overrides, _Profile
from .config import resolve_workspace
from .inputs import WorkspaceInputs, describe_input_error, input_origin, original_path
from .pipeline import WorkspaceEngine, initialize_workspace


def _read_docs(reference, lang, local_packages):
    # Extension validates the package name and relative resource path at declaration.
    package, _, path = reference.partition('::')
    try:
        namespace = local_packages.get(package.partition('.')[0])
        module = import_module(f'{namespace}.{package}' if namespace else package)
        if not hasattr(module, '__path__'):
            raise TypeError(f'{package!r} is not a package')
        resource = resources.files(module)
        *directories, filename = path.split('/')
        for part in directories:
            resource = resource.joinpath(part)
        document = resource.joinpath(filename)
        if lang in ('zh', 'zh-CN') and filename.endswith('.md') and not filename.endswith('.zh-CN.md'):
            translated = filename.removesuffix('.md') + '.zh-CN.md'
            candidate = resource.joinpath(translated)
            if candidate.is_file():
                reference = reference.removesuffix(filename) + translated
                document = candidate
        return reference, document.read_text(encoding='utf-8-sig')
    except (ImportError, OSError, TypeError, UnicodeError) as error:
        raise DiagnosticError('documentation_error', f'Cannot read {reference}: {error}',
                              field='docs', path=reference,
                              hint='Check the package name and include the UTF-8 Markdown file in the wheel.') from error


def _metadata(declaration, callback=None, *, owner=None, detail=False):
    text = inspect.getdoc(callback) if callback is not None else None
    if not text and owner is not None:
        text = inspect.getdoc(owner)
    text = text or ''
    result = dict(name=declaration.name, docs=declaration.docs,
                  summary=declaration.summary.strip() or text.partition('\n')[0].strip())
    if detail:
        result['documentation'] = text
    return result


def _implementation(callback):
    try:
        signature = str(inspect.signature(callback))
    except (ValueError, TypeError):
        signature = None
    owner = callback if getattr(callback, '__qualname__', None) else type(callback)
    module = getattr(owner, '__module__', None) or ''
    if module.startswith('_typeast_local_'):
        module = module.partition('.')[2]
    source = f'{module}.{owner.__qualname__}' if module else owner.__qualname__
    return dict(source=source, signature=signature)


def _parser(engine, name, *, detail=False):
    handler = engine.parsers[name]
    return dict(**_metadata(handler.__typeast_parser__, handler, detail=detail), **_implementation(handler))


def _rule(rule, *, detail=False):
    declaration = rule.declaration
    result = dict(kind='renderer', **rule.describe())
    result.update(_metadata(declaration, rule.callback, detail=detail))
    result.update(_implementation(rule.callback))
    result['styles'] = [style.name for style in declaration.styles]
    if declaration.stage == 'layout':
        result['writes'] = 'dynamic' if callable(declaration.writes) else list(declaration.writes)
    return result


def _hook(engine, step, *, detail=False):
    return dict(stage=step.stage, requires_word=step.requires_word, layout=step.layout,
                read_only=step.read_only,
                **_metadata(step, step.callback, detail=detail), **_implementation(step.callback))


def _style_value(value):
    if isinstance(value, Mapping):
        return {key: _style_value(item) for key, item in value.items()}
    if isinstance(value, tuple):
        return [_style_value(item) for item in value]
    return value


def _style_set(engine, name, *, detail=False):
    group, scope = engine._styles.groups[name]
    consumers = sorted(r.identifier for r in engine.rules
                       if name in engine._styles.by_rule.get(r.identifier, ()))
    size = len(group.styles)
    summary = f"{size} style{'s' if size != 1 else ''}  " + (', '.join(consumers) if scope else 'global')
    result = dict(name=name, summary=summary, global_scope=not scope, rules=consumers,
                  keys=[spec.key for spec in group.styles])
    if detail:
        # StyleSpec recursively freezes nested option maps. Expose JSON values, not Pandoc nodes.
        result['styles'] = {spec.key: dict(type=spec.kind, display_name=spec.display_name,
                                           options=_style_value(spec.options))
                            for spec in group.styles}
    return result


def _detail(engine, kind, name):
    if kind == 'inputs' and name in engine.input_providers:
        callback = engine.input_providers[name]
        return dict(kind='input', **_metadata(callback.__typeast_input__, callback, detail=True),
                    **_implementation(callback))
    if kind == 'parsers' and name in engine.parsers:
        return dict(kind='parser', **_parser(engine, name, detail=True))
    if kind == 'renderer':
        matches = [r for r in engine.rules if name in (r.declaration.name, r.identifier)]
        if len(matches) > 1:
            ids = ', '.join(r.identifier for r in matches)
            raise DiagnosticError('ambiguous_rule', f'Ambiguous renderer {name!r}. Choose one of {ids}.',
                                  field='rule', path=engine.config_path,
                                  hint='Pass the full identifier to typeast inspect renderer.')
        if matches:
            return _rule(matches[0], detail=True)
    if kind == 'hooks' and name in engine._hooks:
        return dict(kind='hook', **_hook(engine, engine._hooks[name], detail=True))
    if kind == 'styles' and name in engine._styles.groups:
        return dict(kind='style_set', **_style_set(engine, name, detail=True))
    item = {'inputs': 'input', 'parsers': 'parser', 'renderer': 'rule', 'hooks': 'hook', 'styles': 'style_set'}[kind]
    label = item.replace('_', ' ')
    raise DiagnosticError(f'unknown_{item}', f'Unknown {label}: {name!r}', field=item,
                          path=engine.config_path, hint=f'List registered names with typeast inspect {kind}.')


def extension_registry(source, *, config=None, builtins=False):
    project = None
    if not builtins:
        try:
            project = resolve_workspace(source, config)
        except DiagnosticError as error:
            if config is not None or error.code != 'workspace_not_found':
                raise
    path = project.path if project else None
    root = path.parent if path else Path.cwd()
    return WorkspaceEngine(root, None, project.settings if project else {}, config_path=path)


class _ExtensionInspection(TypedDict, total=False):
    config: str | None
    detail: dict[str, Any]
    inputs: list[dict[str, Any]]
    parsers: list[dict[str, Any]]
    renderer: list[dict[str, Any]]
    hooks: list[dict[str, Any]]
    styles: list[dict[str, Any]]


def inspect_extensions(kind: Literal['inputs', 'parsers', 'renderer', 'hooks', 'styles'] | None = None, *,
                       name: str | None = None, config: str | Path | None = None, builtins: bool = False,
                       compact: bool = True, lang: _Language = 'en') -> _ExtensionInspection:
    """Load the registry without parsing a document or invoking a lifecycle hook.

    For named extensions, zh-CN (or zh) prefers a sibling .zh-CN.md resource.
    Only the combined overview is compact by default. Text tables need the
    full style records to distinguish counts, users and global scope.
    """
    if lang not in ('en', 'zh', 'zh-CN'):
        raise ValueError('Expected documentation language en, zh-CN or zh')
    if kind not in (None, 'inputs', 'parsers', 'renderer', 'hooks', 'styles') or (kind is None and name is not None):
        raise ValueError('Expected inputs, parsers, renderer, hooks or styles for extension details')
    if builtins and config is not None:
        raise ValueError('Choose either --builtins or --config')
    engine = extension_registry(Path.cwd(), config=config, builtins=builtins)
    path = engine.config_path
    result: _ExtensionInspection = {'config': str(path) if path else None}
    if name is not None:
        detail = _detail(engine, kind, name)
        namespace = detail['stage'] if kind == 'renderer' else detail['kind']
        options = {flag: dict(path=bound.path, type=bound.option.type.__name__,
                              choices=list(bound.option.choices), metavar=bound.option.metavar, help=bound.option.help)
                   for flag, bound in engine.cli_options.items()
                   if bound.kind == namespace and bound.name == detail['name']}
        if options:
            detail['cli'] = options
        if detail.get('docs'):
            detail['docs'], detail['documentation'] = _read_docs(detail['docs'], lang, engine.local_packages)
        result['detail'] = detail
        return result
    if kind in (None, 'inputs'):
        result['inputs'] = [dict(**_metadata(handler.__typeast_input__, handler), **_implementation(handler))
                            for _, handler in sorted(engine.input_providers.items())]
    if kind in (None, 'parsers'):
        result['parsers'] = [_parser(engine, name) for name in sorted(engine.parsers)]
    if kind in (None, 'renderer'):
        result['renderer'] = [_rule(rule) for rule in engine.rules]
    if kind in (None, 'hooks'):
        result['hooks'] = [_hook(engine, step) for stage in HOOK_KINDS
                           for _, step in sorted(engine._hooks.items()) if step.stage == stage]
    if kind in (None, 'styles'):
        result['styles'] = [_style_set(engine, key) for key in sorted(engine._styles.groups)]
    if kind is None and compact:
        fields = ('kind', 'identifier', 'name', 'summary', 'stage', 'selector', 'key', 'plugin')
        for group in ('inputs', 'parsers', 'renderer', 'hooks', 'styles'):
            result[group] = [{key: item[key] for key in fields if key in item} for item in result[group]]
    return result


# RENDER is deliberately split. Final inspection completes its AST work,
# but never enters DOCX conversion or the native callbacks.
_AFTER_PARSE = ('pre-render', 'transform', 'defer', 'docx', 'write', 'layout',
                'post-render', 'pre-publish', 'publish', 'post-publish')


class _PlanEngine(WorkspaceEngine):
    """Observe the real assembly, including dynamically generated child templates."""

    def __init__(self, *args, **kwargs):
        self.templates = []
        self.parts = []
        self.ast_schedule = {}
        self.query = None
        self._before = None
        self._errors = []
        self._warnings = []
        self._reported = set()
        super().__init__(*args, **kwargs)
        self._workspace_steps = ['init']

    def _reset_execution(self):
        super()._reset_execution()
        self.trace.on_warning = self._warnings.append

    def coverage(self, *, failed=False):
        executed = self._workspace_steps + self.trace.ast_steps
        planned = [] if failed else [step for step in _AFTER_PARSE if step not in executed]
        return dict(executed=executed, planned=planned)

    def _diagnose(self, error, *, conflict=False):
        # Only the selector cascade and overlapping layout writes can report a
        # speculative conflict. Plugin exceptions keep their original severity.
        error.at(self.entry)
        match = error.match or {}
        key = (conflict, match.get('ast_stage'), match.get('index'), match.get('key'), match.get('when'),
               error.path, error.line, error.column, error.stage, error.extension, error.field, error.code, error.message)
        if key in self._reported:
            return
        self._reported.add(key)
        if conflict and match.get('ast_stage') == 'post-parse':
            hint = 'Run inspect pipeline with --final to check the transformed tree.'
            error.hint = f'{error.hint} {hint}' if error.hint else hint
            self._warnings.append(error)
        else:
            self._errors.append(error)

    def _require_valid(self):
        # Never feed a partial queue, invalid source or ambiguous Transform
        # selection into the next phase.
        if self._errors:
            raise self._errors[0]

    def failure(self, error):
        if error not in self._errors:
            self._errors.append(error)
        first, *more = self._errors
        first.related = (*first.related, *more)
        first.warnings = (*first.warnings, *self._warnings)
        first.coverage = self.coverage(failed=True)
        for item in (*more, *self._warnings):
            describe_input_error(item, self.input)
        return first

    def resolve_template(self, template):
        requested_parser = template.params.get("parser", template.parser)
        try:
            template = super().resolve_template(template)
        except DiagnosticError as error:
            if self.templates:
                raise  # The active parser needs a valid child immediately.
            # Queue validation is independent of the entry parser. LOAD will
            # stop before any callback can receive the unresolved template.
            self._diagnose(error)
        queues = {stage: [] for stage in ('pre-parse', 'post-parse', 'pre-render')}
        self.templates.append(dict(path=str(template.path), classes=template.params.get('classes', []),
                                   requested_parser=requested_parser, parser=template.parser,
                                   queues=queues))
        return template

    def _load_for_build(self, target, *, overrides=None, profile=None):
        root, queues, plan = super()._load_for_build(target, overrides=overrides, profile=profile)
        if self.destination is None:
            self.destination = self.output_path(self.relative_source, root=self.input.original.root).resolve()
        if self.destination.suffix.lower() != '.docx':
            self._diagnose(DiagnosticError('invalid_output', 'output must use .docx', path=self.destination,
                                           field='output', hint='Choose a DOCX path.'))
        self._require_valid()
        self._workspace_steps.append('load')
        self.templates[0]['queues'] = {stage: [name for name, _ in steps] for stage, steps in queues.items()}
        return root, queues, plan

    def _validate_declarations(self, parsed, previous=None):
        super()._validate_declarations(parsed, previous)
        self._require_valid()

    def _finalize_layout_plan(self, scopes):
        # A failed Write match cannot change section ownership. An invalid
        # layout or section boundary would make range checks unreliable.
        if all(error.stage == 'write' for error in self._errors):
            super()._finalize_layout_plan(scopes)
        self._require_valid()

    def preview(self, overrides):
        """Only inspection speculates about all rule matches on the post-parse AST."""
        tree, scopes = self._parse_document(self.entry, overrides=self._options(overrides))
        self._plan_rules(scopes, ('transform', 'write', 'layout'), ast_stage='post-parse')
        self._require_valid()
        self._describe_schedule(tree)

    def _describe_schedule(self, tree):
        self.templates[0].update(parser=tree.parser, classes=tree['meta'].get('classes', []))
        paths = [part['path'] for part in self.parts]
        self.ast_schedule = {
            stage: [dict(name=name, paths=paths) for name in self.templates[0]['queues'][stage]]
            for stage in ('post-parse', 'pre-render')
        }

    def _prepare_render(self, tree, scopes):
        if self.query is not None:
            # Take a snapshot before pre-render mutates the tree. Retaining the
            # frames also prevents Python from reusing the IDs of removed nodes.
            self._before = scopes.frames
            self._preview = self._matches(self._before, ('transform', 'write', 'layout'))
        prepared = super()._prepare_render(tree, scopes)
        self._require_valid()
        self._describe_schedule(prepared[0])
        return prepared

    def _matches(self, frames, stages):
        return {key: dict(path=str(frame.path), **self._index.explain(frame, stages))
                for key, frame in frames.items() if self.query.score(frame) is not None}

    def describe_rules(self, plan):
        counts = {}
        frames = self.scopes.frames
        for frame in frames.values():
            for rules in frame.rules.values():
                for rule in rules:
                    counts[rule] = counts.get(rule, 0) + 1
        plan['rules'] = [dict(**rule.describe(), matches=count) for rule, count in counts.items()]
        if self.query is None:
            return
        if self._before is None:
            matches = self._matches(frames, ('transform', 'write', 'layout'))
        else:
            # Only Write and Layout resolve against the final tree. A generated
            # node must never be presented as having run a Transform.
            matches = self._matches(frames, ('write', 'layout'))
            for key, item in self._preview.items():
                item['final_index'] = frames[key].index if key in frames else None
            for key, item in matches.items():
                item['post_parse_index'] = self._before[key].index if key in self._before else None
            plan['explain_post_parse'] = list(self._preview.values())
            self._before = self._preview = None
        plan['explain'] = list(matches.values())


def _transform_counts(records):
    # Trace records may contain arbitrary reports and exports. Only expose
    # declaration data and counts of callbacks that actually ran.
    counts = {}
    for record in records:
        key = record['identifier']
        if key not in counts:
            counts[key] = {k: record[k] for k in ('identifier', 'name', 'plugin', 'selector', 'key', 'when')}
            counts[key].update(calls=0, deferred=0)
        counts[key]['calls'] += 1
        counts[key]['deferred'] += record.get('deferred', {}).get('count', 0)
    return list(counts.values())


class _Coverage(TypedDict):
    executed: list[str]
    planned: list[str]


class _OptionalPlanFields(TypedDict, total=False):
    transforms: list[dict[str, Any]]
    sections: list[dict[str, Any]]
    explain: list[dict[str, Any]]
    explain_post_parse: list[dict[str, Any]]


class _PipelineInspection(_OptionalPlanFields):
    coverage: _Coverage
    ast_stage: Literal['post-parse', 'final']
    source: str
    config: str
    input: dict[str, str | None]
    profile: str | None
    parser: str
    requested_parser: str | None
    classes: list[str]
    queues: dict[str, list[str]]
    style_sets: list[str]
    templates: list[dict[str, Any]]
    parts: list[dict[str, Any]]
    layouts: list[dict[str, Any]]
    ast_schedule: dict[str, list[dict[str, Any]]]
    output: str
    output_read_only: bool
    pandoc: str
    requires_word: bool
    plugins: list[str]
    rules: list[dict[str, Any]]
    warnings: list[dict[str, Any]]


def inspect_pipeline(source: str | Path, *, explain: str | None = None, final: bool = False,
                     config: str | Path | None = None, profile: _Profile = None, overrides: _Overrides = None,
                     output: str | Path | None = None, input: str | None = None,
                     skip_hooks: Iterable[str] = ()) -> _PipelineInspection:
    """Preview rules after post-parse, or run through the final AST with final=True.

    Final inspection executes pre-render, Transform and deferred callbacks once.
    Write and Layout are planned only. No DOCX is produced. See coverage
    and warnings on the plan. On failure, DiagnosticError.related holds
    further errors. DiagnosticError.warnings holds callback warnings and preview conflicts.
    """
    plan, _, _ = _pipeline_plan(source, explain=explain, final=final, config=config, profile=profile,
                                overrides=overrides, output=output, input=input, skip_hooks=skip_hooks)
    return plan


def _pipeline_plan(source, *, explain=None, final=False, config, profile, output, input=None,
                   skip_hooks=(), overrides=None):
    """Collect per-hook Word requirements in the same pass, outside the public plan."""
    query = compile_selector(explain) if explain is not None else None
    inputs = WorkspaceInputs(source, config)
    with ExitStack() as stack:
        selected, project = stack.enter_context(inputs.open(input))
        engine, source_root, version = initialize_workspace(inputs, selected, project, profile=profile,
                                                            engine_type=_PlanEngine)
        try:
            engine.skip_hooks = skip_hooks
            engine.query = query
            engine.relative_source = engine.entry.relative_to(source_root)
            engine.destination = Path(output).resolve() if output else None
            plan, word_steps = _inspect_plan(engine, version, selected, overrides, final)
            # On success, include provider cleanup in the inspection boundary. On
            # failure, collect all inspection errors before the provider unwinds.
            stack.close()
        except DiagnosticError as error:
            raise engine.failure(error)
        for warning in engine._warnings:
            describe_input_error(warning, selected)
        plan['warnings'] = [warning.as_dict() for warning in engine._warnings]
        return plan, word_steps, engine._warnings


def _inspect_plan(engine, version, selected, overrides, final):
    if final:
        engine.render(engine.entry, overrides=engine._options(overrides))
    else:
        engine.preview(overrides)
    entry = engine.templates[0]
    queues = {**entry['queues'], 'post-render': [step.name for step in engine.post_render],
              'pre-publish': [step.name for step in engine.pre_publish],
              'post-publish': [step.name for step in engine.post_publish]}
    word_steps = {step.name for step in (*engine.pre_publish, *engine.post_publish) if step.requires_word}
    plan = dict(coverage=engine.coverage(), source=str(selected.original.source), config=str(selected.original.config),
                input=input_origin(selected), profile=engine.effective_profile,
                parser=entry['parser'], requested_parser=entry['requested_parser'],
                classes=entry['classes'],
                queues=queues, style_sets=engine.active_style_sets,
                templates=engine.templates, parts=engine.parts, layouts=engine.planned_layouts,
                ast_schedule=engine.ast_schedule,
                output=str(engine.destination),
                output_read_only=engine.output_read_only, pandoc=version,
                requires_word=bool(word_steps),
                plugins=[item['factory'] for item in engine.config.get('plugins', [])])
    plan['ast_stage'] = 'final' if final else 'post-parse'
    if final:
        plan['transforms'] = _transform_counts(engine.trace.rules)
        plan['sections'] = engine.layout_plan.sections
    engine.describe_rules(plan)
    if selected.is_relocated:
        for group in ('templates', 'layouts', 'sections', 'parts', 'explain', 'explain_post_parse'):
            for item in plan.get(group, ()):
                if 'path' in item:
                    item['path'] = str(original_path(selected, item['path']))
        for steps in plan['ast_schedule'].values():
            for step in steps:
                step['paths'] = [str(original_path(selected, path)) for path in step['paths']]
    return plan, word_steps


def _detail_fields(item):
    if 'identifier' in item:
        yield 'Identifier', item['identifier']
    yield 'Source', item['source'] + (item.get('signature') or '')
    for flag, option in item.get('cli', {}).items():
        values = ', '.join(map(str, option['choices'])) or option['type']
        yield 'CLI', f"{flag} ({values}) -> {option['path']}"
    if item.get('writes'):
        yield 'Writes', 'dynamic' if item['writes'] == 'dynamic' else ', '.join(item['writes'])
    if 'selector' in item:
        yield 'Selector', item['selector']
        yield 'Key', item['key']
        yield 'Plugin', item['plugin']
        if item.get('when'):
            yield 'When', item['when']
    if item.get('styles'):
        yield 'Styles', ', '.join(item['styles'])
    flags = [flag for flag in ('requires_word', 'layout', 'read_only') if item.get(flag)]
    if flags:
        yield 'Flags', ', '.join(flags)
    if item['docs']:
        yield 'Docs', item['docs']


def _print_detail(item):
    title = item['kind'] + '  ' + item['name']
    if 'stage' in item:
        title += '  ' + item['stage']
    print(title)
    if item['kind'] == 'style_set':
        print('Global  ' + str(item['global_scope']))
        print('Rules  ' + (', '.join(item['rules']) or '-'))
        for key, style in item['styles'].items():
            print(key + '  ' + json.dumps(style, ensure_ascii=False))
        return
    if item['summary'] and not item['documentation'].startswith(item['summary']):
        print(item['summary'])
    for label, value in _detail_fields(item):
        print(f'{label}  {value}')
    if item['documentation']:
        print()
        print(item['documentation'].rstrip('\n'))


def _cell_width(text):
    # Extension names can include wide characters, e.g. Chinese identifiers.
    return sum(2 if unicodedata.east_asian_width(c) in 'WF' else 1
               for c in text if not unicodedata.combining(c))


def _print_table(header, rows, *, numeric=None):
    # The final column is free text. Leave it unpadded and untruncated.
    lines = [header, *rows]
    widths = [max(_cell_width(row[i]) for row in lines) for i in range(len(header) - 1)]
    for row in lines:
        cells = []
        for i, width in enumerate(widths):
            padding = ' ' * (width - _cell_width(row[i]))
            cells.append(padding + row[i] if i == numeric else row[i] + padding)
        print('  '.join([*cells, row[-1]]))


def _print_catalog(kind, result):
    if kind in (None, 'inputs'):
        _print_table(('INPUT', 'SUMMARY'), [(i['name'], i['summary'] or '-') for i in result['inputs']])
        if kind is None:
            print()
    if kind in (None, 'parsers'):
        _print_table(('PARSER', 'SUMMARY'), [(i['name'], i['summary'] or '-') for i in result['parsers']])
        if kind is None:
            print()
    if kind in (None, 'renderer'):
        rows = [(i['stage'], i['name'], i['selector'], i['summary'] or '-') for i in result['renderer']]
        _print_table(('STAGE', 'RENDERER', 'SELECTOR', 'SUMMARY'), rows)
    if kind in (None, 'hooks'):
        if kind is None:
            print()
        rows = [(item['stage'], item['name'], item['summary'] or '-') for item in result['hooks']]
        _print_table(('STAGE', 'HOOK', 'SUMMARY'), rows)
    if kind == 'styles' or (kind is None and result['styles']):
        if kind is None:
            print()
            # Python callers may pass a compact overview with summaries only.
            if 'keys' not in result['styles'][0]:
                _print_table(('STYLE SET', 'SUMMARY'), [(s['name'], s['summary']) for s in result['styles']])
                return
        rows = [(item['name'], str(len(item['keys'])),
                 'global' if item['global_scope'] else ', '.join(item['rules']) or '-')
                for item in result['styles']]
        columns = ('STYLE SET', 'STYLES', 'RULES')
        if any(i.get('layouts') for i in result['styles']):
            columns += ('LAYOUTS',)
            rows = [(*row, ', '.join(item.get('layouts', ())) or '-')
                    for row, item in zip(rows, result['styles'])]
        _print_table(columns, rows, numeric=1)


def format_inspection(kind, result):
    if 'detail' in result:
        _print_detail(result['detail'])
        return
    if kind != 'pipeline':
        _print_catalog(kind, result)
        if kind is None:
            print('\nDetails  typeast inspect inputs NAME  |  typeast inspect parsers NAME  |  typeast inspect renderer NAME  |  typeast inspect hooks NAME  |  typeast inspect styles NAME')
        return
    print(f"{result['source']} -> {result['output']}")
    print("parser  " + result["parser"])
    print('profile  ' + (result['profile'] or '(default)'))
    if result['style_sets']:
        print('Styles  ' + ', '.join(result['style_sets']))
    for stage, names in result['queues'].items():
        print(f"{stage}  {', '.join(names) or '-'}")
    for child in result['templates'][1:]:
        print(f"template  {child['path']}  parser={child['parser']}")
        for stage, names in child['queues'].items():
            if names:
                print(f"  {stage}  {', '.join(names)}")
    for part in result['parts']:
        labels = ['#' + part['id']] if part['id'] else []
        labels.extend('.' + s for s in part['classes'])
        print(f"part  {' '.join(labels)}  {part['path']}")
    for binding in result['layouts']:
        targets = ', '.join(binding['writes']) or '-'
        print(f"layout  {binding['layout']}  {binding['path']}  writes={targets}")
    for line in rule_lines(result):
        print(line)
    print(f"Pandoc  {result['pandoc']}   Word steps  {result['requires_word']}")


def _explanation(rows, path_format):
    if not rows:
        yield '  No nodes match the selector.'
    for node in rows:
        trail = match_trail(node)
        reference = ''
        if 'final_index' in node:
            index = node['final_index']
            reference = 'removed' if index is None else f'final node {index}'
        if 'post_parse_index' in node:
            index = node['post_parse_index']
            reference = 'new' if index is None else f'post-parse node {index}'
        label = f"node {node['index']}" + (f" ({reference})" if reference else '')
        yield f"  {label}  {trail}  {path_format(node['path'])}"
        if not node['candidates']:
            yield '    No matching rules.'
        for row in node['candidates']:
            status = 'selected' if row['selected'] else 'overridden'
            if row['reason'] == 'equal_priority':
                status = 'tie'
            score = ','.join(map(str, row['specificity']))
            yield (f"    {status}  {row['stage']}  {row['name']}  {row['selector']}  "
                   f"key={row['key']}  plugin={row['plugin']}  specificity={score}  {row['reason']}")


def rule_lines(plan, *, path_format=str):
    final = plan.get('ast_stage') == 'final'
    if final:
        yield 'Executed transforms'
        if not plan['transforms']:
            yield '  None'
        for rule in plan['transforms']:
            yield (f"  {rule['when']}  {rule['name']}  {rule['selector']}  "
                   f"calls={rule['calls']}  deferred={rule['deferred']}")
        if plan['sections']:
            yield 'Logical section marks'
            for item in plan['sections']:
                yield (f"  {item['section_id']}  {item['transform']}  node {item['index']}  "
                       f"exclusive={item['exclusive']}  page-break={item['page_break']}  {path_format(item['path'])}")
    yield 'Final AST - Write and Layout plan' if final else 'Rule preview after post-parse'
    for rule in plan['rules']:
        yield f"  {rule['stage']}  {rule['name']}  {rule['selector']}  matches={rule['matches']}"
    if 'explain_post_parse' in plan:
        yield 'Selector matches after post-parse (preview)'
        yield from _explanation(plan['explain_post_parse'], path_format)
        yield 'Selector matches on the final AST'
    if 'explain' in plan:
        yield from _explanation(plan['explain'], path_format)
