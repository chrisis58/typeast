"""Open or close Word documents for publication hooks."""
import os
from pathlib import Path
import re
import subprocess
import sys


def close_open(path):
    """Close unchanged Word windows for this output so the next build can replace it."""
    try:
        import win32com.client
    except ImportError:
        return
    try:
        word = win32com.client.GetActiveObject('Word.Application')
    except Exception:
        return  # Word is not running; nothing holds the output open.
    pattern = re.compile(re.escape(path.stem) + r'(-\d+)?', re.IGNORECASE)
    for document in list(word.Documents):
        try:
            full = Path(str(document.FullName))
        except Exception:
            continue
        if full.parent != path.parent or not pattern.fullmatch(full.stem):
            continue
        if not document.Saved:
            print(f'Word window has unsaved changes; left open: {full}', file=sys.stderr)
            continue
        try:
            document.Close(False)
        except Exception as error:
            print(f'Could not close {full}: {error}', file=sys.stderr)
            continue
        print('Closed: ' + str(full))


def open_path(path):
    if sys.platform == 'win32':
        # A debugger can close its Windows job as soon as the build exits.
        # Launch the desktop application from outside that job.
        flags = subprocess.CREATE_BREAKAWAY_FROM_JOB | subprocess.CREATE_NO_WINDOW
        launcher = (
            'import os, sys\n'
            'try:\n'
            '    os.startfile(sys.argv[1])\n'
            'except OSError as error:\n'
            '    sys.exit(str(error))\n'
        )
        try:
            result = subprocess.run([sys.executable, '-X', 'utf8', '-c', launcher, str(path)],
                                    creationflags=flags, stderr=subprocess.PIPE,
                                    encoding='utf-8', errors='replace')
        except PermissionError:
            # A Windows job may disallow independent child processes.
            os.startfile(path)
            return
        if result.returncode:
            detail = result.stderr.strip() or f'Windows document launcher exited with status {result.returncode}'
            raise OSError(detail)
    elif sys.platform == 'darwin':
        subprocess.Popen(['open', str(path)])
    else:
        subprocess.Popen(['xdg-open', str(path)])
