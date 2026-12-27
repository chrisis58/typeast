"""Word automation for document layout and PDF export."""
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from io import BytesIO
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from time import perf_counter
from zipfile import ZipFile

from lxml import etree as ET

from typeast.engine import DiagnosticError

W = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'
NS = {'w': W}


@dataclass(frozen=True)
class AppliedWordLayout:
    """A callback applied the edit in Word; data mirrors it for layout scans.

    Word's next Save remains authoritative for published bytes and field caches.
    """
    data: bytes


def field_results(root):
    """Read field codes and cached text, treating a directory as one field."""
    prefix = '{' + W + '}'
    simple, control, instruction, text = (prefix + tag for tag in ('fldSimple', 'fldChar', 'instrText', 't'))
    stack, results = [], []

    def finish():
        item = stack.pop()
        if not any(field['code'].lstrip().upper().startswith('TOC ') for field in stack):
            results.append((item['code'].strip(), ''.join(item['text'])))

    for event, node in ET.iterwalk(root, events=('start', 'end'), tag=(simple, control, instruction, text)):
        if node.tag == simple:
            if event == 'start':
                stack.append({'code': node.get(prefix + 'instr', ''), 'text': [], 'result': True})
            elif stack:
                finish()
        elif event == 'start':
            if node.tag == control:
                kind = node.get(prefix + 'fldCharType')
                if kind == 'begin':
                    stack.append({'code': '', 'text': [], 'result': False})
                elif kind == 'separate' and stack:
                    stack[-1]['result'] = True
                elif kind == 'end' and stack:
                    finish()
            elif node.tag == instruction:
                if stack and not stack[-1]['result']:
                    stack[-1]['code'] += node.text or ''
            elif node.text:
                for item in stack:
                    if item['result']:
                        item['text'].append(node.text)
    return results


def index_results(data):
    """Read outer TOC results, including text inside nested PAGEREF fields."""
    with ZipFile(BytesIO(data)) as z:
        root = ET.fromstring(z.read('word/document.xml'))
    return [(code, text) for code, text in field_results(root) if re.match(r'TOC\b', code, re.I)]


def stable_non_index_fields(data):
    """Return cached non-index fields eligible for page-number-only checks."""
    results = []
    with ZipFile(BytesIO(data)) as archive:
        for name in sorted(archive.namelist()):
            if not re.fullmatch(r'word/(?:document|header\d+|footer\d+|footnotes|endnotes|comments)\.xml', name):
                continue
            for code, text in field_results(ET.fromstring(archive.read(name))):
                parts = code.split()
                kind = parts[0].upper() if parts else ''
                if kind == 'TOC':
                    continue
                if kind == 'PAGE' and re.match(r'word/(?:header|footer)', name):
                    pass
                elif kind == 'REF' and r'\p' not in code.lower() or kind == 'SEQ':
                    pass
                else:
                    # Page references outside a directory and dynamic fields
                    # still require the ordinary full verification.
                    return None
                results.append((name, ' '.join(parts), text))
    return results


def clear_refresh_requests(data):
    """Remove opening requests; call after real updates, never as their substitute."""
    result = BytesIO()
    with ZipFile(BytesIO(data)) as source, ZipFile(result, 'w') as target:
        for info in source.infolist():
            value = source.read(info.filename)
            if info.filename.startswith('word/') and info.filename.endswith('.xml'):
                root = ET.fromstring(value)
                changed = False
                for node in root.xpath('.//w:fldChar[@w:dirty]|.//w:fldSimple[@w:dirty]', namespaces=NS):
                    node.attrib.pop('{' + W + '}dirty'); changed = True
                for node in root.xpath('.//w:updateFields', namespaces=NS):
                    node.getparent().remove(node); changed = True
                if changed:
                    value = ET.tostring(root, encoding='UTF-8', xml_declaration=True, standalone=True)
            target.writestr(info, value)
    return result.getvalue()


