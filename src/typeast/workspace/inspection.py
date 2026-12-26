"""Discover installed extensions and describe the effective workspace pipeline."""
from collections.abc import Mapping
import inspect
import json
import unicodedata
from importlib import import_module, resources
from pathlib import Path

from typeast.engine.bindings import is_expanded
from typeast.engine.diagnostics import DiagnosticError
from typeast.engine.extensions import HOOK_KINDS
from .config import resolve_workspace
from .pipeline import WorkspaceEngine, initialize_workspace
from .review import disable_review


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
    owner = callback if hasattr(callback, '__qualname__') else type(callback)
    module = owner.__module__
    if module.startswith('_typeast_local_'):
        module = module.partition('.')[2]
    return dict(source=f'{module}.{owner.__qualname__}',
                signature=signature)


def _parser(engine, name, *, detail=False):
    handler = engine.parsers[name]
    return dict(**_metadata(handler.__typeast_parser__, handler, detail=detail), **_implementation(handler))


def _renderer(engine, name, *, detail=False):
    handler = engine.renderers[name]
    callback = handler if inspect.isroutine(handler) else handler.render
    declaration = handler.__typeast_renderer__
    return dict(styles=list(engine._styles.by_renderer.get(name, ())),
                section=declaration.section, page_break=declaration.pagination(declaration.section),
                **_metadata(declaration, callback, owner=handler, detail=detail),
                **_implementation(callback))


def _layout(engine, name, *, detail=False):
    handler = engine.layouts[name]
    declaration = handler.__typeast_layout__
    writes = 'dynamic' if callable(declaration.writes) else list(declaration.writes)
    return dict(writes=writes, styles=[item.name for item in declaration.styles],
                **_metadata(declaration, handler, detail=detail), **_implementation(handler))


def _alias(engine, alias, *, detail=False):
    return dict(target=alias.renderer, parser=alias.parser,
                source=engine.alias_sources[alias.name], **_metadata(alias, detail=detail))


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
    consumers = sorted(key for key, names in engine._styles.by_renderer.items() if name in names)
    users = [key for key in consumers if not key.startswith('layout:')]
    layouts = [key[7:] for key in consumers if key.startswith('layout:')]
    size = len(group.styles)
    summary = f"{size} style{'s' if size != 1 else ''}  " + (', '.join(consumers) if scope else 'global')
    result = dict(name=name, summary=summary, global_scope=not scope, renderers=users,
                  keys=[spec.key for spec in group.styles])
    if layouts:
        result['layouts'] = layouts
    if detail:
        # StyleSpec recursively freezes nested option maps. Expose JSON values, not Pandoc nodes.
        result['styles'] = {spec.key: dict(type=spec.kind, display_name=spec.display_name,
                                           options=_style_value(spec.options))
                            for spec in group.styles}
    return result


def _detail(engine, kind, name):
    if kind == 'parsers' and name in engine.parsers:
        return dict(kind='parser', **_parser(engine, name, detail=True))
    if kind == 'renderers':
        if name in engine.renderers:
            return dict(kind='renderer', **_renderer(engine, name, detail=True))
        if name in engine._aliases:
            alias = engine._aliases[name]
            target = _renderer(engine, alias.renderer)
            return dict(kind='alias', **_alias(engine, alias, detail=True), target_renderer=target)
    if kind == 'layouts' and name in engine.layouts:
        return dict(kind='layout', **_layout(engine, name, detail=True))
    if kind == 'hooks' and name in engine._hooks:
        return dict(kind='hook', **_hook(engine, engine._hooks[name], detail=True))
    if kind == 'styles' and name in engine._styles.groups:
        return dict(kind='style_set', **_style_set(engine, name, detail=True))
    item = {'parsers': 'parser', 'renderers': 'renderer', 'layouts': 'layout', 'hooks': 'hook', 'styles': 'style_set'}[kind]
    label = item.replace('_', ' ')
    raise DiagnosticError(f'unknown_{item}', f'Unknown {label}: {name!r}', field=item,
                          path=engine.config_path, hint=f'List registered names with typeast inspect {kind}.')


