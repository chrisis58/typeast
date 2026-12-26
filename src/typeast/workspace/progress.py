"""CLI progress on stderr, including a heartbeat during blocking external tools."""
import os
import sys
from threading import Event, Lock, Thread
from time import monotonic


class ConsoleProgress:
    def __init__(self, *, quiet=False, stream=None, interval=5, mode='auto',
                 command='publish', source=None, profile=None):
        self.quiet = quiet
        self.stream = stream if stream is not None else sys.stderr
        self.interval = interval
        self.started = self.updated = monotonic()
        self.message = 'Starting'
        self._stop = Event()
        self._lock = Lock()
        self._thread = None
        self.display = None
        interactive = (getattr(self.stream, 'isatty', lambda: False)()
                       and os.getenv('TERM') not in ('dumb', 'unknown'))
        if not quiet and (mode == 'rich' or (mode == 'auto' and interactive)):
            from ._rich_progress import RichDisplay
            self.display = RichDisplay(self.stream, interactive, command, source, profile)

    def on_progress_event(self, event):
        if self.display:
            self.display.event(event)

    def error(self, error):
        if self.display:
            self.display.error(error)
        else:
            print('Error: ' + str(error), file=self.stream)

    def _write(self, message):
        print(f'[{monotonic() - self.started:7.1f}s] {message}', file=self.stream, flush=True)

    def __call__(self, message):
        if self.display:
            self.display.update(message)
        elif not self.quiet:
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
        if self.display:
            self.display.start()
        elif not self.quiet:
            self._thread = Thread(target=self._heartbeat, daemon=True)
            self._thread.start()
        return self

    def __exit__(self, *exc):
        if self.display:
            self.display.finish(failed=exc[0] is not None)
        self._stop.set()
        if self._thread is not None:
            self._thread.join()