def restore_display_style_ids(saved, expected):
    """Restore the IDs of styles whose display names changed during rendering."""
    if not expected:
        return saved
    with ZipFile(BytesIO(saved)) as edited:
        root = ET.fromstring(edited.read('word/styles.xml'))
        value, style_id = f'{{{W}}}val', f'{{{W}}}styleId'
        actual = {}
        for style in root.findall('w:style', NS):
            name = style.find('w:name', NS)
            if name is not None:
                actual[name.get(value).casefold()] = style.get(style_id)
        replacements = {actual[name]: identifier for name, identifier in expected.items()
                        if name in actual and actual[name] != identifier}
        if not replacements:
            return saved
        # Word may assign a regenerated ID to another style. Keep its references
        # intact by moving it to a free ID before restoring the configured one.
        reserved = set(actual.values()) | set(expected.values())
        for identifier in set(replacements.values()) & set(actual.values()) - replacements.keys():
            alternate = identifier + 'Word'
            while alternate in reserved:
                alternate += '_'
            replacements[identifier] = alternate
            reserved.add(alternate)

        result = BytesIO()
        reference_tags = tuple(f'{{{W}}}{tag}' for tag in (
            'pStyle', 'rStyle', 'tblStyle', 'basedOn', 'next', 'link',
            'styleLink', 'numStyleLink', 'defaultTableStyle',
        ))
        with ZipFile(result, 'w') as target:
            for item in edited.infolist():
                content = edited.read(item)
                if item.filename.startswith('word/') and item.filename.endswith('.xml'):
                    root = ET.fromstring(content)
                    changed = False
                    for node in root.iter(f'{{{W}}}style', *reference_tags):
                        key = f'{{{W}}}styleId' if node.tag == f'{{{W}}}style' else f'{{{W}}}val'
                        if node.get(key) in replacements:
                            node.set(key, replacements[node.get(key)])
                            changed = True
                    if changed:
                        content = ET.tostring(root, encoding='UTF-8', xml_declaration=True, standalone=True)
                target.writestr(item, content)
        return result.getvalue()


def update_story_fields(document):
    """Refresh stories once, deferring known directories to their own update.

    Fields.Update also rebuilds unlocked TOC fields. Temporarily locking those
    fields avoids rebuilding each directory here and again immediately after
    this call. Preserve pre-existing locks and restore ours even on failure.
    """
    unlocked = []
    try:
        for collection in (document.TablesOfContents, document.TablesOfFigures):
            for index in range(1, collection.Count + 1):
                fields = collection.Item(index).Range.Fields
                if fields.Count:
                    field = fields.Item(1)
                    if field.Type == 13 and not field.Locked:  # wdFieldTOC
                        unlocked.append(field)
                        field.Locked = True
        for story in document.StoryRanges:
            current = story
            while current is not None:
                current.Fields.Update()
                current = current.NextStoryRange
    finally:
        for field in reversed(unlocked):
            field.Locked = False


