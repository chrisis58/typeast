"""Register local extensions for the workspace."""

from .renderers import render_note


class Plugin:
    def __init__(self, root, options):
        self.root = root
        self.options = options

    def install(self, engine):
        engine.register(render_note)