def inspect_extensions(kind=None, *, name=None, config=None, builtins=False, compact=True, lang='en'):
    """Load the registry without parsing a document or invoking a lifecycle hook.

    For named extensions, zh-CN (or zh) prefers a sibling .zh-CN.md resource.
    Only the combined overview is compact by default. Text tables need the
    full style records to distinguish counts, users and global scope.
    """
    if lang not in ('en', 'zh', 'zh-CN'):
        raise ValueError('Expected documentation language en, zh-CN or zh')
    if kind not in (None, 'parsers', 'renderers', 'layouts', 'hooks', 'styles') or (kind is None and name is not None):
        raise ValueError('Expected parsers, renderers, layouts, hooks or styles for extension details')
    if builtins and config is not None:
        raise ValueError('Choose either --builtins or --config')
    project = None
    if not builtins:
        try:
            project = resolve_workspace(Path.cwd(), config)
        except DiagnosticError as error:
            if config is not None or error.code != 'workspace_not_found':
                raise
    path = project.path if project else None
    root = path.parent if path else Path.cwd()
    engine = WorkspaceEngine(root, None, project.settings if project else {}, config_path=path)
    result = {'config': str(path) if path else None}
    if name is not None:
        detail = _detail(engine, kind, name)
        if detail.get('docs'):
            detail['docs'], detail['documentation'] = _read_docs(detail['docs'], lang, engine.local_packages)
        result['detail'] = detail
        return result
    if kind in (None, 'parsers'):
        result['parsers'] = [_parser(engine, name) for name in sorted(engine.parsers)]
    if kind in (None, 'renderers'):
        result['renderers'] = [_renderer(engine, name) for name in sorted(engine.renderers)]
        result['aliases'] = [_alias(engine, alias) for _, alias in sorted(engine._aliases.items())]
    if kind in (None, 'layouts'):
        result['layouts'] = [_layout(engine, name) for name in sorted(engine.layouts)]
    if kind in (None, 'hooks'):
        result['hooks'] = [_hook(engine, step) for stage in HOOK_KINDS
                           for _, step in sorted(engine._hooks.items()) if step.stage == stage]
    if kind in (None, 'styles'):
        result['styles'] = [_style_set(engine, key) for key in sorted(engine._styles.groups)]
    if kind is None and compact:
        for group in ('parsers', 'renderers', 'aliases', 'layouts', 'hooks', 'styles'):
            result[group] = [{key: item[key] for key in ('name', 'summary', 'stage', 'target', 'parser') if key in item}
                             for item in result[group]]
    return result


class _PlanEngine(WorkspaceEngine):
    """Observe the real assembly, including dynamically generated child templates."""

    def __init__(self, *args, **kwargs):
        self.templates = []
        self.parts = []
        self.ast_schedule = {}
        self.no_diff = False
        super().__init__(*args, **kwargs)

    def resolve_template(self, template):
        requested, requested_parser = template.renderer, template.params.get("parser", template.parser)
        template = super().resolve_template(template)
        replay = is_expanded(template.params)
        queues = {stage: [] for stage in ('pre-parse', 'post-parse', 'pre-render')}
        self.templates.append(dict(path=str(template.path), requested_renderer=requested,
                                   requested_parser=requested_parser, parser='markdown' if replay else template.parser,
                                   renderer=template.renderer, replay=replay, queues=queues))
        return template

    def _apply_build_options(self, template):
        super()._apply_build_options(template)
        if self.no_diff and template.path == self.entry:
            disable_review(self)

    def _parse_queue(self, build, stage):
        # Record the entry queues before parsing the template.
        steps = super()._parse_queue(build, stage)
        self.templates[-1]['queues'][stage] = [name for name, _ in steps]
        return steps

    def _finish_parse(self, root, tree, ast_steps, *, run_pre_render):
        result = super()._finish_parse(root, tree, ast_steps, run_pre_render=run_pre_render)
        self.templates[0].update(parser=root.parser, renderer=root.renderer)
        paths = [part['path'] for part in self.parts]
        self.ast_schedule = {
            stage: [dict(name=name, paths=paths) for name, _ in steps]
            for stage, steps in ast_steps.items()
        }
        return result


def inspect_pipeline(source=None, *, config=None, profile=None, output=None, no_diff=False):
    """Execute check through post-parse and return a JSON-compatible plan for publication."""
    plan, _ = _pipeline_plan(source, config=config, profile=profile, output=output, no_diff=no_diff)
    return plan


