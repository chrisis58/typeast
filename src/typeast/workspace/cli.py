import argparse
from contextlib import redirect_stderr, redirect_stdout
import json
from pathlib import Path
import sys

from typeast import DiagnosticError
from typeast.engine.arguments import add_assignments
from typeast.engine.json_values import check_json
from ._terminal import console_for, interactive, output_stream, use_rich
from ._versions import CLI_SCHEMA_VERSION
from .scaffold import STARTERS, _create_workspace


_QUERY_COMMANDS = ('init', 'parse', 'inspect')
_BUILD_COMMANDS = ('render', 'publish')
CONFIG_HELP = 'TOML file with [tool.typeast] (default: search upward for pyproject.toml)'


def _source_argument(command):
    command.add_argument('source', type=Path, help='Path to the Markdown template to process')


def _entry_options(command):
    command.add_argument('--profile', help='Select an entry profile instead of build.profile')
    command.add_argument('--input', metavar='PROVIDER[::SELECTOR]',
                         help='Select an input provider and optional selector (default: current workspace files)')


def _runtime_options(args):
    return dict(overrides=args.overrides, input=args.input, skip_hooks=args.skip_hooks)


def _help_options(argv, parser_class):
    # A plain --help remains usable outside a workspace. With --config, discover
    # the same extensions as inspect without resolving an entry or starting Pandoc.
    from .inspection import extension_registry
    probe = parser_class(add_help=False, allow_abbrev=False)
    probe.add_argument('--config', type=Path)
    args, _ = probe.parse_known_args(argv)
    source = next((Path(s) for s in argv if not s.startswith('-') and s.lower().endswith('.md')), Path.cwd())
    with redirect_stdout(sys.stderr if '--json' in argv else sys.stdout):
        engine = extension_registry(source, config=args.config)
    return engine.cli_options


def _ast_path(value):
    path = Path(value)
    if path.suffix.lower() != '.json':
        raise argparse.ArgumentTypeError('expected a .json file')
    return path


def _document_arguments(command, *, output=True, config_default=None):
    _source_argument(command)
    if output:
        command.add_argument('-o', '--output', type=Path, help='Override the configured DOCX path')
    command.add_argument('--config', type=Path, default=config_default, help=CONFIG_HELP)
    _entry_options(command)


def _progress_arguments(command):
    command.add_argument('--json', action='store_true',
                         help='Print one JSON result with the last stage, written paths, warnings and diagnostics')
    command.add_argument('--progress', choices=('auto', 'rich', 'plain'), default='auto',
                         help='Progress on stderr (auto uses Rich in interactive terminals)')
    command.add_argument('--quiet', action='store_true', help='Hide progress, including --progress rich')


def _format_argument(command, *, inherit=False):
    command.add_argument('--format', choices=('auto', 'rich', 'plain'),
                         default=argparse.SUPPRESS if inherit else 'auto',
                         help='Display results using Rich on terminals or plain text when redirected by default')


def _diagnostics(error):
    """Use the engine's primary error and ordered related diagnostics on every CLI surface."""
    return (error, *error.related) if isinstance(error, DiagnosticError) else (error,)


def _error(args, error, *, warning=False):
    warning_title = 'Preview warning' if warning and error.match else 'Warning'
    if use_rich(args.format, sys.stderr):
        from ._rich_output import print_error
        title = warning_title if warning else args.command.capitalize() + ' failed'
        print_error(console_for(sys.stderr), error, title=title, warning=warning)
    else:
        label = f'{warning_title} [{error.code}]' if warning else 'Error'
        print(f'{label}: {error}', file=sys.stderr)
        if isinstance(error, DiagnosticError) and (warning or error.match or error.origin) and error.hint:
            print(f'Hint: {error.hint}', file=sys.stderr)


def _run_clean(args):
    from .clean import clean

    def warn(paths):
        if use_rich(args.format, sys.stderr):
            from ._rich_output import print_busy
            print_busy(console_for(sys.stderr), paths)
        else:
            print('Skipped cleanup of busy workspace outputs: ' + ', '.join(paths), file=sys.stderr)

    preview: list[Path] | None = [] if args.dry_run else None
    try:
        output, count = clean(args.config, dry_run=args.dry_run, on_busy=warn,
                              on_remove=preview.append if preview is not None else None)
    except (ValueError, OSError, RuntimeError, ImportError) as error:
        for item in _diagnostics(error):
            _error(args, item)
        raise SystemExit(1) from None
    if use_rich(args.format, sys.stdout):
        from ._rich_output import print_cleanup
        print_cleanup(console_for(sys.stdout), output, count, preview=preview)
    else:
        if preview is not None:
            for path in preview:
                print(path)
        action = 'Would remove' if args.dry_run else 'Removed'
        print(f"{action} {count} item{'s' if count != 1 else ''} from {output}")