class _WordSession:
    """Own only the private instance and record time spent in each operation."""

    def __init__(self, progress, *, pdf=False):
        if os.name != 'nt':
            task = 'PDF export' if pdf else 'Word postprocessing'
            raise RuntimeError(f'{task} requires Windows desktop Word')
        self.pdf = pdf
        self.progress = progress
        self.timings = {}
        self.word = self.document = None
        self.pass_number = None

    def notify(self, message):
        if self.progress is not None:
            self.progress(f'Word: {message}')

    @contextmanager
    def step(self, key, operation):
        if self.pass_number is not None:
            operation += f' (pass {self.pass_number})'
        self.notify(operation)
        start = perf_counter()
        try:
            yield
        except DiagnosticError:
            raise  # Preserve the failing extension and its original cause.
        except Exception as error:
            hresult = getattr(error, 'hresult', None)
            code = f' (HRESULT 0x{hresult & 0xffffffff:08X})' if isinstance(hresult, int) else ''
            hint = ('Check Word for a blocked dialog. Verify that TEMP, TMP and the Word cache '
                    'are writable by the current user.')
            if key == 'export_pdf':
                hint += ' Check the output folder and available disk space.'
            raise DiagnosticError('word_automation_failed', f'Word could not {operation}{code}: {error}',
                                  field=f'word.{key}', hint=hint) from error
        finally:
            self.timings[key] = round(self.timings.get(key, 0) + (perf_counter() - start), 6)

    def _on_exit(self, stack, action):
        def cleanup(exc_type, exc, traceback):
            try:
                action()
            except Exception as error:
                if exc_type is None:
                    raise
                # A second COM error must not replace a plugin's diagnostic.
                self.notify(f'cleanup also failed: {error}')
        stack.push(cleanup)

    def start(self, stack):
        def release_com():
            # Both the final proxy release and CoUninitialize can block after Quit.
            with self.step('release_com', 'release COM resources'):
                self.document = self.word = None
                pythoncom.CoUninitialize()

        def quit_word():
            with self.step('quit', 'quit the private instance'):
                if self.pdf:
                    self.word.Quit(0)
                else:
                    self.word.Quit()

        with self.step('start', 'start a private instance'):
            try:
                import pythoncom
                import win32com.client
            except ImportError as error:
                raise DiagnosticError('word_unavailable', 'Word automation requires pywin32', field='word.start',
                                      hint='Install the typeast[word] extra on Windows with desktop Word.') from error
            pythoncom.CoInitialize()
            self._on_exit(stack, release_com)
            self.word = win32com.client.DispatchEx('Word.Application')
            self._on_exit(stack, quit_word)
            self._on_exit(stack, self.close)
            self.word.Visible = False
            self.word.DisplayAlerts = 0
            self.word.AutomationSecurity = 3
            if not self.pdf:
                self.word.ScreenUpdating = False
                self.version = str(self.word.Version)

    def open(self, path, *, key='open', read_only=False, **options):
        operation = {'open': 'open the document', 'reopen_layout': 'reopen the changed layout',
                     'reopen': 'reopen the saved document for verification'}[key]
        with self.step(key, operation):
            if key == 'reopen':
                self.word.DisplayAlerts = -1
            self.document = self.word.Documents.Open(str(path), ReadOnly=read_only, AddToRecentFiles=False, **options)
        return self.document

    def close(self):
        if self.document is not None:
            with self.step('close', 'close the document'):
                self.document.Close(False)
                self.document = None

    def save(self, path):
        with self.step('save', 'save the working document'):
            self.document.Saved = False
            self.document.Save()
            return path.read_bytes()

    def paginate(self, *, initial=False):
        key = 'initial_pagination' if initial else 'repaginate'
        with self.step(key, 'paginate the initial layout' if initial else 'recalculate pagination'):
            self.document.Repaginate()


def export_pdf_with_word(source, output, *, progress=None, report=None):
    """Export the actual publication without updating fields or saving changes."""
    session = _WordSession(progress, pdf=True)
    if report is not None:
        report['timings_seconds'] = session.timings
    with ExitStack() as stack:
        session.start(stack)
        session.open(source, read_only=True, ConfirmConversions=False, Visible=False)
        with session.step('export_pdf', 'export the PDF'):
            session.document.ExportAsFixedFormat(str(output), 17)  # wdExportFormatPDF


def update_with_word(data, *, progress=None, pagination=None, display_style_ids=None, actions=(), refresh=True):
    """Return saved, reopened, verified bytes; leave all user documents alone."""
    expected = len(index_results(data))
    if not expected and pagination is None and not actions:
        return data, {'status': 'not-applicable', 'indices': 0}
    session = _WordSession(progress)
    try:
        with ExitStack() as stack:
            # Register the directory first so Word releases its files before removal.
            with session.step('prepare', 'prepare the working copy'):
                directory = stack.enter_context(TemporaryDirectory(prefix='document-word-export-'))
                working = Path(directory) / 'document.docx'
                loaded = clear_refresh_requests(data)
                working.write_bytes(loaded)
            session.start(stack)
            # Release local document, range and collection proxies before COM teardown.
            return _update_document(session, working, loaded, expected, actions=actions, refresh=refresh,
                                    pagination=pagination, display_style_ids=display_style_ids)
    except (DiagnosticError, RuntimeError):
        raise
    except Exception as error:
        raise RuntimeError('Word directory export failed; previous output was kept: ' + str(error)) from error


