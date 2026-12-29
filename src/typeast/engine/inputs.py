"""Public contract for temporary document inputs supplied by extensions."""
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class BuildInput:
    """A content location with a stable host for plugin code and publication."""

    source: Path
    config: Path
    provider: str | None = None
    identity: str | None = None
    _original: 'BuildInput | None' = field(default=None, repr=False)
    selector: str | None = None

    @property
    def root(self) -> Path:
        return self.config.parent

    @property
    def original(self) -> 'BuildInput':
        return self._original or self

    def relocate(self, root: str | Path, *, provider: str, identity: str, selector: str | None = None) -> 'BuildInput':
        """Optionally pin a selector for reopening this exact input in a later render."""
        root = Path(root).resolve()
        return BuildInput(root / self.source.relative_to(self.root), root / self.config.name,
                          provider, identity, self.original, selector)
