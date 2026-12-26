import argparse
from contextlib import redirect_stdout
import json
from pathlib import Path
import sys

from typeast.engine.diagnostics import DiagnosticError
from typeast.engine.metadata import parse_overrides
from ._terminal import console_for, use_rich
from .scaffold import STARTERS, _create_workspace


CONFIG_HELP = 'TOML file with [tool.typeast] (default: search upward for pyproject.toml)'


def _source_argument(command):
    command.add_argument('source', type=Path, help='Path to the Markdown template to process')


def _entry_options(command):
    command.add_argument('--profile', help='Select an entry profile instead of build.profile')
    command.add_argument('--set', dest='overrides', action='append', default=[], metavar='KEY=VALUE',
                         help='Override an entry parameter with a YAML value (dotted key, repeatable)')


def _document_arguments(command, *, config_default=None):
    _source_argument(command)
    command.add_argument('-o', '--output', type=Path, help='Override the configured DOCX path')
    command.add_argument('--config', type=Path, default=config_default, help=CONFIG_HELP)
    _entry_options(command)


def _progress_arguments(command):
    command.add_argument('--progress', choices=('auto', 'rich', 'plain'), default='auto',
                         help='Progress on stderr (auto uses Rich in interactive terminals)')
    command.add_argument('--quiet', action='store_true', help='Hide progress, including --progress rich')


def _format_argument(command, *, inherit=False):
    command.add_argument('--format', choices=('auto', 'rich', 'plain'),
                         default=argparse.SUPPRESS if inherit else 'auto',
                         help='Display results using Rich on terminals or plain text when redirected by default')


def _error(args, error):
    if use_rich(args.format, sys.stderr):
        from ._rich_output import print_error
        print_error(console_for(sys.stderr), error, title=args.command.capitalize() + ' failed')
    else:
        print(f'Error: {error}', file=sys.stderr)


def _run_clean(args):
    from .clean import clean

    def warn(paths):
        from ._rich_output import print_busy
        print_busy(console_for(sys.stderr), paths)

    try:
        output, removed = clean(args.config, on_busy=warn if use_rich(args.format, sys.stderr) else None)
    except (ValueError, OSError, RuntimeError, ImportError) as error:
        _error(args, error)
        raise SystemExit(1) from None
    if use_rich(args.format, sys.stdout):
        from ._rich_output import print_cleanup
        print_cleanup(console_for(sys.stdout), output, removed)
    else:
        print(f'Removed {removed} build file(s) from {output}')


def _query(args):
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
    if args.command == 'check':
        from .pipeline import _checked_entry
        path, profile = _checked_entry(args.source, config=args.config, profile=args.profile,
                                       overrides=parse_overrides(args.overrides))
        return dict(source=str(path), profile=profile)
    from .inspection import _pipeline_plan, inspect_extensions
    if args.kind == 'pipeline':
        plan, word_steps = _pipeline_plan(args.source, config=args.config, profile=args.profile,
                                          overrides=parse_overrides(args.overrides),
                                          output=args.output, no_diff=args.no_diff)
        if not args.json:
            plan['word_steps'] = word_steps
        return plan
    return inspect_extensions(args.kind, name=getattr(args, 'name', None),
                              config=args.config, builtins=args.builtins, compact=args.json, lang=args.lang)


def _write_json(payload):
    text = json.dumps(payload, ensure_ascii=False) + '\n'
    # Windows pipes may default to a legacy code page. Keep the CLI wire format
    # UTF-8 without changing the encoding of a caller's redirected text stream.
    buffer = getattr(sys.stdout, 'buffer', None)
    if buffer is None:
        sys.stdout.write(text)
    else:
        buffer.write(text.encode('utf-8', errors='backslashreplace'))
        buffer.flush()


def _run_query(args):
    command = args.command
    if command == 'inspect' and args.kind:
        command += ' ' + args.kind
    envelope = dict(schema_version=1, command=command, ok=True, diagnostics=[])
    try:
        # Keep ordinary plugin print() output away from the machine-readable stream.
        with redirect_stdout(sys.stderr if args.json else sys.stdout):
            result = _query(args)
    except Exception as error:
        if not isinstance(error, DiagnosticError):
            path = (
                getattr(error, 'filename', None)
                or getattr(args, 'source', None)
                or getattr(args, 'output_dir', None)
                or getattr(args, 'config', None)
            )
            code = 'io_error' if isinstance(error, OSError) else 'validation_error'
            error = DiagnosticError(code, str(error) or type(error).__name__, path=path,
                                    hint='Check workspace settings, template metadata and plugin declarations.')
        if args.json:
            _write_json({**envelope, 'ok': False, 'diagnostics': [error.as_dict()]})
        else:
            _error(args, error)
        raise SystemExit(1) from None
    if args.json:
        _write_json({**envelope, **result})
    elif use_rich(args.format, sys.stdout):
        console = console_for(sys.stdout)
        if args.command == 'init':
            from ._rich_output import print_workspace
            print_workspace(console, result)
        elif args.command == 'check':
            from ._rich_output import print_check
            print_check(console, result)
        else:
            from ._rich_inspection import print_inspection
            print_inspection(console, args.kind, result)
    elif args.command == 'init':
        print('Workspace created: ' + result['path'])
        for name in result['files']:
            print('  ' + name)
    elif args.command == 'check':
        print('Template check passed: ' + result['source'])
    else:
        from .inspection import format_inspection
        format_inspection(args.kind, result)