class _BuildEvents:
    """Observe this invocation only, including outputs committed before a later failure."""

    def __init__(self, display=None, *, show_warnings=False):
        self.display = display
        self.show_warnings = show_warnings
        self.stage = None
        self.outputs = []
        self.warnings = []

    def __call__(self, message):
        if self.display is not None:
            self.display(message)

    def on_progress_event(self, event):
        if event.kind == 'stage':
            self.stage = event.name
        elif event.kind == 'output':
            self.outputs.append(dict(name=event.name, path=str(event.path)))
        elif event.kind == 'warning' and event.diagnostic is not None:
            self.warnings.append(event.diagnostic)
            if self.show_warnings:
                print(event.name, file=sys.stderr)
        if self.display is not None:
            self.display.on_progress_event(event)

    def result(self):
        return dict(stage=self.stage, outputs=self.outputs, warnings=self.warnings)

    def parse_result(self):
        # PARSE can commit one AST before the input provider finishes closing.
        result = dict(warnings=self.warnings) if self.warnings else {}
        if self.outputs:
            result['output'] = self.outputs[0]['path']
        return result


def _query(args, events):
    if args.command == 'init':
        no_input = True if (args.json or args.no_input) else None
        return _create_workspace(
            args.project_slug,
            output_dir=args.output_dir,
            starter=args.starter,
            lang=args.lang,
            no_input=no_input,
            overwrite=args.overwrite,
        )
    if args.command == 'parse':
        from typeast.engine.sources import source_name
        from .inputs import input_origin
        from .pipeline import _parse_entry
        tree = _parse_entry(args.source, config=args.config, profile=args.profile,
                            output=args.output, progress=events, **_runtime_options(args))
        return dict(source=str(tree.entry), profile=tree.profile, input=input_origin(tree),
                    resource_base=source_name(tree.entry.parent, tree.config.parent), **events.parse_result())
    from .inspection import _pipeline_plan, inspect_extensions
    if args.kind == 'pipeline':
        plan, word_steps, warnings = _pipeline_plan(
            args.source, config=args.config, profile=args.profile, output=args.output,
            explain=args.explain, final=args.final, **_runtime_options(args))
        if not args.json:
            plan['word_steps'] = word_steps
            for warning in warnings:
                _error(args, warning, warning=True)
        return plan
    return inspect_extensions(args.kind, name=getattr(args, 'name', None),
                              config=args.config, builtins=args.builtins, compact=args.json, lang=args.lang)


def _query_name(command, kind):
    return f'{command} {kind}' if kind else command


def _write_json(command, *, result=None, error=None):
    payload = dict(schema_version=CLI_SCHEMA_VERSION, command=command, ok=error is None, diagnostics=[])
    if error is not None:
        payload['diagnostics'] = [item.as_dict() for item in _diagnostics(error)]
        if error.coverage is not None:
            payload['coverage'] = error.coverage
    if result is not None:
        payload.update(result)
    if error is not None and (error.coverage is not None or error.warnings):
        payload['warnings'] = [*payload.get('warnings', ()), *(item.as_dict() for item in error.warnings)]
    # Encode the complete response first. Never append an error to partial JSON.
    stream = output_stream(sys.stdout, force_utf8=True)
    try:
        check_json(payload, 'response')
        text = json.dumps(payload, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError, RecursionError) as cause:
        field = getattr(cause, 'field', 'response')
        detail = DiagnosticError('validation_error', f'Invalid JSON response at {field}: {cause}',
                                 field=field, hint='Check extension declarations and diagnostic values.')
        # Preserve independently valid evidence, including any committed output.
        fallback = dict(schema_version=CLI_SCHEMA_VERSION, command=command, ok=False, diagnostics=[])
        for key in ('diagnostics', 'stage', 'coverage', 'warnings', 'outputs', 'output'):
            if key in payload:
                try:
                    check_json(payload[key], key)
                    json.dumps(payload[key], allow_nan=False)
                except (TypeError, ValueError, RecursionError):
                    continue
                fallback[key] = payload[key]
        fallback['diagnostics'].append(detail.as_dict())
        print(json.dumps(fallback, allow_nan=False), file=stream, flush=True)
        raise SystemExit(1) from None
    print(text, file=stream, flush=True)


def _diagnostic(args, error):
    from .inputs import failure_diagnostic

    path = (getattr(error, 'filename', None) or getattr(args, 'source', None)
            or getattr(args, 'output_dir', None) or getattr(args, 'config', None))
    return failure_diagnostic(error, path=path,
                              hint='Check workspace settings, template metadata and plugin declarations.')


