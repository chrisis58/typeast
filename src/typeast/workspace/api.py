"""Publish workspace documents with the configured extensions."""


def publish(source, *, output=None, config=None, progress=None, profile=None, overrides=None,
            input=None, skip_hooks=(), keep_intermediate=False):
    """Publish the selected input. Runtime options only affect this invocation."""
    from .pipeline import _build

    return _build(source, config=config, output=output, progress=progress, profile=profile,
                  overrides=overrides, input=input, skip_hooks=skip_hooks, keep_intermediate=keep_intermediate)
