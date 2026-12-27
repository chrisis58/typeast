"""Filesystem paths and resources from enabled packages."""
from dataclasses import dataclass
from importlib import resources
from pathlib import Path
import sys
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


@dataclass(frozen=True)
class PackagePath:
    """Canonical package-relative identity, independent of a wheel's installation path."""
    package: str
    parts: tuple[str, ...] = ()

    def __str__(self):
        return f'{self.package}::{"/".join(self.parts)}'

    def relative(self, name):
        # A nested YAML file can refer to siblings, but never leave the package.
        parts = list(self.parts[:-1])
        for part in name.split('/'):
            if part == '..' and parts:
                parts.pop()
            elif part == '.':
                continue
            elif (not part or part != part.strip() or part.endswith('.')
                  or any(ch in part for ch in '\\:\0')):
                raise ValueError(f'Invalid package path {name!r} in {self}')
            else:
                parts.append(part)
        return PackagePath(self.package, tuple(parts))

    def resource(self, packages):
        # Only a plugin factory selected by the host can make a package available.
        # In particular, never pass a module name from Markdown to import_module.
        if self.package == 'typeast':
            module = sys.modules['typeast']
        elif packages is None or self.package not in packages:
            raise ValueError(f'Package {self.package!r} is not enabled for YAML includes: {self}')
        else:
            module = packages[self.package]
            if module is None:
                raise ValueError(f'Ambiguous plugin package in YAML include: {self}')
        root = resources.files(module)
        target = root
        for part in self.parts:
            target = target.joinpath(part)
        if isinstance(target, Path):
            # Traversables in a zip need no extraction. Reject filesystem symlinks
            # that resolve outside the package, including links in parent folders.
            roots = [root] if isinstance(root, Path) else map(Path, module.__path__)
            resolved = target.resolve()
            if not any(resolved.is_relative_to(folder.resolve()) for folder in roots):
                raise ValueError(f'YAML resource escapes its package: {self}')
        return target
