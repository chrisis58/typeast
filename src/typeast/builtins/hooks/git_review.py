"""Compare the current DOCX with the rendered baseline of a Git snapshot."""
from typeast.engine import pre_publish
from typeast.engine.metadata import LegacyConfigurationError


@pre_publish('git-review', docs='typeast::docs/git-review.md')
def git_review(ctx):
    """Compare the current queue input with a baseline rendered only through post-render."""
    return run_review(None, ctx)


def run_review(review, ctx, *, overrides=None):
    """Bind an optional explicit comparison before the hook receives its context."""
    if review is not None:
        return _compare(ctx, review, overrides=overrides)
    from typeast.workspace.review import default_base, review_source

    base = default_base(ctx.entry, ctx.config_path, ctx.log.info)
    if base is None:
        return ctx.data
    with review_source(ctx.entry, diff_base=base, config=ctx.config_path, progress=ctx.log.info) as (_, _, automatic):
        return _compare(ctx, automatic, automatic=True, overrides=overrides)


def _unchanged_input(ctx, review):
    if review.target_commit != review.base_commit:
        return False
    return ctx.writers[:1] == ('git-review',)


def _compare(ctx, review, *, automatic=False, overrides=None):
    data = ctx.data
    notify = ctx.log.info
    target = review.target_commit[:12] if review.target_is_snapshot else 'working tree'
    notify('Git review: ' + review.base_commit[:12] + ' -> ' + target)
    try:
        if _unchanged_input(ctx, review):
            baseline = None
        else:
            baseline = review.baseline(ctx.profile, overrides) if callable(review.baseline) else review.baseline
    except LegacyConfigurationError as error:
        if not automatic:
            raise
        notify(f'Git review skipped: baseline {review.base_commit[:12]} uses removed configuration. {error}')
        ctx.report.update(skipped='legacy-configuration', base_commit=review.base_commit, reason=str(error))
        return ctx.data
    if baseline is None:
        notify('Identical Git commits: render once and skip difference comparison')
        counts = {'highlighted_characters': 0, 'highlighted_objects': 0,
                  'deleted_characters': 0, 'comments': 0, 'changed_paragraphs': 0,
                  'skipped': 'identical-commits'}
    else:
        from .docx_diff import compare_docx
        notify('Highlight Git changes')
        data, counts = compare_docx(
            baseline, data, base_label=review.base_commit[:12], deletions=review.deletions)
    ctx.report.update({
        'base_commit': review.base_commit,
        'target_commit': review.target_commit,
        'target': review.target_commit if review.target_is_snapshot else 'working-tree',
        'scope': 'rendered-body-content',
        'deletions': review.deletions,
        'renderer': 'currently installed engine and plugins for both versions',
        **counts,
    })
    return data
