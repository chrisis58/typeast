"""Nonblocking, per-output byte-range locks shared by publication and cleanup."""
from contextlib import contextmanager
import errno
from hashlib import sha256
import os
from threading import Lock

from .config import find_root


# POSIX record locks belong to the process. Closing *any* descriptor for the
# file would drop every range it holds, and locking the same byte twice would
# succeed. Share one descriptor and track local owners on both platforms.
_guard = Lock()
_active = {}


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
    return int.from_bytes(sha256(os.fsencode(key)).digest()[:4], 'big') & 0x7fffffff


def _range_lock(stream, offset, *, unlock=False):
    if os.name == 'nt':
        import msvcrt
        stream.seek(offset)
        msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK if unlock else msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        mode = fcntl.LOCK_UN if unlock else fcntl.LOCK_EX | fcntl.LOCK_NB
        fcntl.lockf(stream.fileno(), mode, 1, offset)


@contextmanager
def publish_lock(path, *, workspace=None):
    root = workspace if workspace is not None else find_root(path.parent)
    lock = (root / '.typeast' / 'locks' / 'outputs.lock').resolve()
    offset = _offset(path)
    acquired = False
    # Serialize bookkeeping and the Windows seek/lock pair, never the build.
    with _guard:
        if lock not in _active:
            lock.parent.mkdir(parents=True, exist_ok=True)
            _active[lock] = (lock.open('a+b', buffering=0), set())
        stream, held = _active[lock]
        try:
            if offset not in held:
                _range_lock(stream, offset)
                held.add(offset)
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
                    held.remove(offset)
                    if held:
                        _range_lock(stream, offset, unlock=True)
                    else:
                        del _active[lock]
                        stream.close()  # Also releases the last range.