def _run_query(args):
    command = _query_name(args.command, getattr(args, 'kind', None))
    events = _BuildEvents(show_warnings=not args.json) if args.command == 'parse' else None
    try:
        # Keep ordinary plugin print() output away from the machine-readable stream.
        with redirect_stdout(sys.stderr if args.json else sys.stdout):
            result = _query(args, events)
    except Exception as error:
        error = _diagnostic(args, error)
        if command == 'inspect pipeline' and error.coverage is None:
            error.coverage = dict(executed=[], planned=[])
        partial = events.parse_result() if events else {}
        if args.json:
            _write_json(command, result=partial, error=error)
        else:
            if 'output' in partial:
                print('AST: ' + partial['output'], file=sys.stderr)
            for item in _diagnostics(error):
                _error(args, item)
            for warning in error.warnings:
                _error(args, warning, warning=True)
        raise SystemExit(1) from None
    if args.json:
        _write_json(command, result=result)
    elif use_rich(args.format, sys.stdout):
        console = console_for(sys.stdout)
        if args.command == 'init':
            from ._rich_output import print_workspace
            print_workspace(console, result)
        elif args.command == 'parse':
            from ._rich_output import print_parse
            print_parse(console, result)
        else:
            from ._rich_inspection import print_inspection
            print_inspection(console, args.kind, result)
    elif args.command == 'init':
        print('Workspace created: ' + result['path'])
        for name in result['files']:
            print('  ' + name)
    elif args.command == 'parse':
        print('Template parsed: ' + result['source'])
        if 'output' in result:
            print('AST: ' + result['output'])
    else:
        from .inspection import format_inspection
        format_inspection(args.kind, result)


def _parse_args(argv: list[str]) -> argparse.Namespace:
    # argparse can fail before it reaches --json. A token after -- is positional.
    options = argv[:argv.index('--')] if '--' in argv else argv
    json_query = '--json' in options and options[0] in (*_QUERY_COMMANDS, *_BUILD_COMMANDS)
    args = argparse.Namespace()

    class Parser(argparse.ArgumentParser):
        def error(self, message):
            if not json_query:
                super().error(message)
            # A failing subparser has not yet copied its kind to the root namespace.
            kind = next((name for name, sub in kinds.choices.items() if sub is self), getattr(args, 'kind', None))
            command = _query_name(argv[0], kind)
            error = DiagnosticError('invalid_arguments', message, hint=f'Run typeast {command} --help.')
            _write_json(command, error=error)
            self.exit(2)

    parser = Parser(description='Build Markdown in a workspace. Choose parse, render or publish '
                                'to stop at the corresponding phase of one build.')
    commands = parser.add_subparsers(dest='command', required=True)
    init = commands.add_parser('init', help='Create a new workspace from the bundled starter template')
    _format_argument(init)
    init.add_argument('project_slug', nargs='?',
                      help='Workspace name or . to initialize here and extend an existing pyproject.toml')
    init.add_argument('-o', '--output-dir', type=Path, default=Path('.'),
                      help='Parent directory, or the workspace itself for init . (default: current directory)')
    init.add_argument('--starter', choices=STARTERS,
                      help='Create manuscripts (default), a standalone plugin, or both')
    init.add_argument('--lang', choices=('en', 'zh-CN', 'zh'),
                      help='Sample language: en or zh-CN (shorthand: zh)')
    init.add_argument('--no-input', action='store_true',
                      help='Skip interactive prompts and use defaults for unspecified options')
    init.add_argument('--overwrite', action='store_true',
                      help='Replace conflicting starter files (init . always preserves pyproject.toml)')
    init.add_argument('--json', action='store_true',
                      help='Emit structured JSON output (implies --no-input)')
    parse = commands.add_parser(
        'parse', help='Run through post-parse and validate source parameters',
        description='Load the workspace, assemble the document, run post-parse hooks and validate parameters. '
                    'Stops before pre-render. Use inspect pipeline to preview rule matches.')
    _document_arguments(parse, output=False)
    parse.add_argument('-o', '--output', type=_ast_path, metavar='FILE.json',
                       help='Export standard Pandoc JSON after post-parse to a new file. By default no file is written.')
    _format_argument(parse)
    parse.add_argument('--json', action='store_true', help='Emit structured diagnostics and paths on stdout')
    render = commands.add_parser('render', help='Run through post-render and write an intermediate DOCX')
    _document_arguments(render)
    _progress_arguments(render)
    publish = commands.add_parser('publish', help='Run through post-publish and save the DOCX and build report')
    _document_arguments(publish)
    publish.add_argument('--keep-intermediate', action='store_true',
                         help='Save the DOCX produced by post-render before publishing')
    _progress_arguments(publish)
    inspect = commands.add_parser('inspect', help='List extensions or preview a publication pipeline')
    _format_argument(inspect)
    inspect.add_argument('--config', type=Path, help=CONFIG_HELP)
    inspect.add_argument('--builtins', action='store_true', help='Skip workspace plugins')
    inspect.add_argument('--json', action='store_true', help='Emit a compact overview as JSON')
    languages = ('en', 'zh-CN', 'zh')
    language_help = 'Documentation language for extension details (default: en)'
    inspect.add_argument('--lang', choices=languages, default='en', help=language_help)
    kinds = inspect.add_subparsers(dest='kind')
    for kind in ('inputs', 'parsers', 'renderer', 'hooks', 'styles'):
        label = 'Renderer rules' if kind == 'renderer' else kind
        catalog = kinds.add_parser(kind, help=f'List registered {label} or show one by name')
        _format_argument(catalog, inherit=True)
        name_help = ('Use transform::NAME, write::NAME or layout::NAME. A unique NAME also works.'
                     if kind == 'renderer' else 'Show one extension or style set')
        catalog.add_argument('name', nargs='?', help=name_help)
        catalog.add_argument('--config', type=Path, default=argparse.SUPPRESS, help=CONFIG_HELP)
        catalog.add_argument('--builtins', action='store_true', default=argparse.SUPPRESS, help='Skip workspace plugins')
        catalog.add_argument('--lang', choices=languages, default=argparse.SUPPRESS, help=language_help)
        catalog.add_argument('--json', action='store_true', default=argparse.SUPPRESS)
    plan = kinds.add_parser('pipeline', help='Preview a publication plan after post-parse or inspect the final AST',
                            description='Preview rule matches and report independent diagnostics. '
                                        'Preview conflicts are warnings. Use --final to confirm them before DOCX writing.')
    _format_argument(plan, inherit=True)
    _document_arguments(plan, config_default=argparse.SUPPRESS)
    plan.add_argument('--final', action='store_true',
                      help='Run pre-render, Transform and defer, then check Write and Layout matches without creating a DOCX')
    plan.add_argument('--explain', metavar='SELECTOR',
                      help='Explain matching and overridden rules. With --final, compare post-parse and final nodes')
    plan.add_argument('--json', action='store_true', default=argparse.SUPPRESS)
    cleanup = 'Empty output-dir, including manual edits, hidden files and subdirectories. Keep the directory itself.'
    c = commands.add_parser('clean', help=cleanup, description=cleanup)
    _format_argument(c)
    c.add_argument('--dry-run', action='store_true', help='List files, links and directories without removing them')
    c.add_argument('--config', type=Path, help=CONFIG_HELP)
    registry = None
    if (options and (options[0] in ('parse', 'render', 'publish') or (options[0] == 'inspect' and 'pipeline' in options))
            and ('-h' in options or '--help' in options)):
        try:
            registry = _help_options(options, Parser)
        except (ValueError, ImportError, OSError) as error:
            parser.error(str(error))
    for command in (parse, render, publish, plan):
        add_assignments(command, argv, registry=registry)
    parser.parse_args(argv, namespace=args)
    if args.command == 'inspect' and args.builtins and (args.config or args.kind == 'pipeline'):
        inspect.error('--builtins cannot be combined with --config or pipeline')
    return args


