"""Pandoc process access and JSON traversal shared by readers and writers."""
from collections.abc import Iterable, Iterator
from pathlib import Path
import shutil
import subprocess
from typing import Any

from .diagnostics import DiagnosticError


def pandoc_executable() -> str:
    """Resolve the same executable for every frontend without mutating PATH."""
    import pypandoc

    try:
        candidate = pypandoc.get_pandoc_path()
    except OSError as error:
        raise DiagnosticError("pandoc_unavailable", str(error),
                              hint="Install pypandoc-binary or configure PYPANDOC_PANDOC.") from error
    return str(Path(shutil.which(candidate) or candidate).resolve())


def run_pandoc(args, source_dir, data=None, *, fail_on_warnings=True, check=True):
    """Return the process so callers can inspect diagnostics or translate filenames."""
    flags = ["--fail-if-warnings"] if fail_on_warnings else []
    process = subprocess.run(
        [pandoc_executable(), *flags, *args], input=data, cwd=source_dir,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
    )
    if check and process.returncode:
        raise ValueError(process.stderr.decode("utf-8", errors="replace").strip())
    return process


def pandoc(args: Iterable[str | Path], source_dir: str | Path, data: bytes | None = None, *,
           fail_on_warnings: bool = True) -> bytes:
    """Run the engine's Pandoc in source_dir with optional stdin bytes and return stdout bytes.

    Warnings are fatal by default. A nonzero exit raises ValueError with the decoded stderr.
    """
    return run_pandoc(args, source_dir, data, fail_on_warnings=fail_on_warnings).stdout


def nodes(value: object, kind: str) -> Iterator[Any]:
    """Yield each matching Pandoc payload in document order, or None for a tag without c."""
    children: Iterable[Any]
    if isinstance(value, dict):
        if value.get("t") == kind:
            yield value.get("c")
        # Metadata maps have arbitrary keys. Only containers can hold more nodes.
        children = value.values()
    elif isinstance(value, list):
        children = value
    else:
        return
    for child in children:
        if isinstance(child, (dict, list)):
            yield from nodes(child, kind)
