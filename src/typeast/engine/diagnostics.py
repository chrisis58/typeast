"""Structured diagnostics shared by library callers and the CLI."""
from contextlib import contextmanager


class DiagnosticError(ValueError):
    def __init__(self, code, message, *, path=None, field=None, hint=None, stage=None, extension=None):
        self.code = code
        self.message = message
        self.path = str(path) if path is not None else None
        self.field = field
        self.hint = hint
        self.stage = stage
        self.extension = extension
        self.cycle = ()
        super().__init__(message)

    @classmethod
    def template_cycle(cls, paths):
        chain = ' -> '.join(map(str, paths))
        error = cls('template_cycle', f'Circular template reference: {chain}', path=paths[-1],
                    hint='Remove the circular template link or recursive parser call.')
        error.cycle = paths
        return error

    def __str__(self):
        message = self.message
        if self.path and not message.startswith(self.path):
            message = f'{self.path}: {message}'
        label = f'{self.stage} {self.extension}' if self.extension else self.stage
        return f'[{label}] {message}' if label else message

    def at(self, path):
        if self.path is None:
            self.path = str(path)
        return self

    def as_dict(self):
        result = dict(code=self.code, message=self.message, path=self.path, field=self.field, hint=self.hint)
        if self.stage:
            result.update(stage=self.stage, extension=self.extension)
        return result


@contextmanager
def extension_boundary(stage, name, path):
    """Attach the innermost invocation to errors without hiding an existing diagnostic."""
    try:
        yield
    except DiagnosticError as error:
        error.at(path)
        if error.stage is None:
            error.stage, error.extension = stage, name
            if error.code == 'invalid_ast' and stage in ('parser', 'transform'):
                error.code = f'invalid_{stage}_result'
        raise
    except Exception as error:
        code = 'io_error' if isinstance(error, OSError) else 'extension_failed'
        raise DiagnosticError(code, str(error) or type(error).__name__, path=path,
                              stage=stage, extension=name,
                              hint='Check this extension and its input values.') from error
