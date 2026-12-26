"""Public publication options and input selection for workspace builds."""
from functools import partial

from .review import configure_review, review_source

_AUTO_DIFF = object()


def publish(source, *, output=None, config=None, progress=None, profile=None, overrides=None,
            diff_base=_AUTO_DIFF, diff_target=None, diff_deletions=None, keep_intermediate=False):
    """Publish with the configured hooks. An explicit diff_base=None disables review."""
    from .pipeline import _build

    explicit = diff_target is not None or diff_deletions is not None or diff_base not in (_AUTO_DIFF, None)
    if diff_base is None and explicit:
        raise ValueError('Git comparison options require a comparison base')
    if diff_deletions not in {None, 'comments', 'strike'}:
        raise ValueError('diff_deletions must be comments or strike')
    run = partial(_build, output=output, progress=progress, profile=profile,
                  overrides=overrides, keep_intermediate=keep_intermediate)
    if not explicit:
        return run(source, config=config, no_diff=diff_base is None,
                   configure=None if diff_base is None else partial(configure_review, overrides=overrides))
    with review_source(source, config=config, progress=progress,
                       diff_base='HEAD' if diff_base is _AUTO_DIFF else diff_base, diff_target=diff_target,
                       diff_deletions=diff_deletions or 'comments') as (target, target_config, review):
        return run(target, config=target_config, historical=review.target_is_snapshot,
                   output_root=review.output_root, configure=partial(configure_review, review=review, overrides=overrides))