def main(argv=None):
    parser = argparse.ArgumentParser(description='Build Markdown using workspace configuration')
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
    b = commands.add_parser('publish', help='Render, publish and run the configured post-publish actions')
    _document_arguments(b)
    b.add_argument('--keep-intermediate', action='store_true',
                   help='Save the DOCX produced by post-render before publishing')
    _progress_arguments(b)
    b.add_argument('--no-diff', action='store_true',
                   help='Build current content without running Git comparison')
    b.add_argument('--diff-base', metavar='COMMIT',
                   help='Base Git commit (default: HEAD; no repository/commit renders without marks)')
    b.add_argument('--diff-target', help='Target Git commit (default: working tree)')
    b.add_argument('--diff-deletions', choices=('comments', 'strike'),
                   help='Show deleted text as comments (default) or ordinary red strikethrough')
    render = commands.add_parser('render', help='Render and process an intermediate DOCX without publishing')
    _document_arguments(render)
    _progress_arguments(render)
    check = commands.add_parser('check', help='Check template assembly through post-parse')
    _format_argument(check)
    _source_argument(check)
    check.add_argument('--config', type=Path, help=CONFIG_HELP)
    _entry_options(check)
    check.add_argument('--json', action='store_true', help='Emit structured diagnostics')
    inspect = commands.add_parser('inspect', help='List extensions or preview a publication pipeline')
    _format_argument(inspect)
    inspect.add_argument('--config', type=Path, help=CONFIG_HELP)
    inspect.add_argument('--builtins', action='store_true', help='Skip workspace plugins')
    inspect.add_argument('--json', action='store_true', help='Emit a compact overview as JSON')
    languages = ('en', 'zh-CN', 'zh')
    language_help = 'Documentation language for extension details (default: en)'
    inspect.add_argument('--lang', choices=languages, default='en', help=language_help)
    kinds = inspect.add_subparsers(dest='kind')
    for kind in ('parsers', 'renderers', 'layouts', 'hooks', 'styles'):
        catalog = kinds.add_parser(kind, help=f'List registered {kind} or show one by name')
        _format_argument(catalog, inherit=True)
        catalog.add_argument('name', nargs='?', help='Show one extension or style set')
        catalog.add_argument('--config', type=Path, default=argparse.SUPPRESS, help=CONFIG_HELP)
        catalog.add_argument('--builtins', action='store_true', default=argparse.SUPPRESS, help='Skip workspace plugins')
        catalog.add_argument('--lang', choices=languages, default=argparse.SUPPRESS, help=language_help)
        catalog.add_argument('--json', action='store_true', default=argparse.SUPPRESS)
    plan = kinds.add_parser('pipeline', help='Resolve queues and outputs through post-parse')
    _format_argument(plan, inherit=True)
    _document_arguments(plan, config_default=argparse.SUPPRESS)
    plan.add_argument('--no-diff', action='store_true')
    plan.add_argument('--json', action='store_true', default=argparse.SUPPRESS)
    c = commands.add_parser('clean', help='Remove build products from the configured output directory')
    _format_argument(c)
    c.add_argument('--config', type=Path, help=CONFIG_HELP)
    verify = commands.add_parser('verify', help='Verify an existing DOCX using the configured validator')
    verify.add_argument('source', type=Path)
    verify.add_argument('--config', type=Path, help=CONFIG_HELP)
    _progress_arguments(verify)
    args = parser.parse_args(argv)
    if args.command == 'inspect' and args.builtins and (args.config or args.kind == 'pipeline'):
        inspect.error('--builtins cannot be combined with --config or pipeline')
    if args.command in ('init', 'check', 'inspect'):
        return _run_query(args)
    if args.command == 'clean':
        return _run_clean(args)
    progress = None
    try:
        from .progress import ConsoleProgress
        progress = ConsoleProgress(quiet=args.quiet, mode=args.progress, command=args.command,
                                   source=args.source)
        if args.command == 'publish':
            from .api import publish
            review = {'diff_target': args.diff_target, 'diff_deletions': args.diff_deletions}
            if args.no_diff:
                if any(value is not None for value in (args.diff_base, args.diff_target, args.diff_deletions)):
                    b.error('--no-diff cannot be combined with --diff-base, --diff-target or --diff-deletions')
                review['diff_base'] = None
            elif args.diff_base is not None:
                review['diff_base'] = args.diff_base
            with progress:
                result = publish(args.source, output=args.output, config=args.config,
                                 progress=progress, profile=args.profile, overrides=parse_overrides(args.overrides),
                                 keep_intermediate=args.keep_intermediate, **review)
            print('DOCX: ' + str(result))
        elif args.command == 'render':
            from .pipeline import render
            with progress:
                result = render(args.source, output=args.output, config=args.config, profile=args.profile,
                                overrides=parse_overrides(args.overrides), progress=progress)
            print('DOCX: ' + str(result))
        elif args.command == 'verify':
            from .config import load_callable, resolve_workspace
            from .verification import verify_existing
            from typeast.engine.execution import emit_progress
            with progress:
                source = args.source.resolve()
                config = resolve_workspace(source, args.config).settings
                validator = config.get('validator')
                if not validator:
                    raise ValueError('Set validator = "module::callable" in [tool.typeast] to use this command')
                progress('Verifying DOCX: ' + str(source))
                output, report, pdf = verify_existing(source, load_callable(validator))
                for name, path in [('DOCX', output), ('Report', report), ('PDF', pdf)]:
                    emit_progress(progress, 'output', name, path=path)
                progress('Verification complete')
            print('Word DOCX: ' + str(output))
    except (ValueError, OSError, RuntimeError, ImportError) as error:
        if progress is None:
            print('Error: ' + str(error), file=sys.stderr)
        else:
            progress.error(error)
        raise SystemExit(1) from None


if __name__ == '__main__':
    raise SystemExit(main())
