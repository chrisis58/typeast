"""Register local extensions for the workspace."""

from collections.abc import Mapping
from pathlib import Path

from typeast import RenderPipeline

from .renderer import add_label, format_body, reading_header


class Plugin:
    def __init__(self, root: Path, options: Mapping[str, object]) -> None:
        self.root = root
        self.options = options

    def install(self, engine: RenderPipeline) -> None:
        engine.register(add_label, format_body, reading_header)
