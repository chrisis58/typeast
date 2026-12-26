"""Structured diagnostics shared by library callers and the CLI."""


class DiagnosticError(ValueError):
    def __init__(self, code, message, *, path=None, field=None, hint=None):
        self.code = code
        self.message = message
        self.path = str(path) if path is not None else None
        self.field = field
        self.hint = hint
        self.cycle = ()
        super().__init__(message)

    @classmethod
    def template_cycle(cls, paths):
        chain = ' -> '.join(map(str, paths))
        error = cls('template_cycle', f'Circular template reference: {chain}', path=paths[-1],
                    hint='Remove a circular template link or dynamic expansion.')
        error.cycle = paths
        return error

    def __str__(self):
        if self.path and not self.message.startswith(self.path):
            return f'{self.path}: {self.message}'
        return self.message

    def at(self, path):
        if self.path is None:
            self.path = str(path)
        return self

    def as_dict(self):
        return dict(code=self.code, message=self.message, path=self.path, field=self.field, hint=self.hint)
