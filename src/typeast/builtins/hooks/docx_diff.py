"""Content review of rendered DOCX files, independent of application rules.

Compare visible body paragraphs (including table cells) and annotate the target.
Formatting, page layout, headers, footnotes and field instructions are not diffed.
"""
from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime, timezone
from difflib import SequenceMatcher
from hashlib import sha256
from io import BytesIO
import posixpath
import re
from typing import Literal
from zipfile import ZipFile, ZIP_DEFLATED

from lxml import etree as ET

W = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'
M = 'http://schemas.openxmlformats.org/officeDocument/2006/math'
R = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
REL = 'http://schemas.openxmlformats.org/package/2006/relationships'
CT = 'http://schemas.openxmlformats.org/package/2006/content-types'
NS = {'w': W, 'm': M, 'r': R}


def w(name):
    return '{' + W + '}' + name


def xml(node):
    return ET.tostring(node, xml_declaration=True, encoding='UTF-8', standalone=True)


@dataclass
class Unit:
    key: str
    text: str
    node: object
    offset: int = 0


class Package:
    def __init__(self, data):
        with ZipFile(BytesIO(data)) as archive:
            self.files = {name: archive.read(name) for name in archive.namelist()}
        self.document = ET.fromstring(self.files['word/document.xml'])
        relationships = self.files.get('word/_rels/document.xml.rels')
        self.rels = ET.fromstring(relationships) if relationships is not None else ET.Element(
            '{' + REL + '}Relationships', nsmap={None: REL})
        self.targets = {item.get('Id'): item for item in self.rels}

    def object_unit(self, node):
        if node.tag in {'{' + M + '}oMath', '{' + M + '}oMathPara'}:
            # Exclude Word-generated IDs and run font formatting from equation identity.
            clone = deepcopy(node)
            for child in list(clone.iter()):
                if child.tag in {w('rPr'), '{' + M + '}rPr'}:
                    child.getparent().remove(child)
            key = ET.tostring(clone, method='c14n')
            label = '[公式：' + ''.join(node.itertext()) + ']'
        else:
            blobs = []
            for child in node.iter():
                for attr in ('{' + R + '}embed', '{' + R + '}link', '{' + R + '}id'):
                    relation = self.targets.get(child.get(attr))
                    if relation is not None:
                        target = relation.get('Target', '')
                        if relation.get('TargetMode') == 'External':
                            blobs.append(target.encode())
                        else:
                            name = posixpath.normpath(posixpath.join('word', target))
                            blobs.append(self.files.get(name, target.encode()))
                if ET.QName(child).localname == 'extent':
                    blobs.append(str(sorted(child.attrib.items())).encode())
            # Also compare visible text in legacy drawings/textboxes.
            blobs.append(''.join(node.itertext()).encode())
            key = b'|'.join(blobs)
            label = '[图片或绘图]'
        return Unit('object:' + sha256(key).hexdigest(), label, node)

    def units(self, paragraph):
        result = []

        def visit(node):
            if node.tag in {w('drawing'), w('pict'), '{' + M + '}oMath', '{' + M + '}oMathPara'}:
                result.append(self.object_unit(node))
            elif node.tag == w('t'):
                result.extend(Unit(char, char, node, i) for i, char in enumerate(node.text or ''))
            elif node.tag in {w('tab'), w('br'), w('cr')}:
                char = '\t' if node.tag == w('tab') else '\n'
                result.append(Unit(char, char, node))
            elif node.tag not in {w('pPr'), w('rPr'), w('instrText'), w('del'), w('commentReference')}:
                for child in node:
                    visit(child)
        visit(paragraph)
        return result

    def paragraphs(self):
        # Descendant table cells and content controls participate in body order.
        # Textboxes are atomic drawings, not duplicate paragraphs.
        return [(p, self.units(p)) for p in self.document.findall('.//' + w('p'))
                if not any(a.tag in {w('drawing'), w('pict')} for a in p.iterancestors())]


def highlight_run(run):
    props = run.find(w('rPr'))
    if props is None:
        props = ET.Element(w('rPr'))
        run.insert(0, props)
    existing = props.find(w('highlight'))
    if existing is None:
        existing = ET.SubElement(props, w('highlight'))
    existing.set(w('val'), 'yellow')


