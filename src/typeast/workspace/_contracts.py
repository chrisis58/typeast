"""Workspace plugin contracts exported from the public typeast namespace."""
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, TypeVar

from typeast.engine.diagnostics import DiagnosticError
from typeast.engine.execution import Execution
from typeast.engine.extensions import Extension, declared, extension_name


_Handler = TypeVar('_Handler', bound=Callable[..., Any])


@dataclass(frozen=True)
class BuildInput:
    """The requested provider, content location and optional version of a build."""

    source: Path
    config: Path
    provider: str
    selector: str | None = None
    identity: str | None = None
    _original: 'BuildInput | None' = field(default=None, repr=False)

    @property
    def root(self) -> Path:
        return self.config.parent

    @property
    def original(self) -> 'BuildInput':
        """The host paths and request before the provider ran."""
        return self._original or self

    @property
    def is_relocated(self) -> bool:
        return self.root != self.original.root

    def relocate(self, root: str | Path) -> 'BuildInput':
        """Read the same workspace-relative files under another root."""
        root = Path(root).resolve()
        host = self.original
        return replace(self, source=root / host.source.relative_to(host.root),
                       config=root / host.config.name, _original=host)

    def pin(self, identity: str, *, selector: str | None = None) -> 'BuildInput':
        """Verify this version on reopen. Override the request to pin a moving selector."""
        if not isinstance(identity, str) or not identity.strip() or '\0' in identity:
            raise DiagnosticError('invalid_input', 'Expected a nonempty input identity', field='input.identity')
        selector = self.selector if selector is None else selector
        if not isinstance(selector, str) or not selector.strip() or '\0' in selector:
            raise DiagnosticError('invalid_input', 'A pinned input needs a selector', field='input.selector')
        return replace(self, identity=identity, selector=selector, _original=self.original)


def input_provider(name: str, *, summary: str = '', docs: str | None = None) -> Callable[[_Handler], _Handler]:
    """Declare a context manager (original: BuildInput, selector: str | None) yielding a BuildInput."""
    extension_name(name, 'input provider')
    declaration = Extension(name, summary=summary, docs=docs)

    def declare(handler):
        if not callable(handler) or declared(handler):
            raise ValueError(f'Input provider {name!r}: expected an undecorated callable')
        handler.__typeast_input__ = handler.__typeast_extension__ = declaration
        return handler

    return declare


@dataclass(kw_only=True)
class PrePublishContext(Execution):
    """Only direct Word actions receive a live document."""

    data: bytes = field(repr=False)
    entry: Path
    input: BuildInput
    render_bytes: Callable[..., bytes] = field(repr=False)
    state: dict = field(default_factory=dict, repr=False)
    profile: str | None = None
    destination: Path | None = None
    config_path: Path | None = None
    writers: tuple[str, ...] = ()
    document: object | None = field(default=None, repr=False)
