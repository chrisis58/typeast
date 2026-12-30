"""Filesystem paths and resources from enabled packages."""
from dataclasses import dataclass
from importlib import resources
import os
from pathlib import Path
import sys
from urllib.parse import quote, unquote, urlsplit

from .diagnostics import DiagnosticError


CITATION_FILES = ('bibliography', 'csl', 'citation-abbreviations')


def resource_path(declared_in: str | Path, resource: str | Path) -> Path:
    """Resolve a local filesystem path relative to the file that declares it."""
    return (Path(declared_in).resolve().parent / resource).resolve()


def image_target(path: Path) -> str:
    """Encode a resolved local file as the target of a Pandoc Image node."""
    if not path.is_absolute():
        raise ValueError("image_target expects an absolute local path")
    return quote(path.as_posix(), safe="/:")


def local_resource_path(target: object, *, image: bool = False) -> str | None:
    """Return the local filename used for both fingerprinting and DOCX conversion."""
    if not isinstance(target, str) or not target or target.startswith(('//', '\\\\')):
        return None
    if target[:5].lower() == 'data:':
        return None
    try:
        url = urlsplit(target)
    except ValueError:
        return None
    if url.scheme == 'file':
        if url.netloc.lower() not in ('', 'localhost'):
            return None
        value = unquote(url.path)
        if sys.platform == 'win32' and value.startswith('/') and Path(value[1:]).drive:
            value = value[1:]
    elif url.netloc or (url.scheme and not Path(target).is_absolute()):
        return None
    elif image:
        # Strip URL suffixes before decoding. Keep the drive letter that
        # urlsplit would interpret as a scheme on Windows.
        value = unquote(target.partition('?')[0].partition('#')[0])
    else:
        # Ordinary metadata filenames can contain literal '#' and '%'.
        value = target
    return None if value.startswith(('//', '\\\\')) else value


def dependency_path(target: object) -> Path | None:
    """Decode a declaration to a local filename that can round-trip in a snapshot."""
    value = local_resource_path(str(target) if isinstance(target, Path) else target)
    if not value or not value.strip() or '\0' in value:
        return None
    path = Path(value)
    name = path.as_posix()
    # Mixed separators and file URI escapes can reveal a share or a drive-relative
    # path. A colon outside the drive can become a URI scheme after rebasing.
    if (name.startswith('//') or '\\' in name or (path.drive and not path.root)
            or ':' in name[len(path.drive):]):
        return None
    return path


@dataclass(frozen=True, slots=True)
class ResourceDeclarations:
    """Local inputs explicitly declared during one PARSE run. No filesystem reads."""

    _source: Path
    _targets: dict[tuple[Path, Path], None]

    def add(self, path: str | Path, *, relative_to: str | Path | None = None, field: str = 'resources') -> None:
        """Declare a local input. The declaring file and field locate invalid declarations."""
        source = self._source
        if not isinstance(field, str) or not field.strip():
            raise DiagnosticError('invalid_resource', 'field must be a nonempty parameter name',
                                  field='resources', path=source, hint='Pass a field name or omit field.')

        if relative_to is not None:
            owner = self._local(relative_to, 'relative_to', source, field)
            source = Path(os.path.normpath(source.parent / owner))
        self._targets[source.parent, self._local(path, 'path', source, field)] = None

    @staticmethod
    def _local(value: str | Path, label: str, source: Path, field: str) -> Path:
        target = dependency_path(value)
        if target is None:
            hint = ('Pass the path of the declaring file or omit relative_to.' if label == 'relative_to'
                    else 'Use a local filename or a local file: URI.')
            raise DiagnosticError('invalid_resource', f'Invalid {label} for {field!r}. Expected a local file.',
                                  field=field, path=source, hint=hint)
        return target


def relative_image(target: str) -> bool:
    """Return whether Pandoc would need a base directory for this image."""
    if Path(target).is_absolute():
        return False
    url = urlsplit(target)
    if url.scheme == "file":
        name = local_resource_path(target, image=True)
        return bool(name and not Path(name).anchor)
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
