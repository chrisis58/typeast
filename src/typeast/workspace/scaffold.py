"""Scaffold a new Typeast workspace from the packaged Cookiecutter template."""
from contextlib import nullcontext
from importlib import resources
import keyword
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal

from typeast import DiagnosticError
from ._contracts import _Language
from .config import PROJECT_FILE, parse_project_toml

STARTERS = ('manuscript', 'plugin', 'combined')
_EXCLUDED = {'manuscript': {'src', 'tests'}, 'plugin': {'manuscript'}, 'combined': set()}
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
            hint='Choose manuscript, plugin or combined.',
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


def _install(staged, root, *, starter, in_place, overwrite):
    # Check the entire template before writing anything into a user's directory.
    _check_target(root)
    if not in_place and root.exists() and not (overwrite and root.is_dir()):
        raise DiagnosticError('output_exists', 'Project directory already exists', path=root,
                              hint='Choose another project name or pass --overwrite.')
    project = root / PROJECT_FILE
    _check_target(project)
    appendix = _workspace_appendix(project, staged / PROJECT_FILE) if in_place and project.is_file() else None
    files = []
    for item in sorted(staged.rglob('*')):
        relative = item.relative_to(staged)
        if relative.parts[0] in _EXCLUDED[starter]:
            continue
        target = root / relative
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
    paths = [target.relative_to(root).as_posix() for _, target in files]
    if appendix is not None:
        paths.append(PROJECT_FILE)
    return sorted(paths)


def init_workspace(
    project_slug: str | None = None,
    *,
    output_dir: str | Path = '.',
    starter: Literal['manuscript', 'plugin', 'combined'] | None = None,
    lang: _Language | None = None,
    no_input: bool | None = None,
    overwrite: bool = False,
) -> Path:
    """Create a workspace, using "." to populate output_dir itself."""
    result = _create_workspace(project_slug, output_dir=output_dir, starter=starter, lang=lang,
                               no_input=no_input, overwrite=overwrite)
    return Path(result['path'])


def _create_workspace(project_slug, *, output_dir, starter, lang, no_input, overwrite):
    """Use the resolved Cookiecutter choices for installation and the CLI preview."""
    from cookiecutter.exceptions import CookiecutterException
    from cookiecutter.generate import generate_context, generate_files
    from cookiecutter.prompt import prompt_for_config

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
    with resources.as_file(template_ref) as template_path, TemporaryDirectory(prefix='typeast-init-') as temp:
        try:
            context = generate_context(str(template_path / 'cookiecutter.json'), extra_context=extra_context)
            options = prompt_for_config(context, no_input=effective_no_input)
            starter = normalize_starter(options['starter'])
            slug = options['__slug']
            # A standalone distribution normally uses the project name as its import name.
            module = slug.replace('-', '_')
            if starter == 'plugin' and module.isidentifier() and not keyword.iskeyword(module) and module != 'typeast':
                options['__module'] = module
            staged = Path(generate_files(repo_dir=template_path, context={'cookiecutter': options},
                                         output_dir=temp, accept_hooks=False))
        except CookiecutterException as error:
            raise DiagnosticError(
                'scaffold_error',
                str(error),
                path=target_root,
                hint='Check target directory permissions and options.',
            ) from None
        root = target_root if in_place else target_root / staged.name
        files = _install(staged, root, starter=starter, in_place=in_place, overwrite=overwrite)
        return dict(path=str(root), project_slug=slug, starter=starter, lang=options['language'], files=files,
                    entry=str(root / 'manuscript' / 'main.md') if starter != 'plugin' else None)
