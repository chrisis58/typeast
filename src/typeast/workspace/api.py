"""Publish workspace documents with the configured extensions."""
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from ._contracts import _Overrides, _Profile, _Progress


@dataclass(frozen=True)
class AppliedWordLayout:
    """A callback applied the edit in Word; data mirrors it for layout scans.

    Word's next Save remains authoritative for published bytes and field caches.
    """
    data: bytes


def publish(source: str | Path, *, output: str | Path | None = None, config: str | Path | None = None,
            progress: _Progress = None, profile: _Profile = None, overrides: _Overrides = None,
            input: str | None = None, skip_hooks: Iterable[str] = (), keep_intermediate: bool = False) -> Path:
    """Publish the selected input. Runtime options only affect this invocation."""
    from .pipeline import _Phase, _build

    return _build(source, until=_Phase.PUBLISH, config=config, output=output, progress=progress, profile=profile,
                  overrides=overrides, input=input, skip_hooks=skip_hooks, keep_intermediate=keep_intermediate)
