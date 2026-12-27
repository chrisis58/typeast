"""Per-invocation DOCX hook inputs. Workspace orchestration stays outside callbacks."""
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from .execution import Execution
from .inputs import BuildInput


@dataclass(kw_only=True)
class PostRenderContext(Execution):
    """DOCX bytes after rendering and before publication."""

    data: bytes = field(repr=False)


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
