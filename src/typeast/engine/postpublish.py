"""Named actions on a successfully published DOCX."""
from dataclasses import dataclass, field
from logging import Logger
from pathlib import Path

from .execution import _Invocation, _WarningContext, extension_logger
from .parameters import Metadata


@dataclass(frozen=True)
class PostPublishContext(_WarningContext):
    docx: Path
    build_report: Path
    workspace: Path
    profile: str | None
    _invocation: _Invocation | None = field(default=None, kw_only=True, repr=False, compare=False)
    meta: Metadata = field(default_factory=Metadata, kw_only=True, repr=False, compare=False)
    log: Logger = field(default_factory=extension_logger, kw_only=True, repr=False, compare=False)
    report: dict = field(default_factory=dict, kw_only=True, repr=False, compare=False)


@dataclass(frozen=True)
class PostPublishResult:
    """Declare a UTF-8 message and the paths saved by one post-publish action.

    For one file, use outputs=(path,). Valid outputs remain visible even
    if the separate statistics in ctx.report fail validation.
    """

    message: str
    outputs: tuple[Path, ...] = ()
