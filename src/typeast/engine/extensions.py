"""Declare parsers, selector rules and lifecycle hooks."""
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from enum import Enum
import re
from typing import Any, Literal, TypeAlias, TypeVar

from .options import CliOption, declarations
from .styles import StyleSet
from .selectors import compile_selector


# Declarations attach metadata and return the original callable, preserving method binding.
_Handler = TypeVar('_Handler', bound=Callable[..., Any])
_Cli: TypeAlias = Mapping[str, CliOption] | None
_TransformWhen: TypeAlias = Literal['enter', 'leave']
_Options: TypeAlias = dict[str, Any]
_Writes: TypeAlias = str | Iterable[str]


def extension_name(name, kind):
    if not isinstance(name, str) or not re.fullmatch(r"[\w-]+", name):
        raise ValueError(f"Invalid {kind} name: {name!r}")


@dataclass(frozen=True)
class Extension:
    """Shared registration metadata. Resource contents are loaded only by inspect."""
    name: str
    summary: str = field(default='', kw_only=True)
    docs: str | None = field(default=None, kw_only=True)
    cli: _Cli = field(default=None, kw_only=True, hash=False)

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


def declare_extension(handler: _Handler, kind: str, declaration: Extension) -> _Handler:
    """Keep a single declaration on Python and compiled callables alike."""
    label = f'{kind} {declaration.name!r}'
    if not callable(handler):
        raise ValueError(f'{label}: expected a callable')
    if hasattr(handler, '__typeast_extension__'):
        raise ValueError(f'{label}: callable already has an extension declaration')
    try:
        setattr(handler, '__typeast_extension__', declaration)
        setattr(handler, f'__typeast_{kind}__', declaration)
    except (AttributeError, TypeError) as error:
        # A slotted callable may allow only the first assignment.
        if getattr(handler, '__typeast_extension__', None) is declaration:
            delattr(handler, '__typeast_extension__')
        raise ValueError(f'{label}: expected a callable with writable attributes for extension metadata') from error
    return handler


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
class Rule(Extension):
    stage: Literal['transform', 'write', 'layout']
    selector: str
    key: str | None
    when: _TransformWhen | None = None
    styles: tuple[StyleSet, ...] = ()
    validate: Callable[[_Options], object] | None = None
    style_keys: Callable[[_Options], Iterable[str]] | None = None
    writes: tuple[str, ...] | Callable[[_Options], _Writes] = ()
    docx_keys: tuple[str, ...] = ()

    def targets(self, params: _Options) -> tuple[str, ...]:
        return write_targets(self.writes(params)) if callable(self.writes) else self.writes


def write_targets(values: _Writes) -> tuple[str, ...]:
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


def _rule(stage, selector, *, name, key, summary, docs, cli, styles, when=None, **options):
    if not isinstance(selector, str):
        raise TypeError(f'{stage} expects a selector string')
    compile_selector(selector)
    if key is not None and (not isinstance(key, str) or not re.fullmatch(r'[\w-]+(?:\.[\w-]+)*', key)):
        raise ValueError(f'Invalid rule key: {key!r}')

    def declare(handler):
        short_name = getattr(handler, '__name__', None) if name is None else name
        if short_name is None:
            raise ValueError(f'{stage} requires a callable with __name__ or an explicit name= argument')
        extension_name(short_name, stage)
        # A str enum can format as "Kind.NOTE" while JSON writes its value "note".
        short_name = str.__str__(short_name)
        declaration = Rule(
            short_name, stage, selector, key, when, _style_dependencies(short_name, styles),
            summary=summary, docs=docs, cli=cli, **options)
        return declare_extension(handler, 'rule', declaration)

    return declare


def transform(selector: str, *, name: str | None = None, key: str | None = None,
              when: _TransformWhen = 'enter', summary: str = '', docs: str | None = None,
              cli: _Cli = None, styles: Iterable[StyleSet] = ()) -> Callable[[_Handler], _Handler]:
    """Apply a rule once on entering or leaving a matching AST node."""
    if when not in ('enter', 'leave'):
        raise ValueError("transform when must be 'enter' or 'leave'")
    return _rule('transform', selector, name=name, key=key, when=when, summary=summary, docs=docs,
                 cli=cli, styles=styles)


