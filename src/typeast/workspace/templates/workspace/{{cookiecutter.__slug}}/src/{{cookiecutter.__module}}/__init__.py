"""Register local extensions for the workspace."""

from .rules import add_label, format_body, reading_header


class Plugin:
    def __init__(self, root, options):
        self.root = root
        self.options = options

    def install(self, engine):
        engine.register(add_label, format_body, reading_header)
