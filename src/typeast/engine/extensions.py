"""Declare Python renderers and discover them in explicit extension paths."""
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from enum import Enum
from inspect import isclass, isfunction
from pathlib import Path
import re
import runpy

from .options import CliOption, declarations
from .styles import StyleSet


RendererResult = list[dict]


def extension_name(name, kind):
    if not isinstance(name, str) or not re.fullmatch(r"[\w-]+", name):
        raise ValueError(f"Invalid {kind} name: {name!r}")


@dataclass(frozen=True)
class Extension:
    """Shared registration metadata. Resource contents are loaded only by inspect."""
    name: str
    summary: str = field(default='', kw_only=True)
    docs: str | None = field(default=None, kw_only=True)
    cli: Mapping[str, CliOption] | None = field(default=None, kw_only=True, hash=False)

    def __post_init__(self):
        object.__setattr__(self, 'cli', declarations({} if self.cli is None else self.cli))
        if not isinstance(self.summary, str) or len(self.summary.strip().splitlines()) > 1:
            raise ValueError(f"{self.name!r}: summary must be a single line of text")
        if self.docs is None:
            return
        package, _, path = self.docs.partition('::') if isinstance(self.docs, str) else ('', '', '')
        if (not all(part.isidentifier() for part in package.split('.'))
                or not path.lower().endswith('.md') or any(c in path for c in '\\:\0')
                or any(part in ('', '.', '..') or part != part.strip() for part in path.split('/'))):
            raise ValueError(f"{self.name!r}: docs must be a package resource like 'mypkg::docs/guide.md'")


@dataclass(frozen=True)
class Renderer(Extension):
    styles: tuple[StyleSet, ...] = ()
    section: bool = False
    page_break: str | None = None

    def pagination(self, section):
        return self.page_break or ('all' if section else 'none')

    def __post_init__(self):
        super().__post_init__()
        if not isinstance(self.section, bool):
            raise ValueError(f"Renderer {self.name!r}: section must be a bool")
        if self.page_break not in (None, 'none', 'before', 'after', 'all'):
            raise ValueError(f"Renderer {self.name!r}: page_break must be none, before, after or all")
        object.__setattr__(self, 'styles', _style_dependencies(self.name, self.styles))


def _style_dependencies(name, styles):
    if isinstance(styles, str):
        raise TypeError(f'{name!r}: styles must contain StyleSet objects')
    groups = {}
    for group in styles:
        if not isinstance(group, StyleSet):
            raise TypeError(f'{name!r}: styles must contain StyleSet objects')
        if groups.setdefault(group.name, group) is not group:
            raise ValueError(f'Duplicate style set name: {group.name}')
    return tuple(groups.values())


def _declared(handler):
    return any(hasattr(handler, key) for key in ('__typeast_parser__', '__typeast_renderer__', '__typeast_layout__',
                                                        '__typeast_hook__', '__typeast_input__'))


class LayoutTarget(str, Enum):
    """Standard section write targets. Extensions may also supply dotted names."""

    HEADER = 'header'
    HEADER_CONTENT = 'header.content'
    HEADER_STYLE = 'header.style'
    FOOTER = 'footer'
    FOOTER_CONTENT = 'footer.content'
    FOOTER_STYLE = 'footer.style'
    PAGE_NUMBERING = 'page-numbering'
    PAGE_SIZE = 'page-size'
    PAGE_MARGINS = 'page-margins'
    COLUMNS = 'columns'

    # String formatting on Python 3.10 should also yield the target path.
    __str__ = str.__str__


@dataclass(frozen=True)
class Layout(Extension):
    styles: tuple[StyleSet, ...] = ()
    validate: object = None
    style_keys: object = None
    writes: object = ()

    def targets(self, params):
        return write_targets(self.writes(params)) if callable(self.writes) else self.writes


