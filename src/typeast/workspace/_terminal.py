"""Terminal policy shared by build progress and command results."""
import codecs
import os


def interactive(stream):
    return (getattr(stream, 'isatty', lambda: False)()
            and os.getenv('TERM') not in ('dumb', 'unknown'))


def use_rich(mode, stream):
    return mode == 'rich' or (mode == 'auto' and interactive(stream))


def waiting_hint(message, elapsed):
    if elapsed >= 15 and 'Word: ' in message:
        return 'Check Word for a hidden dialog and verify writable TEMP/TMP folders.'
    return ''


def output_stream(stream, *, force_utf8=False):
    """Use UTF-8 for pipes, redirected files and JSON, preserving native terminal text."""
    if not force_utf8 and interactive(stream):
        return stream
    if isinstance(stream, codecs.StreamWriter) or getattr(stream, 'buffer', None) is None:
        return stream
    # Borrow the binary stream. Do not reconfigure or close a caller's TextIOWrapper.
    stream.flush()
    writer = codecs.getwriter('utf-8')(stream.buffer, errors='backslashreplace')
    writer.buffer, writer.encoding = stream.buffer, 'utf-8'
    return writer


def console_for(stream):
    from rich.console import Console

    terminal = interactive(stream)
    colors = terminal and 'NO_COLOR' not in os.environ
    stream = output_stream(stream)
    return Console(file=stream, force_terminal=terminal, color_system='auto' if colors else None,
                   markup=False, highlight=False, emoji=False, legacy_windows=None if terminal else False)


def supports_symbols(console):
    try:
        '✓✗⠋└┊┃→'.encode(console.encoding)
    except UnicodeEncodeError:
        return False
    return True
