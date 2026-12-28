"""Normalize embedded pictures in Pandoc's DOCX parts before applying layouts."""
from copy import deepcopy
from urllib.parse import unquote

from docx.oxml.ns import qn
from lxml import etree

from .diagnostics import DiagnosticError


_FOOTNOTES = 'word/footnotes.xml'
_NOTE_RELS = 'word/_rels/footnotes.xml.rels'
_MAIN_RELS = 'word/_rels/document.xml.rels'
_RELS = 'http://schemas.openxmlformats.org/package/2006/relationships'
_TYPES = '{http://schemas.openxmlformats.org/package/2006/content-types}'
_IMAGE = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships/image'
_BLIPS = (qn('a:blip'), '{http://schemas.microsoft.com/office/drawing/2016/SVG/main}svgBlip')
_EMBED = qn('r:embed')


def _invalid(part, reason):
    return DiagnosticError('invalid_docx', f'Invalid DOCX {part}: {reason}', field=part,
                           hint='Check the embedded picture ID, its internal image relationship and the media part.')


def _xml(archive, part, *, large=False):
    parser = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=large)
    try:
        root = etree.fromstring(archive.read(part), parser)
    except KeyError as exc:
        raise _invalid(part, 'missing part') from exc
    except etree.XMLSyntaxError as exc:
        raise _invalid(part, str(exc)) from exc
    if root.getroottree().docinfo.doctype:
        raise _invalid(part, 'unexpected document type declaration')
    return root


def _relationships(archive, part, ids):
    root = _xml(archive, part)
    if root.tag != f'{{{_RELS}}}Relationships':
        raise _invalid(part, 'expected a relationships part')
    selected = {}
    for rel in root.findall(f'{{{_RELS}}}Relationship'):
        rid = rel.get('Id')
        if rid in ids:
            if rid in selected:
                raise _invalid(part, f'duplicate footnote image relationship {rid!r}')
            selected[rid] = rel
    return root, selected


def _footnote_relationships(archive, names, footnotes):
    # IDs belong to the referring part. A valid local binding always wins.
    ids = dict.fromkeys(node.get(_EMBED) for node in footnotes.iter(*_BLIPS) if _EMBED in node.attrib)
    if not ids:
        return None
    if any(not rid or rid != rid.strip() for rid in ids):
        raise _invalid(_FOOTNOTES, 'empty or malformed image relationship ID')
    if _NOTE_RELS in names:
        root, local = _relationships(archive, _NOTE_RELS, ids)
    else:
        root = etree.Element(f'{{{_RELS}}}Relationships', nsmap={None: _RELS})
        local = {}

    missing = ids.keys() - local.keys()
    candidates = {}
    if missing and _MAIN_RELS in names:
        _, candidates = _relationships(archive, _MAIN_RELS, missing)

    types = _xml(archive, '[Content_Types].xml')
    overrides = {item.get('PartName'): item.get('ContentType') for item in types.findall(_TYPES + 'Override')}
    defaults = {item.get('Extension', '').lower(): item.get('ContentType')
                for item in types.findall(_TYPES + 'Default')}
    for rid in ids:
        part = _NOTE_RELS if rid in local else _MAIN_RELS
        rel = local.get(rid, candidates.get(rid))
        if rel is None:
            raise _invalid(_NOTE_RELS, f'no image relationship for {rid!r} in footnotes or document')
        if rel.get('Type') != _IMAGE or rel.get('TargetMode', 'Internal') != 'Internal':
            raise _invalid(part, f'expected an internal image relationship for {rid!r}')
        # Both referring parts live under word/. Only accept package media,
        # never resolve the target against the host filesystem or a URL.
        target = rel.get('Target', '')
        name = target[1:] if target.startswith('/') else 'word/' + target
        segments = [unquote(segment) for segment in name.split('/')]
        if (not name.startswith('word/media/')
                or any(s in ('', '.', '..') or any(c in s for c in '/\\:?#') for s in segments)):
            raise _invalid(part, f'unsafe image target for {rid!r}')
        if name not in names:
            raise _invalid(part, f'missing media part for {rid!r}')
        mime = overrides.get('/' + name, defaults.get(name.rsplit('.', 1)[-1].lower()))
        if not mime or not mime.startswith('image/'):
            raise _invalid('[Content_Types].xml', f'expected an image content type for {rid!r}')
        if rid in missing:
            root.append(deepcopy(rel))
    return root if missing else None


def _remove_source_descriptions(root, sources):
    changed = False
    for picture in root.iter(qn('pic:pic')):
        props = picture.find(qn('pic:nvPicPr') + '/' + qn('pic:cNvPr'))
        if props is None or props.get('descr') not in sources:
            continue
        if any(blip.get(_EMBED) for blip in picture.iter(*_BLIPS)):
            del props.attrib['descr']
            changed = True
    return changed


def picture_updates(archive, sources):
    """Return only changed or missing parts, preserving author alt text and media."""
    # Rasterized data URIs can exceed libxml2's default attribute size limit.
    large = any(len(src) >= 10_000_000 for src in sources)
    names = set(archive.namelist())
    if len(names) != len(archive.infolist()):
        raise _invalid('data', 'duplicate ZIP entries')
    updates = {}
    for part in (_FOOTNOTES, 'word/document.xml', 'word/endnotes.xml', 'word/comments.xml'):
        if part not in names or (not sources and part != _FOOTNOTES):
            continue
        root = _xml(archive, part, large=large)
        if part == _FOOTNOTES:
            rels = _footnote_relationships(archive, names, root)
            if rels is not None:
                updates[_NOTE_RELS] = rels
        if sources and _remove_source_descriptions(root, sources):
            updates[part] = root
    return {name: etree.tostring(root, encoding='UTF-8', xml_declaration=True, standalone=True)
            for name, root in updates.items()}