def write(selector: str, *, name: str | None = None, key: str | None = None, summary: str = '',
          docs: str | None = None, cli: _Cli = None,
          styles: Iterable[StyleSet] = ()) -> Callable[[_Handler], _Handler]:
    """Map matched blocks in the final AST to native document objects."""
    return _rule('write', selector, name=name, key=key, summary=summary, docs=docs, cli=cli, styles=styles)


def layout(selector: str, *, name: str | None = None, key: str | None = None, summary: str = '',
           docs: str | None = None, cli: _Cli = None, styles: Iterable[StyleSet] = (),
           validate: Callable[[_Options], object] | None = None,
           style_keys: Callable[[_Options], Iterable[str]] | None = None,
           writes: _Writes | Callable[[_Options], _Writes] = (),
           docx_keys: Iterable[str] = ()) -> Callable[[_Handler], _Handler]:
    """Apply page settings to complete sections covered by a document or Div."""
    for check in (validate, style_keys):
        if check is not None and not callable(check):
            raise TypeError('layout validators and style_keys must be callable')
    return _rule('layout', selector, name=name, key=key, summary=summary, docs=docs, cli=cli, styles=styles,
                 docx_keys=tuple(docx_keys), validate=validate, style_keys=style_keys,
                 writes=writes if callable(writes) else write_targets(writes))


def parser(name: str, *, summary: str = '', docs: str | None = None,
           cli: _Cli = None) -> Callable[[_Handler], _Handler]:
    """Declare a Template to Pandoc JSON parser."""
    extension_name(name, 'parser')
    declaration = Extension(name, summary=summary, docs=docs, cli=cli)

    def declare(handler):
        return declare_extension(handler, 'parser', declaration)

    return declare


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
    stage: Literal['pre-parse', 'post-parse', 'pre-render', 'post-render', 'pre-publish', 'post-publish']
    callback: Callable[..., Any]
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
        declaration = Hook(
            name, stage, handler, requires_word, layout, read_only, summary=summary, docs=docs, cli=cli)
        return declare_extension(handler, 'hook', declaration)

    return declare


def hook_registration(handler):
    declaration = getattr(handler, "__typeast_hook__", None)
    # A plugin can register a bound method whose declaration lives on its function.
    return replace(declaration, callback=handler) if declaration is not None else None


def pre_parse(name: str, *, summary: str = '', docs: str | None = None,
              cli: _Cli = None) -> Callable[[_Handler], _Handler]:
    """Transform ctx.template and return the Template for the next source step."""
    return _declare_hook(name, 'pre-parse', summary=summary, docs=docs, cli=cli)


def post_parse(name: str, *, summary: str = '', docs: str | None = None,
               cli: _Cli = None) -> Callable[[_Handler], _Handler]:
    """Declare an AST hook receiving PostParseContext after parsing."""
    return _declare_hook(name, 'post-parse', summary=summary, docs=docs, cli=cli)


def pre_render(name: str, *, summary: str = '', docs: str | None = None,
               cli: _Cli = None) -> Callable[[_Handler], _Handler]:
    """Declare an AST preparation hook receiving PreRenderContext before rendering."""
    return _declare_hook(name, 'pre-render', summary=summary, docs=docs, cli=cli)


def post_render(name: str, *, summary: str = '', docs: str | None = None,
                cli: _Cli = None) -> Callable[[_Handler], _Handler]:
    """Declare a DOCX bytes hook receiving PostRenderContext after rendering."""
    return _declare_hook(name, 'post-render', summary=summary, docs=docs, cli=cli)


def pre_publish(name: str, *, summary: str = '', docs: str | None = None, cli: _Cli = None,
                requires_word: bool = False, layout: bool = False,
                read_only: bool = False) -> Callable[[_Handler], _Handler]:
    """Declare a PrePublishContext callback for bytes, a Word action or a layout factory.

    Only bytes hooks may set read_only=True. They must return the input bytes unchanged.
    """
    return _declare_hook(name, 'pre-publish', summary=summary, docs=docs, cli=cli,
                         requires_word=requires_word, layout=layout, read_only=read_only)


def post_publish(name: str, *, summary: str = '', docs: str | None = None, cli: _Cli = None,
                 requires_word: bool = False) -> Callable[[_Handler], _Handler]:
    """Declare a PostPublishContext callback. Word dependencies are for inspection only."""
    return _declare_hook(name, 'post-publish', summary=summary, docs=docs, cli=cli, requires_word=requires_word)
