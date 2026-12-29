"""Nonblocking, per-output byte-range locks shared by publication and cleanup."""
from collections import Counter
from contextlib import contextmanager
import errno
from hashlib import sha256
import os
from pathlib import Path
from threading import Lock
from typing import BinaryIO

from .config import find_root


# POSIX record locks belong to the process. Closing *any* descriptor for the
# file would drop every range it holds, and locking the same byte twice would
# succeed. Share one descriptor and track local owners on both platforms.
_guard = Lock()
_active: dict[Path, tuple[BinaryIO, Counter[int]]] = {}

# One empty lock file. Named publications take a byte in the lower half,
# concurrent build processes take a byte in the upper half, and clean needs
# the entire range. Windows CRT lengths must fit in a signed 32-bit integer.
_PATH_BYTES = 1 << 30
_ALL_BYTES = (1 << 31) - 1


def _after_fork():
    global _guard
    _guard = Lock()
    for stream, _ in _active.values():
        stream.close()
    _active.clear()


if hasattr(os, 'register_at_fork'):
    os.register_at_fork(after_in_child=_after_fork)


def _offset(path):
    # Include the directory and numbered fallback. Stay within the signed
    # 32-bit seek range of the Windows CRT. No bytes are written, even past EOF.
    key = os.path.normcase(str(path.parent.resolve() / path.name))
    return int.from_bytes(sha256(os.fsencode(key)).digest()[:4], 'big') % _PATH_BYTES


def _range_lock(stream, offset, *, unlock=False):
    start, length = (0, _ALL_BYTES) if offset is None else (offset, 1)
    if os.name == 'nt':
        import msvcrt
        stream.seek(start)
        msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK if unlock else msvcrt.LK_NBLCK, length)
    else:
        import fcntl
        mode = fcntl.LOCK_UN if unlock else fcntl.LOCK_EX | fcntl.LOCK_NB
        fcntl.lockf(stream.fileno(), mode, length, start)


def publish_lock(path, *, workspace=None):
    root = workspace if workspace is not None else find_root(path.parent)
    return _lock(root, _offset(path))


@contextmanager
def writing_outputs(workspace):
    """Exclude cleanup throughout a build, without serializing simultaneous writers."""
    offset = _PATH_BYTES + os.getpid() % (_ALL_BYTES - _PATH_BYTES)
    with _lock(workspace, offset, shared=True) as acquired:
        if not acquired:
            raise OSError(f'Workspace cleanup in progress: {workspace}')
        yield


def cleanup_lock(workspace, *, dry_run=False):
    return _lock(workspace, None, preview=dry_run)


@contextmanager
def _lock(root, offset, *, shared=False, preview=False):
    lock = root / '.typeast' / 'locks' / 'outputs.lock'
    if not preview:
        # On Windows, resolving the path while its parents are being created
        # can give two spellings of the same file, with and without the extended prefix.
        lock.parent.mkdir(parents=True, exist_ok=True)
    elif not lock.exists():
        # No active writer. A preview must not create the lock or its parents.
        yield True
        return
    lock = lock.resolve()
    acquired = False
    # Serialize bookkeeping and the Windows seek/lock pair, never the build.
    with _guard:
        if lock not in _active:
            _active[lock] = (lock.open('r+b' if preview else 'a+b', buffering=0), Counter())
        stream, held = _active[lock]
        try:
            if shared and offset in held:
                held[offset] += 1
                acquired = True
            elif not held or (offset is not None and None not in held and offset not in held):
                _range_lock(stream, offset)
                held[offset] = 1
                acquired = True
        except OSError as error:
            if error.errno not in {errno.EACCES, errno.EAGAIN}:
                raise
        finally:
            if not held:
                del _active[lock]
                stream.close()
    try:
        yield acquired
    finally:
        if acquired:
            with _guard:
                if not stream.closed:  # A forked child discarded its inherited handles.
                    held[offset] -= 1
                    if not held[offset]:
                        del held[offset]
                        if held:
                            _range_lock(stream, offset, unlock=True)
                        else:
                            del _active[lock]
                            stream.close()  # Also releases the last range.
