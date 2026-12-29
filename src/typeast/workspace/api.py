"""Publish workspace documents with the configured extensions."""
from dataclasses import dataclass


@dataclass(frozen=True)
class AppliedWordLayout:
    """A callback applied the edit in Word; data mirrors it for layout scans.

    Word's next Save remains authoritative for published bytes and field caches.
    """
    data: bytes


def publish(source, *, output=None, config=None, progress=None, profile=None, overrides=None,
            input=None, skip_hooks=(), keep_intermediate=False):
    """Publish the selected input. Runtime options only affect this invocation."""
    from .pipeline import _Phase, _build

    return _build(source, until=_Phase.PUBLISH, config=config, output=output, progress=progress, profile=profile,
                  overrides=overrides, input=input, skip_hooks=skip_hooks, keep_intermediate=keep_intermediate)