def write_targets(values):
    """Dot-separated target names allow a whole region or a named subregion."""
    if isinstance(values, str):
        values = (values,)
    result = []
    for name in values:
        if not isinstance(name, str) or not re.fullmatch(r'[\w-]+(?:\.[\w-]+)*', name):
            raise ValueError(f'Invalid layout write target: {name!r}')
        # Keep diagnostics, inspection and reports independent of enum repr.
        name = str.__str__(name)
        if name not in result:
            result.append(name)
    return tuple(result)


def layout(name, *, summary='', docs=None, cli=None, styles=(), validate=None, style_keys=None, writes=()):
    """Declare a section callback. writes accepts LayoutTarget members, custom
    paths, a sequence of either, or a function of local parameters returning them.
    """
    extension_name(name, 'layout')
    if validate is not None and not callable(validate):
        raise TypeError('layout expects an optional callable validator')
    if style_keys is not None and not callable(style_keys):
        raise TypeError('layout style_keys must be callable')
    declaration = Layout(name, _style_dependencies(name, styles), validate, style_keys,
                         writes if callable(writes) else write_targets(writes),
                         summary=summary, docs=docs, cli=cli)

    def declare(handler):
        if not isfunction(handler) or _declared(handler):
            raise ValueError(f'Layout {name!r}: expected an undecorated function or method')
        handler.__typeast_layout__ = declaration
        return handler

    return declare


def renderer(name, *, summary='', docs=None, cli=None, styles=(), section=False,
             page_break=None):
    """Declare a renderer. An isolated section starts and ends on new pages by default."""
    extension_name(name, 'renderer')
    declaration = Renderer(name, summary=summary, docs=docs, cli=cli, styles=styles,
                           section=section, page_break=page_break)

    def declare(handler):
        if _declared(handler):
            raise ValueError(f"{handler.__qualname__} already has an extension declaration")
        if isfunction(handler):
            handler.render = handler
        elif not (isclass(handler) and callable(getattr(handler, 'render', None))):
            raise ValueError(f"Renderer {name!r}: expected a Python function or a class with render")
        handler.__typeast_renderer__ = declaration
        return handler

    return declare


def parser(name, *, summary='', docs=None, cli=None):
    """Declare a Template to Pandoc JSON parser."""
    extension_name(name, 'parser')
    declaration = Extension(name, summary=summary, docs=docs, cli=cli)

    def declare(handler):
        if not isfunction(handler) or _declared(handler):
            raise ValueError(f'Parser {name!r}: expected an undecorated function or method')
        handler.__typeast_parser__ = declaration
        return handler

    return declare


@dataclass(frozen=True)
class TemplateAlias(Extension):
    parser: str | None
    renderer: str | None


def template_alias(name, *, parser=None, renderer=None, summary='', docs=None):
    """Select a parser and a content renderer from a template's renderer field."""
    extension_name(name, 'template alias')
    if parser is not None:
        extension_name(parser, 'parser')
    if renderer is not None:
        extension_name(renderer, 'renderer')
    return TemplateAlias(name, parser, renderer, summary=summary, docs=docs)


HOOK_KINDS = {
    'pre-parse': 'preprocessor',
    'post-parse': 'preprocessor',
    'pre-render': 'preprocessor',
    'post-render': 'postprocessor',
    'pre-publish': 'postprocessor',
    'post-publish': 'post-publish action',
}


@dataclass(frozen=True)
class Hook(Extension):
    stage: str
    callback: object
    requires_word: bool = False
    layout: bool = False
    read_only: bool = False


def _declare_hook(name, stage, *, summary, docs, cli, requires_word=False, layout=False, read_only=False):
    extension_name(name, stage + ' hook')
    if any(not isinstance(flag, bool) for flag in (requires_word, layout, read_only)):
        raise ValueError(f"Hook {name!r}: flags must be boolean")
    if requires_word and read_only:
        raise ValueError(f"Hook {name!r}: only byte hooks can declare read_only=True")
    if layout and not requires_word:
        raise ValueError(f"Hook {name!r}: layout requires Word")

    def declare(handler):
        if not callable(handler):
            raise ValueError(f"Hook {name!r}: expected a callable")
        if _declared(handler):
            raise ValueError(f"Hook {name!r}: callable already has an extension declaration")
        handler.__typeast_hook__ = Hook(name, stage, handler, requires_word, layout, read_only,
                                         summary=summary, docs=docs, cli=cli)
        return handler

    return declare