def _pipeline_plan(source, *, config, profile, output, no_diff):
    """Collect per-hook Word requirements in the same pass, outside the public plan."""
    engine, source_root, version = initialize_workspace(source, config, profile=profile, engine_type=_PlanEngine)
    engine.no_diff = no_diff
    engine.check_assembly()
    relative = engine.entry.relative_to(source_root)
    destination = (Path(output) if output else engine.output_path(relative)).resolve()
    if destination.suffix.lower() != '.docx':
        raise DiagnosticError('invalid_output', 'output must use .docx', path=destination,
                              field='output', hint='Choose a DOCX path.')
    entry = engine.templates[0]
    queues = {**entry['queues'], 'post-render': [step.name for step in engine.post_render],
              'pre-publish': [step.name for step in engine.pre_publish],
              'post-publish': [step.name for step in engine.post_publish]}
    word_steps = {step.name for step in (*engine.pre_publish, *engine.post_publish) if step.requires_word}
    plan = dict(source=str(engine.entry), config=str(engine.config_path), profile=profile,
                parser=entry['parser'], requested_parser=entry['requested_parser'],
                requested_renderer=entry['requested_renderer'], renderer=entry['renderer'],
                queues=queues, style_sets=engine.active_style_sets,
                templates=engine.templates, parts=engine.parts, layouts=engine.layout_bindings,
                bindings=engine.bindings, ast_schedule=engine.ast_schedule,
                output=str(destination),
                output_read_only=engine.output_read_only, pandoc=version,
                requires_word=bool(word_steps),
                plugins=[item['factory'] for item in engine.config.get('plugins', [])])
    return plan, word_steps


def _detail_fields(item):
    yield 'Source', item['source'] + (item.get('signature') or '')
    if item.get('writes'):
        yield 'Writes', 'dynamic' if item['writes'] == 'dynamic' else ', '.join(item['writes'])
    if 'target' in item:
        target = item['target_renderer']
        yield 'Target', f"{item['target']}  {target['source']}{target['signature'] or ''}"
        yield 'Parser', item['parser']
    target = item.get('target_renderer', item)
    if 'section' in target:
        yield 'Section', f"{target['section']}  Page break  {target['page_break']}"
    if target.get('styles'):
        yield 'Styles', ', '.join(target['styles'])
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
        print('Renderers  ' + (', '.join(item['renderers']) or '-'))
        if item.get('layouts'):
            print('Layouts  ' + ', '.join(item['layouts']))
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
    if kind in (None, 'parsers'):
        _print_table(('PARSER', 'SUMMARY'), [(i['name'], i['summary'] or '-') for i in result['parsers']])
        if kind is None:
            print()
    if kind in (None, 'renderers'):
        rows = [(item['name'], item['summary'] or '-') for item in result['renderers']]
        rows.extend((f"{item['name']} -> {item['target']}", item['summary'] or '-')
                    for item in result['aliases'])
        _print_table(('RENDERER', 'SUMMARY'), rows)
    if kind in (None, 'layouts'):
        if kind is None:
            print()
        _print_table(('LAYOUT', 'SUMMARY'), [(i['name'], i['summary'] or '-') for i in result['layouts']])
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
                 'global' if item['global_scope'] else ', '.join(item['renderers']) or '-')
                for item in result['styles']]
        columns = ('STYLE SET', 'STYLES', 'RENDERERS')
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
            print('\nDetails  typeast inspect parsers NAME  |  typeast inspect renderers NAME  |  typeast inspect layouts NAME  |  typeast inspect hooks NAME  |  typeast inspect styles NAME')
        return
    print(f"{result['source']} -> {result['output']}")
    print("parser  " + result["parser"])
    print(f"renderer  {result['requested_renderer']} -> {result['renderer']}")
    print('profile  ' + (result['profile'] or '(default)'))
    if result['style_sets']:
        print('Styles  ' + ', '.join(result['style_sets']))
    for stage, names in result['queues'].items():
        print(f"{stage}  {', '.join(names) or '-'}")
    for child in result['templates'][1:]:
        print(f"template  {child['requested_renderer']} -> {child['renderer']}  {child['path']}  parser={child['parser']}")
        for stage, names in child['queues'].items():
            if names:
                print(f"  {stage}  {', '.join(names)}")
    for part in result['parts']:
        print(f"part  {part['renderer']}  {part['path']}")
    for binding in result['layouts']:
        targets = ', '.join(binding['writes']) or '-'
        print(f"layout  {binding['layout']}  {binding['path']}  writes={targets}")
    for binding in result['bindings']:
        print(f"div  {binding['renderer']}  {binding['path']}  {binding['id']}")
    print(f"Pandoc  {result['pandoc']}   Word steps  {result['requires_word']}")
