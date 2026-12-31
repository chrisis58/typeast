"""Per-invocation DOCX hook inputs. Workspace orchestration stays outside callbacks."""
from dataclasses import dataclass, field

from .execution import Execution


@dataclass(kw_only=True)
class PostRenderContext(Execution):
    """DOCX bytes after rendering and before publication."""

    data: bytes = field(repr=False)