def highlight(units):
    selected, atoms = {}, []
    for unit in units:
        if unit.node.tag == w('t'):
            selected.setdefault(unit.node, set()).add(unit.offset)
        else:
            atoms.append(unit.node)
    # Split only affected runs, keeping their original parent (e.g. hyperlink),
    # attributes, font properties, field delimiters and other children in order.
    atom_runs = [next((a for a in node.iterancestors() if a.tag == w('r')), None) for node in atoms]
    runs = dict.fromkeys([*(node.getparent() for node in selected), *(r for r in atom_runs if r is not None)])
    for run in runs:
        if run.tag != w('r'):
            continue
        parent, index = run.getparent(), run.getparent().index(run)
        props = run.find(w('rPr'))
        replacements = []
        for child in run:
            if child.tag == w('rPr'):
                continue
            chunks = [(child, any(child is atom or child in atom.iterancestors() for atom in atoms))]
            if child in selected:
                text = child.text or ''
                flags = [i in selected[child] for i in range(len(text))]
                chunks = []
                start = 0
                for end in range(1, len(text) + 1):
                    if end == len(text) or flags[end] != flags[start]:
                        piece = deepcopy(child)
                        piece.text = text[start:end]
                        piece.set('{http://www.w3.org/XML/1998/namespace}space', 'preserve')
                        chunks.append((piece, flags[start]))
                        start = end
            for child_piece, marked in chunks:
                replacement = ET.Element(run.tag, dict(run.attrib))
                if props is not None:
                    replacement.append(deepcopy(props))
                replacement.append(deepcopy(child_piece))
                if marked:
                    highlight_run(replacement)
                replacements.append(replacement)
        parent.remove(run)
        for offset, replacement in enumerate(replacements):
            parent.insert(index + offset, replacement)
    for node in atoms:
        # Formula highlighting depends on the viewer; an accompanying comment
        # provides an explicit change indication even if math ignores highlight.
        for run in node.iter('{' + M + '}r'):
            highlight_run(run)


def align(old, new):
    """Exact paragraph anchors first; fuzzy alignment only within changed spans."""
    a = [tuple(u.key for u in units) for _, units in old]
    b = [tuple(u.key for u in units) for _, units in new]
    for tag, i, j, k, l in SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag == 'equal':
            continue
        if tag != 'replace':
            yield tag, i, j, k, l
            continue
        # Weighted ordered matching prevents an inserted paragraph from shifting
        # all following paragraph pairs. Large rewrites degrade to delete/add.
        if (j - i) * (l - k) > 10000:
            yield 'delete', i, j, k, k
            yield 'insert', j, j, k, l
            continue
        scores = [[0.0] * (l - k + 1) for _ in range(j - i + 1)]
        choices = {}
        for x in range(j - i - 1, -1, -1):
            for y in range(l - k - 1, -1, -1):
                similarity = SequenceMatcher(None, a[i + x], b[k + y], autojunk=False).ratio()
                options = [(scores[x + 1][y], 'delete'), (scores[x][y + 1], 'insert')]
                if similarity >= .5:
                    options.append((similarity + scores[x + 1][y + 1], 'replace'))
                scores[x][y], choices[x, y] = max(options, key=lambda item: item[0])
        x = y = 0
        while x < j - i or y < l - k:
            action = 'insert' if x == j - i else 'delete' if y == l - k else choices[x, y]
            nx, ny = x + (action != 'insert'), y + (action != 'delete')
            yield action, i + x, i + nx, k + y, k + ny
            x, y = nx, ny