def _update_document(session, working, loaded, expected, *, actions, refresh, pagination, display_style_ids):
    session.open(working)
    session.paginate(initial=True)
    for action in actions:
        with session.step('actions', 'run a document callback'):
            result = action(loaded, session.document)
        if result is not None and not isinstance(result, (bytes, AppliedWordLayout)):
            raise RuntimeError('Word postprocessor must return bytes, AppliedWordLayout or None')
        if isinstance(result, bytes) and result != loaded:
            session.close()
            with session.step('prepare', 'prepare the changed working copy'):
                loaded = clear_refresh_requests(result)
                working.write_bytes(loaded)
            session.open(working, key='reopen_layout')
            session.paginate()
        else:
            session.paginate()
            loaded = session.save(working)
    if not refresh:
        session.close()
        with session.step('prepare', 'prepare the saved document'):
            result = restore_display_style_ids(clear_refresh_requests(working.read_bytes()), display_style_ids)
            indices = len(index_results(result))
        return result, {'status': 'pending' if indices else 'not-applicable',
                        'indices': indices, 'word_actions': len(actions), 'word_version': session.version,
                        'timings_seconds': session.timings}
    if actions:
        expected = len(index_results(loaded))
    indices, report = _stabilize_layout(session, working, loaded, expected, pagination)
    session.close()
    with session.step('prepare', 'prepare the saved document for verification'):
        result = restore_display_style_ids(clear_refresh_requests(working.read_bytes()), display_style_ids)
        working.write_bytes(result)
    # Reopen without an explicit update or suppression of confirmation dialogs.
    document = session.open(working, key='reopen', read_only=True)
    with session.step('verify_reopen', 'verify the saved directory caches'):
        reopened = []
        for collection in (document.TablesOfContents, document.TablesOfFigures):
            for i in range(1, collection.Count + 1):
                item = collection.Item(i).Range
                reopened.append((int(item.Start), str(item.Text)))
        saved_text = [''.join(text.split()) for _, text in indices]
        actual_text = [''.join(text.split()) for _, text in sorted(reopened)]
        if actual_text != saved_text or index_results(working.read_bytes()) != indices:
            raise DiagnosticError('word_verification_failed', 'Word directory results were not preserved on reopen',
                                  field='word.verify_reopen',
                                  hint='Check opening field updates and directory caches in the saved file.')
    session.close()
    report.update(status='passed', indices=expected, timings_seconds=session.timings,
                  reopened_without_update=True, word_version=session.version,
                  refresh_requests=0, reopened_with_alerts_enabled=True)
    return result, report


