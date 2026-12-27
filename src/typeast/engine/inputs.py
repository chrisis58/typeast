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

    @property
    def root(self):
        return self.config.parent

    @property
    def original(self):
        return self._original or self

    def relocate(self, root, *, provider, identity):
        """Keep relative workspace paths while switching the root that supplies content."""
        root = Path(root).resolve()
        return BuildInput(root / self.source.relative_to(self.root), root / self.config.name,
                          provider, identity, self.original)