def hook_registration(handler):
    declaration = getattr(handler, "__typeast_hook__", None)
    # A plugin can register a bound method whose declaration lives on its function.
    return replace(declaration, callback=handler) if declaration is not None else None


def pre_parse(name, *, summary='', docs=None, cli=None):
    """Transform ctx.template and return the Template for the next source step."""
    return _declare_hook(name, 'pre-parse', summary=summary, docs=docs, cli=cli)


def post_parse(name, *, summary='', docs=None, cli=None):
    """Declare an AST hook receiving PostParseContext after parsing."""
    return _declare_hook(name, 'post-parse', summary=summary, docs=docs, cli=cli)


def pre_render(name, *, summary='', docs=None, cli=None):
    """Declare an AST preparation hook receiving PreRenderContext before rendering."""
    return _declare_hook(name, 'pre-render', summary=summary, docs=docs, cli=cli)


def post_render(name, *, summary='', docs=None, cli=None):
    """Declare a DOCX bytes hook receiving PostRenderContext after rendering."""
    return _declare_hook(name, 'post-render', summary=summary, docs=docs, cli=cli)


def pre_publish(name, *, summary='', docs=None, cli=None, requires_word=False, layout=False, read_only=False):
    """Declare a PrePublishContext callback for bytes, a Word action or a layout factory.

    Only bytes hooks may set read_only=True. They must return the input bytes unchanged.
    """
    return _declare_hook(name, 'pre-publish', summary=summary, docs=docs, cli=cli,
                         requires_word=requires_word, layout=layout, read_only=read_only)


def post_publish(name, *, summary='', docs=None, cli=None, requires_word=False):
    """Declare a PostPublishContext callback. Word dependencies are for inspection only."""
    return _declare_hook(name, 'post-publish', summary=summary, docs=docs, cli=cli, requires_word=requires_word)


def input_provider(name, *, summary='', docs=None):
    """Register a context manager (original: BuildInput, selector: str) yielding a BuildInput."""
    extension_name(name, 'input provider')
    declaration = Extension(name, summary=summary, docs=docs)

    def declare(handler):
        if not callable(handler) or _declared(handler):
            raise ValueError(f'Input provider {name!r}: expected an undecorated callable')
        handler.__typeast_input__ = declaration
        return handler

    return declare


def extension_handlers(paths):
    seen = set()
    for location in paths:
        path = Path(location).resolve()
        directory = path.is_dir()
        if directory:
            files = sorted(p for p in path.iterdir() if p.is_file() and p.suffix == ".py"
                           and not p.name.startswith(("_", ".")))
        elif path.is_file() and path.suffix == ".py":
            files = [path]
        else:
            raise ValueError(f"{path}: expected a Python file or an extension directory")

        for file in files:
            file = file.resolve()
            if file in seen:
                continue
            seen.add(file)
            module_name = f"<pandoc extension {file}>"
            try:
                namespace = runpy.run_path(str(file), run_name=module_name)
            except Exception as exc:
                raise ValueError(f"{file}: {exc}") from exc
            handlers = dict.fromkeys(
                value for value in namespace.values()
                if isinstance(value, TemplateAlias)
                or ((isfunction(value) or isclass(value)) and value.__module__ == module_name
                    and (_declared(value))))
            hook = namespace.get("register")
            if isfunction(hook) and hook.__module__ == module_name and hook not in handlers:
                raise ValueError(f"{file}: replace the legacy register(engine) hook with decorated declarations")
            if not handlers and not directory:
                raise ValueError(f"{file}: no parser, renderer, template alias, layout or lifecycle hook declarations found")
            yield from handlers
