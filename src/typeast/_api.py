"""Group extension APIs and choose default extensions at the point of use."""
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, Final

from .engine import extensions as _extensions, metadata as _metadata, resources as _resources
from .engine.diagnostics import DiagnosticError
from .engine.metadata import ProfileSelector
from .engine.pipeline import RenderPipeline
from .engine.source_parameters import LoadedSource, ParameterLoader, SourceView
from .engine.sources import SourceMeta
from .engine.styles import StyleSet
from .engine.template import Template


class _Renderer:
    """Declare selector rules for AST transformation, DOCX writing and section layout."""

    __slots__ = ()
    transform = staticmethod(_extensions.transform)
    write = staticmethod(_extensions.write)
    layout = staticmethod(_extensions.layout)


class _Hook:
    """Declare callbacks for the six build lifecycle queues."""

    __slots__ = ()
    pre_parse = staticmethod(_extensions.pre_parse)
    post_parse = staticmethod(_extensions.post_parse)
    pre_render = staticmethod(_extensions.pre_render)
    post_render = staticmethod(_extensions.post_render)
    pre_publish = staticmethod(_extensions.pre_publish)
    post_publish = staticmethod(_extensions.post_publish)


class _Toolkit:
    """Stateless validation, Pandoc metadata, text and resource helpers for plugins."""

    __slots__ = ()
    bool = staticmethod(_metadata.metadata_bool)
    text = staticmethod(_metadata.metadata_text)
    mapping = staticmethod(_metadata.metadata_mapping)
    list = staticmethod(_metadata.metadata_list)
    merge_metadata = staticmethod(_metadata.merge_metadata)
    to_meta = staticmethod(_metadata.to_meta)
    from_meta = staticmethod(_metadata.from_meta)
    plain = staticmethod(_metadata.plain)
    resource_path = staticmethod(_resources.resource_path)
    image_target = staticmethod(_resources.image_target)


renderer: Final = _Renderer()
hook: Final = _Hook()
toolkit: Final = _Toolkit()


class RenderEngine(RenderPipeline):
    """Assemble the default rendering extensions and caller-supplied handlers."""

    def __init__(self, *handlers: Callable[..., Any] | StyleSet, progress: Callable[[str], object] | None = None,
                 parameter_loader: ParameterLoader | None = None) -> None:
        from .builtins._defaults import DEFAULT_PARSER, register_render_extensions

        super().__init__(progress=progress, default_parser=DEFAULT_PARSER, parameter_loader=parameter_loader)
        with self.plugin('typeast.builtins', -1):
            register_render_extensions(self)
        self.register(*handlers)


def _read_markdown(text: str, directory: Path) -> dict[str, Any]:
    # SourceView only calls this reader when no AST was supplied.
    from .builtins import parse_markdown

    return parse_markdown(text, directory, fail_on_warnings=True)


def read_source(source: str | Path | Template | LoadedSource, tree: dict | None = None, *,
                engine: RenderPipeline | None = None, profile: str | ProfileSelector | None = None,
                overrides: Mapping | None = None) -> SourceView:
    """Read one source for scoped queries without composition or build callbacks.

    A LoadedSource already has its configuration. Supply a Pandoc document to
    skip body parsing too. For a workspace parse of the same entry, reuse its
    resolved root scope unless explicit loading options are supplied.
    Treat the tree as read-only while using the view.
    """
    meta = tree.get('meta') if isinstance(tree, dict) else None
    if (isinstance(meta, SourceMeta) and isinstance(source, (str, Path))
            and engine is None and profile is None and overrides is None
            and Path(source).resolve() == meta.entry):
        return SourceView._from_tree(tree, meta.source_path, meta, meta.profile)
    if isinstance(source, LoadedSource):
        if engine is not None or profile is not None or overrides is not None:
            raise DiagnosticError('invalid_source', 'A LoadedSource already has resolved parameters.',
                                  path=source.path, field='source',
                                  hint='Set engine, profile or overrides when loading the source.')
    else:
        loader = engine.parameter_loader if engine is not None else ParameterLoader()
        source = loader.load(source, profile=profile, overrides=overrides)
    return SourceView._read(source, tree, _read_markdown)


def render_docx(source: str | Path, *, engine: RenderPipeline | None = None, output_dir: str | Path | None = None,
                overrides: Mapping | None = None, profile: str | ProfileSelector | None = None) -> bytes:
    """Return DOCX bytes. A caller may pass an engine with registered rules."""
    from .engine.docx_validation import validate_docx
    from .engine.docx_writer import _render_docx_from_ast

    source = Path(source).resolve()
    if engine is None:
        engine = RenderEngine()
    parsed, steps = engine._parse_document(source, overrides=overrides, profile=profile)
    data = _render_docx_from_ast(engine._prepare_render(parsed, steps), engine=engine, output_dir=output_dir)
    return validate_docx(data, path=source)
