"""Scaffold a new Typeast workspace from the packaged Cookiecutter template."""
from contextlib import nullcontext
from importlib import resources
from pathlib import Path
from tempfile import TemporaryDirectory

from typeast.engine.diagnostics import DiagnosticError
from .config import PROJECT_FILE, parse_project_toml

STARTERS = ('markdown', 'renderer')
LANGUAGES = {'en': 'en', 'zh-CN': 'zh-CN', 'zh': 'zh-CN'}


def normalize_language(value):
    if value is None:
        return None
    normalized = LANGUAGES.get(value)
    if normalized is None:
        raise DiagnosticError(
            'invalid_option',
            f'Unsupported workspace language: {value!r}',
            field='lang',
            hint='Choose en or zh-CN (or zh).',
        )
    return normalized


def normalize_starter(value):
    if value is None:
        return None
    if value not in STARTERS:
        raise DiagnosticError(
            'invalid_option',
            f'Unsupported workspace starter: {value!r}',
            field='starter',
            hint='Choose markdown or renderer.',
        )
    return value


def _check_target(target):
    if target.is_symlink() or target.resolve() != target or (target.is_file() and target.stat().st_nlink > 1):
        raise DiagnosticError('output_exists', 'Cannot install through a link', path=target,
                              hint='Move the link or choose a different workspace.')


def _workspace_appendix(project, template):
    """Append just the rendered workspace tables, preserving the original TOML byte for byte."""
    raw = project.read_bytes()
    data = parse_project_toml(raw, project)
    tool = data.get('tool', {})
    if not isinstance(tool, dict):
        raise DiagnosticError('invalid_workspace', 'Expected a [tool] table', path=project,
                              field='tool', hint='Use a TOML table for tool settings.')
    if 'typeast' in tool:
        raise DiagnosticError('output_exists', 'The project already defines [tool.typeast]', path=project,
                              field='tool.typeast', hint='Edit the existing workspace settings directly.')

    starter = template.read_text(encoding='utf-8')
    # The starter keeps all workspace tables together at the end of the file.
    tables = starter[starter.index('[tool.typeast]\n'):]
    newline = b'\r\n' if b'\r\n' in raw else b'\n'
    suffix = tables.encode('utf-8').replace(b'\n', newline)
    if raw.removeprefix(b'\xef\xbb\xbf').strip():
        suffix = (newline if raw.endswith(b'\n') else newline * 2) + suffix
    # A valid input such as `tool = { other = {} }` may seal the parent table.
    try:
        parse_project_toml(raw + suffix, project)
    except DiagnosticError as error:
        raise DiagnosticError('invalid_workspace', 'Cannot append [tool.typeast] to this project',
                              path=project, field='tool.typeast',
                              hint='Define tool settings as regular TOML tables instead of an inline table.') from error
    return suffix


def _install_in_place(staged, root, overwrite):
    # Check the entire template before writing anything into a user's directory.
    project = root / PROJECT_FILE
    _check_target(project)
    appendix = _workspace_appendix(project, staged / PROJECT_FILE) if project.is_file() else None
    files = []
    for item in sorted(staged.rglob('*')):
        target = root / item.relative_to(staged)
        if target == project and appendix is not None:
            continue
        _check_target(target)
        if target.exists():
            if item.is_dir() and target.is_dir():
                continue
            # Python project generators commonly create these files first.
            shared = target.name == 'AGENTS.md' or (
                target.parent == root and target.name in {'.gitignore', 'README.md', 'README.zh-CN.md'}
            )
            both_files = item.is_file() and target.is_file()
            if both_files and shared and appendix is not None and not overwrite:
                continue
            if not (both_files and overwrite):
                raise DiagnosticError('output_exists', 'Starter path already exists', path=target,
                                      hint='Move the conflicting path or use --overwrite to replace files.')
        if item.is_file():
            files.append((item, target))

    config_file = project.open('ab') if appendix is not None else nullcontext()
    with config_file as config:
        for item, target in files:
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open('wb' if overwrite else 'xb') as stream:
                stream.write(item.read_bytes())
        if appendix is not None:
            config.write(appendix)


def init_workspace(
    project_slug=None,
    *,
    output_dir='.',
    starter=None,
    lang=None,
    no_input=None,
    overwrite=False,
):
    """Create a workspace, using "." to populate output_dir itself."""
    path, _ = _create_workspace(project_slug, output_dir=output_dir, starter=starter, lang=lang,
                                no_input=no_input, overwrite=overwrite)
    return path


def _create_workspace(project_slug, *, output_dir, starter, lang, no_input, overwrite):
    """Return both the actual directory and the normalized starter package slug."""
    from cookiecutter.exceptions import CookiecutterException, OutputDirExistsException
    from cookiecutter.main import cookiecutter

    normalized_lang = normalize_language(lang)
    normalized_starter = normalize_starter(starter)
    extra_context = {}
    if project_slug is not None:
        if not isinstance(project_slug, str) or not project_slug.strip():
            raise DiagnosticError(
                'invalid_option',
                'project_slug must be a nonempty string',
                field='project_slug',
                hint='Pass a directory name such as my-report.',
            )
        extra_context['project_slug'] = project_slug.strip()
    if normalized_lang is not None:
        extra_context['language'] = normalized_lang
    if normalized_starter is not None:
        extra_context['starter'] = normalized_starter

    effective_no_input = bool(extra_context) if no_input is None else bool(no_input)
    target_root = Path(output_dir).resolve()
    target_root.mkdir(parents=True, exist_ok=True)
    in_place = extra_context.get('project_slug') == '.'
    if in_place:
        extra_context['project_slug'] = target_root.name or 'my-report'

    template_ref = resources.files('typeast.workspace').joinpath('templates', 'workspace')
    with resources.as_file(template_ref) as template_path, TemporaryDirectory(prefix='typeast-init-') as replay_dir:
        try:
            created = cookiecutter(
                str(template_path),
                no_input=effective_no_input,
                extra_context=extra_context or None,
                output_dir=str(Path(replay_dir) / 'workspace' if in_place else target_root),
                overwrite_if_exists=overwrite,
                default_config={'replay_dir': replay_dir},
                accept_hooks=False,
            )
        except OutputDirExistsException as error:
            raise DiagnosticError(
                'output_exists',
                str(error),
                path=target_root,
                hint='Choose another project name or pass --overwrite.',
            ) from None
        except CookiecutterException as error:
            raise DiagnosticError(
                'scaffold_error',
                str(error),
                path=target_root,
                hint='Check target directory permissions and options.',
            ) from None
        created = Path(created).resolve()
        if in_place:
            _install_in_place(created, target_root, overwrite)
            return target_root, created.name
        return created, created.name
