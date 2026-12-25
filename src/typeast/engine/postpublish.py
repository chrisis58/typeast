"""Named actions on a successfully published DOCX."""
from dataclasses import dataclass, field
from logging import Logger
from pathlib import Path

from .execution import extension_logger


@dataclass(frozen=True)
class PostPublishContext:
    docx: Path
    build_report: Path
    workspace: Path
    profile: str | None
    log: Logger = field(default_factory=extension_logger, kw_only=True, repr=False, compare=False)
    report: dict = field(default_factory=dict, kw_only=True, repr=False, compare=False)


@dataclass(frozen=True)
class PostPublishResult:
    message: str
    outputs: tuple[Path, ...] = ()