def _run_build(args):
    progress = events = None
    try:
        from .progress import ConsoleProgress
        progress = ConsoleProgress(quiet=args.quiet, mode=args.progress, command=args.command, source=args.source)
        if args.json:
            events = _BuildEvents(None if args.quiet else progress)
        with redirect_stdout(sys.stderr if args.json else sys.stdout), progress:
            options = dict(output=args.output, config=args.config, profile=args.profile,
                           progress=events or progress, **_runtime_options(args))
            if args.command == 'publish':
                from .api import publish
                result = publish(args.source, keep_intermediate=args.keep_intermediate, **options)
            else:
                from .pipeline import render
                result = render(args.source, **options)
    except Exception as error:
        error = _diagnostic(args, error)
        if args.json:
            partial = events.result() if events is not None else None
            _write_json(args.command, result=partial, error=error)
        else:
            for item in _diagnostics(error):
                if progress is None:
                    print('Error: ' + str(item), file=sys.stderr)
                else:
                    progress.error(item)
        raise SystemExit(1) from None
    if events:
        _write_json(args.command, result=events.result())
    elif not progress.uses_live_display or not interactive(sys.stdout):
        print('DOCX: ' + str(result))


def main(argv=None):
    # Apply the same UTF-8 policy to argparse, plain text, Rich, JSON and plugin messages.
    with redirect_stdout(output_stream(sys.stdout)), redirect_stderr(output_stream(sys.stderr)):
        args = _parse_args(list(sys.argv[1:] if argv is None else argv))
        if args.command in _QUERY_COMMANDS:
            return _run_query(args)
        if args.command == 'clean':
            return _run_clean(args)
        return _run_build(args)


if __name__ == '__main__':
    raise SystemExit(main())
