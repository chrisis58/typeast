"""Compare the current DOCX with the rendered baseline of a Git snapshot."""
from typeast import CliOption, DiagnosticError, hook

from ..filesystem import FILESYSTEM
from ..git_input import clean_worktree_commit, commit, default_base, repository_root


@hook.pre_publish('git-review', docs='typeast::docs/git-review.md', cli={
    '--diff-base': CliOption('base', metavar='COMMIT', help='Compare against a Git revision (default HEAD)'),
    '--diff-deletions': CliOption('deletions', choices=('comments', 'strike'),
                                  help='Show deletions in comments or red strikethrough'),
})
def git_review(ctx):
    """Compare the current queue input with a baseline rendered only through post-render."""
    if ctx.state.get('reviewed'):
        ctx.report['skipped'] = 'already-reviewed'
        return ctx.data
    root = ctx.input.original.root
    notify = ctx.log.info
    deletions = ctx.meta.param('deletions', 'comments')
    if deletions not in ('comments', 'strike'):
        raise DiagnosticError('invalid_params', 'deletions must be comments or strike',
                              field='params.hook.git-review.deletions', path=ctx.entry)
    automatic = object()
    base = ctx.meta.param('base', automatic)
    if base is automatic:
        base = default_base(root, notify)
        if base is None:
            return ctx.data
    if not isinstance(base, str) or not base.strip():
        raise DiagnosticError('invalid_params', 'A nonempty Git commit is required',
                              field='params.hook.git-review.base', path=ctx.entry)
    # Resolution can fail before the baseline has a BuildInput of its own.
    try:
        repository = repository_root(root)
        base_commit = commit(repository, base)
    except ValueError as cause:
        error = DiagnosticError('invalid_params', str(cause), field='params.hook.git-review.base', path=ctx.entry)
        error.input = {'provider': 'git', 'selector': base, 'role': 'baseline'}
        raise error from cause
    is_snapshot = ctx.input.provider == 'git'
    target_commit = ctx.input.identity if is_snapshot else None
    is_worktree = ctx.input.provider == FILESYSTEM
    if is_worktree:
        target_commit = clean_worktree_commit(repository)
    target = 'working tree' if is_worktree else ctx.input.provider
    if is_snapshot:
        target = target_commit[:12]
    notify('Git review: ' + base_commit[:12] + ' -> ' + target)
    data = ctx.data
    ctx.report.update(target_profile=ctx.profile, base_profile=ctx.profile)

    def select_profile(available):
        if ctx.profile is not None and ctx.profile not in available:
            ctx.report.update(base_profile=None, profile_fallback='missing-in-base')
            notify(f'Git review: baseline has no profile {ctx.profile!r}. Using its base settings.')
            return None
        return ctx.profile

    if target_commit == base_commit and ctx.writers[:1] == ('git-review',):
        notify('Identical Git commits: render once and skip difference comparison')
        counts = {'highlighted_characters': 0, 'highlighted_objects': 0,
                  'deleted_characters': 0, 'comments': 0, 'changed_paragraphs': 0,
                  'skipped': 'identical-commits'}
    else:
        from typeast.builtins import compare_docx
        baseline = ctx.render_bytes(input=f'git::{base_commit}', profile=select_profile, role='baseline')
        notify('Highlight Git changes')
        data, counts = compare_docx(
            baseline, data, base_label=base_commit[:12], deletions=deletions)
    ctx.report.update({
        'base_commit': base_commit,
        'target_commit': target_commit,
        'target': 'working-tree' if is_worktree else (target_commit or ctx.input.provider),
        'scope': 'rendered-body-content',
        'deletions': deletions,
        'rendering': 'currently installed engine and plugins for both versions',
        **counts,
    })
    ctx.state['reviewed'] = True
    return data
