"""CLI progress on stderr, including a heartbeat during blocking external tools."""
import sys
from threading import Event, Lock, Thread
from time import monotonic


class ConsoleProgress:
    def __init__(self, *, quiet=False, stream=None, interval=5):
        self.quiet = quiet
        self.stream = stream if stream is not None else sys.stderr
        self.interval = interval
        self.started = self.updated = monotonic()
        self.message = 'Starting'
        self._stop = Event()
        self._lock = Lock()
        self._thread = None

    def _write(self, message):
        print(f'[{monotonic() - self.started:7.1f}s] {message}', file=self.stream, flush=True)

    def __call__(self, message):
        if not self.quiet:
            with self._lock:
                self.message, self.updated = message, monotonic()
                self._write(message)

    def _heartbeat(self):
        while not self._stop.wait(self.interval):
            with self._lock:
                elapsed = monotonic() - self.updated
                if elapsed >= self.interval:
                    self._write(f'Waiting ({elapsed:.0f}s): {self.message}')

    def __enter__(self):
        if not self.quiet:
            self._thread = Thread(target=self._heartbeat, daemon=True)
            self._thread.start()
        return self

    def __exit__(self, *exc):
        self._stop.set()
        if self._thread is not None:
            self._thread.join()
