"""Local files used by renderer extensions."""
from pathlib import Path
from urllib.parse import quote, urlsplit


def resource_path(declared_in: str | Path, resource: str | Path) -> Path:
    """Resolve a local filesystem path relative to the file that declares it."""
    return (Path(declared_in).resolve().parent / resource).resolve()


def image_target(path: Path) -> str:
    """Encode a resolved local file as the target of a Pandoc Image node."""
    if not path.is_absolute():
        raise ValueError("image_target expects an absolute local path")
    return quote(path.as_posix(), safe="/:")


def relative_image(target: str) -> bool:
    """Return whether Pandoc would need a base directory for this image."""
    if Path(target).is_absolute():
        return False
    url = urlsplit(target)
    if url.scheme == "file":
        return not (url.netloc or url.path.startswith("/"))
    # A drive-relative Windows name (C:logo.png) is not an absolute URI.
    return bool(Path(target).drive) or not (url.scheme or url.netloc)
