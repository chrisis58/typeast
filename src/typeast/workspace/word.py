"""Word automation for document layout and PDF export."""
from contextlib import ExitStack
from dataclasses import dataclass
from io import BytesIO
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory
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


def export_pdf_with_word(source, output):
    """Export the actual publication without updating fields or saving changes."""
    if os.name != 'nt':
        raise RuntimeError('PDF export requires Windows desktop Word')
    try:
        import pythoncom
        import win32com.client
    except ImportError as error:
        raise RuntimeError('PDF export requires pywin32; install the typeast[word] extra') from error

    with ExitStack() as stack:
        pythoncom.CoInitialize()
        stack.callback(pythoncom.CoUninitialize)
        word = win32com.client.DispatchEx('Word.Application')
        stack.callback(word.Quit, 0)
        word.Visible = False
        word.DisplayAlerts = 0
        word.AutomationSecurity = 3
        document = word.Documents.Open(str(source), ReadOnly=True, AddToRecentFiles=False,
                                       ConfirmConversions=False, Visible=False)
        stack.callback(document.Close, False)
        document.ExportAsFixedFormat(str(output), 17)  # wdExportFormatPDF


def update_with_word(data, *, progress=None, pagination=None, display_style_ids=None, actions=(), refresh=True):
    """Return saved, reopened, verified bytes; leave all user documents alone."""
    def notify(message):
        if progress is not None:
            progress(message)

    expected = len(index_results(data))
    if not expected and pagination is None and not actions:
        return data, {'status': 'not-applicable', 'indices': 0}
    if os.name != 'nt':
        raise RuntimeError('Word postprocessing requires Windows desktop Word')
    try:
        import pythoncom
        import win32com.client
    except ImportError as error:
        raise RuntimeError('Word export requires pywin32; install the typeast[word] extra') from error
    document = None

    def close_document():
        # Actions can replace the currently open document.
        if document is not None:
            document.Close(False)

    try:
        with ExitStack() as stack:
            # Word must release the file before the temporary directory is
            # removed, including when a callback fails mid-session.
            directory = stack.enter_context(TemporaryDirectory(prefix='document-word-export-'))
            pythoncom.CoInitialize()
            stack.callback(pythoncom.CoUninitialize)
            working = Path(directory) / 'document.docx'
            # Suppress the old on-open request in this private copy. We explicitly
            # update all story fields and indexes below before publishing anything.
            loaded = clear_refresh_requests(data)
            working.write_bytes(loaded)
            notify('Word: start private instance and open document')
            word = win32com.client.DispatchEx('Word.Application')
            stack.callback(word.Quit)
            stack.callback(close_document)
            word.Visible = False
            word.ScreenUpdating = False
            word.DisplayAlerts = 0
            word.AutomationSecurity = 3
            document = word.Documents.Open(str(working), ReadOnly=False, AddToRecentFiles=False)
            notify("Word: paginate the initial layout")
            document.Repaginate()
            for action in actions:
                result = action(loaded, document)
                if result is not None and not isinstance(result, (bytes, AppliedWordLayout)):
                    raise RuntimeError('Word postprocessor must return bytes, AppliedWordLayout or None')
                if isinstance(result, bytes) and result != loaded:
                    document.Close(False); document = None
                    loaded = clear_refresh_requests(result)
                    working.write_bytes(loaded)
                    document = word.Documents.Open(str(working), ReadOnly=False, AddToRecentFiles=False)
                    document.Repaginate()
                else:
                    document.Repaginate()
                    document.Saved = False
                    document.Save()
                    loaded = working.read_bytes()
            if not refresh:
                version = str(word.Version)
                document.Close(False); document = None
                result = restore_display_style_ids(clear_refresh_requests(working.read_bytes()), display_style_ids)
                indices = len(index_results(result))
                return result, {'status': 'pending' if indices else 'not-applicable',
                                'indices': indices, 'word_actions': len(actions), 'word_version': version}
            if actions:
                expected = len(index_results(loaded))
            previous = previous_fields = None
            layout_changes = stable_attempts = field_updates = page_checks = skipped_saves = 0
            in_place_changes = layout_reopens = 0
            refresh_fields = True
            page_checks_enabled = expected and getattr(pagination, 'page_number_verification', False)
            can_scan_loaded = getattr(pagination, 'accepts_loaded_docx', False)
            max_layout_changes = getattr(pagination, 'max_layout_changes', 30)
            # Allow a settle-only pass for each possible layout change.
            max_attempts = 2 * max_layout_changes + 6 if pagination is not None else 6
            for attempt in range(1, max_attempts + 1):
                verify_page_numbers = refresh_fields and page_checks_enabled and previous_fields is not None
                phase = ("verify directory page numbers" if verify_page_numbers else
                         "refresh fields" if refresh_fields else "defer directory refresh")
                notify(f"Word: layout pass {attempt} ({phase})")
                if verify_page_numbers:
                    page_checks += 1
                    for collection in (document.TablesOfContents, document.TablesOfFigures):
                        for i in range(1, collection.Count + 1):
                            collection.Item(i).UpdatePageNumbers()
                    document.Repaginate()
                elif refresh_fields:
                    field_updates += 1
                    notify("Word: update fields in body, headers, footers and other stories")
                    update_story_fields(document)
                    notify("Word: rebuild directories and figure/table lists")
                    for collection in (document.TablesOfContents, document.TablesOfFigures):
                        for i in range(1, collection.Count + 1):
                            collection.Item(i).Update()
                    notify("Word: recalculate pagination after directory updates")
                    document.Repaginate()
                if refresh_fields or not can_scan_loaded:
                    # Persist Word's caches before inspecting or publishing them.
                    notify("Word: save and check directory caches")
                    document.Saved = False
                    document.Save()
                    updated = working.read_bytes()
                else:
                    # Only physical pages were read since opening these bytes.
                    skipped_saves += 1
                    updated = loaded
                if pagination is not None:
                    notify("Word: apply application pagination rules")
                    changed = pagination(updated, document)
                    if changed is not None:
                        applied = isinstance(changed, AppliedWordLayout)
                        change_data = changed.data if applied else changed
                        if not isinstance(change_data, bytes) or change_data == updated:
                            raise RuntimeError('pagination callback must return changed bytes, AppliedWordLayout or None')
                        layout_changes += 1
                        if layout_changes > max_layout_changes:
                            raise RuntimeError(f'Word application pagination did not converge after {max_layout_changes} changes')
                        if applied:
                            in_place_changes += 1
                            loaded = change_data
                            notify("Word: repaginate changes in the open document")
                        else:
                            layout_reopens += 1
                            document.Close(False); document = None
                            loaded = clear_refresh_requests(change_data)
                            working.write_bytes(loaded)
                            notify("Word: reopen changed layout and recalculate pagination")
                            document = word.Documents.Open(str(working), ReadOnly=False, AddToRecentFiles=False)
                        document.Repaginate()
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
                    notify("Word: application layout settled; refresh fields and verify pagination next")
                    refresh_fields = True
                    loaded = updated
                    continue
                stable_attempts += 1
                if stable_attempts > 6:
                    raise RuntimeError('Word directory page numbers did not stabilize; previous output was kept')
                indices = index_results(updated)
                if len(indices) != expected or any(not text.strip() for _, text in indices):
                    raise RuntimeError('Word did not populate every directory; previous output was kept')
                if any(re.search(r'Error!|错误!|错误！', text) for _, text in indices):
                    raise RuntimeError('Word reported a directory field error; previous output was kept')
                state = (int(document.ComputeStatistics(2)), indices)
                current_fields = stable_non_index_fields(updated) if page_checks_enabled else None
                if state == previous and (not verify_page_numbers or current_fields == previous_fields):
                    notify(f"Word: stable after {attempt} passes ({state[0]} pages)")
                    break
                if verify_page_numbers:
                    notify("Word: directory page check changed results; return to full field refresh")
                    page_checks_enabled = False
                    previous = previous_fields = None
                else:
                    notify("Word: verify layout and directories in the next pass")
                    previous = state
                    previous_fields = (current_fields if current_fields is not None and
                                       current_fields == stable_non_index_fields(loaded) else None)
                loaded = updated
            else:
                raise RuntimeError('Word directory page numbers did not stabilize; previous output was kept')
            version = str(word.Version)
            document.Close(False); document = None
            result = restore_display_style_ids(clear_refresh_requests(working.read_bytes()), display_style_ids)
            working.write_bytes(result)
            # Reopen without calling Update: acceptance checks persisted caches.
            # Enable prompts for acceptance: this open must return without any
            # suppressed update confirmation, and without an explicit refresh.
            notify("Word: reopen saved document and verify directory caches")
            word.DisplayAlerts = -1
            document = word.Documents.Open(str(working), ReadOnly=True, AddToRecentFiles=False)
            reopened = []
            for collection in (document.TablesOfContents, document.TablesOfFigures):
                for i in range(1, collection.Count + 1):
                    item = collection.Item(i).Range
                    reopened.append((int(item.Start), str(item.Text)))
            saved_text = [''.join(text.split()) for _, text in state[1]]
            actual_text = [''.join(text.split()) for _, text in sorted(reopened)]
            if actual_text != saved_text or index_results(working.read_bytes()) != state[1]:
                raise RuntimeError('Word directory results were not preserved on reopen')
            document.Close(False); document = None
            return result, {'status': 'passed', 'indices': expected, 'pages': state[0],
                            'passes': attempt, 'field_update_passes': field_updates,
                            'index_page_verification_passes': page_checks, 'layout_saves_skipped': skipped_saves,
                            'reopened_without_update': True,
                            'word_version': version, 'refresh_requests': 0,
                            'reopened_with_alerts_enabled': True,
                            'pagination': 'passed' if pagination is not None else 'not-applicable',
                            'layout_changes': layout_changes,
                            'in_place_layout_changes': in_place_changes, 'layout_reopens': layout_reopens}
    except (DiagnosticError, RuntimeError):
        raise
    except Exception as error:
        raise RuntimeError('Word directory export failed; previous output was kept: ' + str(error)) from error
