"""Read the files in the current workspace in place."""
from contextlib import contextmanager

from typeast import BuildInput, DiagnosticError, input_provider


FILESYSTEM = 'filesystem'


@input_provider(FILESYSTEM, docs='typeast::docs/filesystem.md',
                summary='Read the current workspace files in place (default).')
@contextmanager
def filesystem(original: BuildInput, selector: str | None):
    if selector is not None:
        raise DiagnosticError('invalid_input', 'The filesystem input takes no selector', field='input',
                              hint='Pass the entry path as the source argument.')
    yield original