class Comments:
    def __init__(self, package):
        self.package = package
        relation = next((r for r in package.rels if r.get('Type') == R + '/comments'), None)
        self.path = posixpath.normpath(posixpath.join('word', relation.get('Target'))) if relation is not None else 'word/comments.xml'
        self.root = ET.fromstring(package.files[self.path]) if self.path in package.files else ET.Element(w('comments'), nsmap={'w': W})
        ids = [int(c.get(w('id'))) for c in self.root]
        self.next_id = max(ids, default=-1) + 1
        self.count = 0

    def add(self, paragraph, text):
        identifier = str(self.next_id)
        self.next_id += 1
        self.count += 1
        comment = ET.SubElement(self.root, w('comment'), {
            w('id'): identifier, w('author'): 'typeast', w('initials'): 'TA',
            w('date'): datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')})
        for line in text.split('\n'):
            p = ET.SubElement(comment, w('p'))
            r = ET.SubElement(p, w('r'))
            ET.SubElement(r, w('t'), {'{http://www.w3.org/XML/1998/namespace}space': 'preserve'}).text = line
        # Point anchor at paragraph end: never wrap a table boundary or corrupt
        # nested hyperlink/field ranges. Also works for an empty target document.
        for tag in ('commentRangeStart', 'commentRangeEnd'):
            ET.SubElement(paragraph, w(tag), {w('id'): identifier})
        run = ET.SubElement(paragraph, w('r'))
        props = ET.SubElement(run, w('rPr'))
        ET.SubElement(props, w('rStyle'), {w('val'): 'CommentReference'})
        ET.SubElement(run, w('commentReference'), {w('id'): identifier})

    def save(self):
        if not self.count:
            return
        package = self.package
        package.files[self.path] = xml(self.root)
        if not any(r.get('Type') == R + '/comments' for r in package.rels):
            ids = {r.get('Id') for r in package.rels}
            number = 1
            while 'rIdReview' + str(number) in ids:
                number += 1
            ET.SubElement(package.rels, '{' + REL + '}Relationship', {
                'Id': 'rIdReview' + str(number), 'Type': R + '/comments', 'Target': 'comments.xml'})
        package.files['word/_rels/document.xml.rels'] = xml(package.rels)
        types = ET.fromstring(package.files['[Content_Types].xml'])
        if not any(c.get('PartName') == '/' + self.path for c in types):
            ET.SubElement(types, '{' + CT + '}Override', {'PartName': '/' + self.path,
                'ContentType': 'application/vnd.openxmlformats-officedocument.wordprocessingml.comments+xml'})
        package.files['[Content_Types].xml'] = xml(types)


def strike_runs(units):
    """Static deleted text only: never revive old fields, links or resource IDs."""
    groups = []
    for unit in units:
        original = next((a for a in unit.node.iterancestors() if a.tag == w('r')), None)
        if groups and groups[-1][0] is original:
            groups[-1][1] += unit.text
        else:
            groups.append([original, unit.text])
    result = []
    for original, text in groups:
        run = ET.Element(w('r'))
        old_props = original.find(w('rPr')) if original is not None else None
        props = deepcopy(old_props) if old_props is not None else ET.Element(w('rPr'))
        # Historical character-style IDs may not exist in the target document.
        for child in list(props):
            if child.tag in {w(n) for n in ('rStyle', 'color', 'highlight', 'shd', 'strike',
                                            'dstrike', 'vanish', 'webHidden')}:
                props.remove(child)
        ET.SubElement(props, w('strike'), {w('val'): '1'})
        ET.SubElement(props, w('color'), {w('val'): 'C00000'})
        run.append(props)
        for value in re.split(r'(\t|\n)', text):
            if value in {'\t', '\n'}:
                ET.SubElement(run, w('tab' if value == '\t' else 'br'))
            elif value:
                ET.SubElement(run, w('t'), {'{http://www.w3.org/XML/1998/namespace}space': 'preserve'}).text = value
        result.append(run)
    return result


def field_anchor(paragraph, target):
    """Keep review text outside live field results that Word will overwrite."""
    stack = []
    for event, node in ET.iterwalk(paragraph, events=('start', 'end')):
        if node is target and event == 'start':
            return stack[0] if stack else None
        if node.tag == w('fldSimple'):
            if event == 'start':
                stack.append(node)
            elif stack:
                stack.pop()
        elif node.tag == w('fldChar') and event == 'start':
            kind = node.get(w('fldCharType'))
            if kind == 'begin':
                stack.append(node.getparent())
            elif kind == 'end' and stack:
                stack.pop()
    return None


def insert_strike(paragraph, current, position, removed, field_references):
    runs = strike_runs(removed)
    if position == len(current):
        paragraph.extend(runs)
        return
    unit = current[position]
    field = field_anchor(paragraph, unit.node)
    reference = field_references.get(field, field) if field is not None else None
    if reference is None and unit.node.tag == w('t') and unit.node.getparent().tag == w('r'):
        text_node, run = unit.node, unit.node.getparent()
        # Process boundaries from right to left. Keep the original prefix node
        # alive so earlier character offsets still point to the correct place.
        right = ET.Element(w('r'), dict(run.attrib))
        props = run.find(w('rPr'))
        if props is not None:
            right.append(deepcopy(props))
        suffix = deepcopy(text_node)
        suffix.text = (text_node.text or '')[unit.offset:]
        suffix.set('{http://www.w3.org/XML/1998/namespace}space', 'preserve')
        right.append(suffix)
        following = list(run)[list(run).index(text_node) + 1:]
        for child in following:
            run.remove(child)
            right.append(child)
        text_node.text = (text_node.text or '')[:unit.offset]
        text_node.set('{http://www.w3.org/XML/1998/namespace}space', 'preserve')
        run.addnext(right)
        reference = right
    elif reference is None:
        reference = unit.node
        while reference.getparent() is not paragraph and reference.tag not in {w('r'), w('hyperlink')}:
            reference = reference.getparent()
    for run in runs:
        reference.addprevious(run)
    if field is not None and runs:
        field_references[field] = runs[0]


def deleted_paragraph(document, new, index, original, units):
    """Show removed blocks as inert paragraphs, never restore headings/fields."""
    paragraph = ET.Element(w('p'))
    original_props = original.find(w('pPr'))
    props = deepcopy(original_props) if original_props is not None else ET.Element(w('pPr'))
    for child in list(props):
        if child.tag in {w(n) for n in ('pStyle', 'numPr', 'sectPr', 'outlineLvl', 'pageBreakBefore',
                                        'keepNext', 'pBdr', 'rPr')}:
            props.remove(child)
    props.insert(0, ET.Element(w('pStyle'), {w('val'): 'Normal'}))
    ET.SubElement(props, w('outlineLvl'), {w('val'): '9'})
    paragraph.append(props)
    paragraph.extend(strike_runs(units))
    body = document.find(w('body'))
    if index >= len(new):
        section = body.find(w('sectPr'))
        body.insert(list(body).index(section) if section is not None else len(body), paragraph)
    else:
        reference = new[index][0]
        # A removed body paragraph before a table belongs before the table,
        # whereas cell text can remain next to the target cell's paragraph.
        if original.getparent().tag != w('tc'):
            while reference.getparent() is not body:
                reference = reference.getparent()
        reference.addprevious(paragraph)
    return paragraph


def compare_docx(baseline: bytes, target: bytes, *, base_label: str = 'baseline',
                 deletions: Literal['comments', 'strike'] = 'comments') -> tuple[bytes, dict[str, int]]:
    """Return (annotated target bytes, counts). Neither input is mutated."""
    if deletions not in {'comments', 'strike'}:
        raise ValueError('deletions must be comments or strike')
    before, after = Package(baseline), Package(target)
    old, new = before.paragraphs(), after.paragraphs()
    comments = Comments(after)
    counts = {'highlighted_characters': 0, 'highlighted_objects': 0, 'deleted_characters': 0,
              'comments': 0, 'changed_paragraphs': 0}
    marked: dict[object, list[Unit]] = {}
    notes: dict[object, list[str]] = {}
    inline_deletions: dict[object, list[tuple[int, list[Unit]]]] = {}
    block_deletions: list[tuple[int, object, list[Unit]]] = []

    def anchor(index):
        if new:
            return new[min(index, len(new) - 1)][0]
        body = after.document.find(w('body'))
        paragraph = ET.Element(w('p'))
        body.insert(0, paragraph)
        new.append((paragraph, []))
        return paragraph

    def change(paragraph, removed, added):
        marked.setdefault(paragraph, []).extend(added)
        counts['highlighted_characters'] += sum(len(u.text) for u in added if not u.key.startswith('object:'))
        counts['highlighted_objects'] += sum(u.key.startswith('object:') for u in added)
        counts['deleted_characters'] += sum(len(u.text) for u in removed if not u.key.startswith('object:'))
        if removed and deletions == 'comments':
            notes.setdefault(paragraph, []).append('删除的内容：\n' + ''.join(u.text for u in removed))
        if any(u.key.startswith('object:') for u in added):
            notes.setdefault(paragraph, []).append('新增或修改的对象：' + ''.join(u.text for u in added if u.key.startswith('object:')))

    for tag, i, j, k, l in align(old, new):
        if tag == 'delete':
            for original, units in old[i:j]:
                if units:
                    change(anchor(k), units, [])
                    if deletions == 'strike':
                        block_deletions.append((k, original, units))
        elif tag == 'insert':
            for paragraph, units in new[k:l]:
                if units:
                    change(paragraph, [], units)
        else:
            removed, added = old[i][1], new[k][1]
            for action, a, b, c, d in SequenceMatcher(None, [u.key for u in removed],
                                                      [u.key for u in added], autojunk=False).get_opcodes():
                if action != 'equal':
                    change(new[k][0], removed[a:b], added[c:d])
                    if deletions == 'strike' and a != b:
                        inline_deletions.setdefault(new[k][0], []).append((c, removed[a:b]))
    for paragraph, units in marked.items():
        highlight(units)
    for paragraph, edits in inline_deletions.items():
        current = after.units(paragraph)
        field_references: dict[object, object] = {}
        for position, removed in sorted(edits, key=lambda item: item[0], reverse=True):
            insert_strike(paragraph, current, position, removed, field_references)
    for index, original, units in block_deletions:
        deleted_paragraph(after.document, new, index, original, units)
    for paragraph, messages in notes.items():
        comments.add(paragraph, '相对 ' + base_label + ' 的改动\n\n' + '\n\n'.join(messages))
    counts['changed_paragraphs'] = len(marked)
    counts['comments'] = comments.count
    if not marked:
        return target, counts
    comments.save()
    after.files['word/document.xml'] = xml(after.document)
    output = BytesIO()
    with ZipFile(output, 'w', ZIP_DEFLATED) as archive:
        for name, data in after.files.items():
            archive.writestr(name, data)
    return output.getvalue(), counts