def _stabilize_layout(session, working, loaded, expected, pagination):
    """Return the stable directory snapshot and the passes that produced it."""
    document = session.document
    previous = previous_fields = None
    layout_changes = stable_attempts = field_updates = page_checks = skipped_saves = 0
    in_place_changes = layout_reopens = 0
    refresh_fields = True
    page_checks_enabled = expected and getattr(pagination, 'page_number_verification', False)
    can_scan_loaded = getattr(pagination, 'accepts_loaded_docx', False)
    max_layout_changes = getattr(pagination, 'max_layout_changes', 30)
    # Allow a settle-only pass for each possible layout change.
    max_attempts = 2 * max_layout_changes + 6 if pagination is not None else 6
    history = []

    def unstable():
        return DiagnosticError('word_layout_unstable',
                               f'Word directory page numbers did not stabilize after {attempt} passes',
                               field='word.pagination',
                               hint='Check changing page counts, directory fields and pagination rules.')

    def finish_pass(outcome, **details):
        history.append(dict(number=attempt, mode=mode, outcome=outcome,
                            elapsed_seconds=round(perf_counter() - started, 6), **details))

    for attempt in range(1, max_attempts + 1):
        session.pass_number = attempt
        started = perf_counter()
        verify_page_numbers = refresh_fields and page_checks_enabled and previous_fields is not None
        mode = 'page-numbers' if verify_page_numbers else 'fields' if refresh_fields else 'layout'
        session.notify(f'layout pass {attempt} ({mode})')
        if verify_page_numbers:
            page_checks += 1
            with session.step('page_numbers', 'verify directory page numbers'):
                for collection in (document.TablesOfContents, document.TablesOfFigures):
                    for i in range(1, collection.Count + 1):
                        collection.Item(i).UpdatePageNumbers()
            session.paginate()
        elif refresh_fields:
            field_updates += 1
            with session.step('fields', 'update fields in all stories'):
                update_story_fields(document)
            with session.step('directories', 'rebuild directories and figure/table lists'):
                for collection in (document.TablesOfContents, document.TablesOfFigures):
                    for i in range(1, collection.Count + 1):
                        collection.Item(i).Update()
            session.paginate()
        if refresh_fields or not can_scan_loaded:
            # Persist Word's caches before inspecting or publishing them.
            updated = session.save(working)
        else:
            # Only physical pages were read since opening these bytes.
            skipped_saves += 1
            updated = loaded
        if pagination is not None:
            with session.step('layout', 'apply application pagination rules'):
                changed = pagination(updated, document)
            if changed is not None:
                applied = isinstance(changed, AppliedWordLayout)
                change_data = changed.data if applied else changed
                if not isinstance(change_data, bytes) or change_data == updated:
                    raise RuntimeError('pagination callback must return changed bytes, AppliedWordLayout or None')
                layout_changes += 1
                if layout_changes > max_layout_changes:
                    raise DiagnosticError('word_layout_unstable',
                                          f'Word pagination did not converge after {max_layout_changes} changes '
                                          f'(pass {attempt})', field='word.layout',
                                          hint='Check whether the pagination rules reverse earlier edits.')
                if applied:
                    in_place_changes += 1
                    loaded = change_data
                else:
                    layout_reopens += 1
                    session.close()
                    with session.step('prepare', 'prepare the changed layout'):
                        loaded = clear_refresh_requests(change_data)
                        working.write_bytes(loaded)
                    document = session.open(working, key='reopen_layout')
                session.paginate()
                finish_pass('changed-in-place' if applied else 'reopened')
                previous = previous_fields = None
                if verify_page_numbers:
                    page_checks_enabled = False
                stable_attempts = 0
                # Stabilize application layout before rebuilding all
                # directories again. New fields are refreshed below
                # and pagination is rechecked after that refresh.
                refresh_fields = False
                continue
        if not refresh_fields:
            finish_pass('settled')
            session.notify('application layout settled, refreshing fields next')
            refresh_fields = True
            loaded = updated
            continue
        stable_attempts += 1
        if stable_attempts > 6:
            raise unstable()
        with session.step('verify', 'check the saved fields and page count'):
            indices = index_results(updated)
            if len(indices) != expected or any(not text.strip() for _, text in indices):
                raise DiagnosticError('word_verification_failed',
                                      f'Word did not populate every directory on pass {attempt}',
                                      field='word.directories', hint='Check the directory field codes and styles.')
            if any(re.search(r'Error!|错误!|错误！', text) for _, text in indices):
                raise DiagnosticError('word_verification_failed',
                                      f'Word reported a directory field error on pass {attempt}',
                                      field='word.directories', hint='Check field references and bookmarks.')
            state = (int(document.ComputeStatistics(2)), indices)
            current_fields = stable_non_index_fields(updated) if page_checks_enabled else None
        if state == previous and (not verify_page_numbers or current_fields == previous_fields):
            finish_pass('stable', pages=state[0])
            unit = 'page' if state[0] == 1 else 'pages'
            session.notify(f'stable after {attempt} passes ({state[0]} {unit})')
            break
        if previous is None:
            reason = 'first-result'
        elif state[0] != previous[0]:
            reason = 'page-count'
        elif indices != previous[1]:
            reason = 'directories'
        else:
            reason = 'fields'
        if verify_page_numbers:
            finish_pass('full-refresh', pages=state[0], reason=reason)
            session.notify('directory page check changed results, returning to full field refresh')
            page_checks_enabled = False
            previous = previous_fields = None
        else:
            previous = state
            previous_fields = None
            if current_fields is not None:
                with session.step('verify', 'check whether a page-only update is safe'):
                    if current_fields == stable_non_index_fields(loaded):
                        previous_fields = current_fields
            finish_pass('verify-again', pages=state[0], reason=reason)
            session.notify('verify layout and directories in the next pass')
        loaded = updated
    else:
        raise unstable()
    session.pass_number = None
    return state[1], {
        'pages': state[0], 'passes': attempt, 'pass_history': history,
        'field_update_passes': field_updates, 'index_page_verification_passes': page_checks,
        'layout_saves_skipped': skipped_saves, 'layout_changes': layout_changes,
        'in_place_layout_changes': in_place_changes, 'layout_reopens': layout_reopens,
        'pagination': 'passed' if pagination is not None else 'not-applicable',
    }
