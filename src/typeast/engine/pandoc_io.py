"""Pandoc process access and JSON traversal shared by readers and writers."""
from collections.abc import Iterable, Iterator
import locale
from pathlib import Path
import shutil
import subprocess
import sys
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


def _stderr_encoding() -> str:
    # On Windows the ANSI code page applies even when Python runs in UTF-8 mode.
    return "mbcs" if sys.platform == "win32" else locale.getpreferredencoding(False)


def pandoc_message(stderr: bytes) -> str:
    """Pandoc can mix UTF-8 warnings and native filesystem errors in one stream."""
    lines = []
    for line in stderr.splitlines(keepends=True):
        try:
            lines.append(line.decode("utf-8"))
        except UnicodeDecodeError:
            lines.append(line.decode(_stderr_encoding(), errors="replace"))
    return "".join(lines).strip()


def run_pandoc(args, source_dir, data=None, *, fail_on_warnings=True, check=True):
    """Return the process so callers can inspect diagnostics or translate filenames."""
    flags = ["--fail-if-warnings"] if fail_on_warnings else []
    process = subprocess.run(
        [pandoc_executable(), *flags, *args], input=data, cwd=source_dir,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
    )
    if check and process.returncode:
        raise ValueError(pandoc_message(process.stderr))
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
