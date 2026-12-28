"""Normalize embedded pictures in Pandoc's DOCX parts before applying layouts."""
from copy import deepcopy
from io import BytesIO
from struct import error as StructError
from urllib.parse import unquote

from docx.oxml.ns import qn
from lxml import etree

from .diagnostics import DiagnosticError


_FOOTNOTES = 'word/footnotes.xml'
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
                raise _invalid(part, f'duplicate image relationship {rid!r}')
            selected[rid] = rel
    return root, selected


def _source_label(target):
    if not target:
        return ''
    if target[:5].lower() == 'data:':
        return 'embedded data URI'
    label = unquote(target.partition('?')[0].partition('#')[0])
    if '://' in label:
        label = label.rsplit('/', 1)[-1]
    return label[-180:]


_RASTER = {'png', 'jpg', 'jpeg', 'gif', 'bmp', 'tif', 'tiff', 'webp'}
_FORMATS = ('PNG', 'JPEG', 'GIF', 'BMP', 'TIFF', 'WEBP')


def _image_problem(data, name, mime):
    """Return a display warning without altering bytes or deciding whether to publish."""
    if not data:
        return 'empty image'
    suffix = name.rsplit('.', 1)[-1].lower()
    if mime == 'image/svg+xml' or suffix == 'svg':
        try:
            root = etree.fromstring(data, etree.XMLParser(resolve_entities=False, no_network=True))
        except etree.XMLSyntaxError:
            return 'malformed SVG XML'
        if root.tag not in ('svg', '{http://www.w3.org/2000/svg}svg'):
            return 'expected an SVG root element'
    elif suffix in _RASTER or mime.removeprefix('image/') in _RASTER:
        from PIL import Image, ImageSequence

        # Like Word, recognize a JPEG saved under a .png name. Only try the
        # supported raster decoders, leaving other formats to the reader.
        try:
            with Image.open(BytesIO(data), formats=_FORMATS) as image:
                if image.format == 'PNG':
                    image.verify()  # Checks chunk CRCs and consumes the stream.
                else:
                    for frame in ImageSequence.Iterator(image):
                        frame.load()
                    return None
            with Image.open(BytesIO(data), formats=('PNG',)) as image:
                image.load()
        except Image.UnidentifiedImageError:
            return 'unrecognized raster image'
        except (OSError, ValueError, SyntaxError, EOFError, ArithmeticError, LookupError, StructError,
                Image.DecompressionBombError):
            return 'raster image could not be fully decoded'
    return None


def _image_types(archive):
    types = _xml(archive, '[Content_Types].xml')
    overrides = {item.get('PartName'): item.get('ContentType') for item in types.findall(_TYPES + 'Override')}
    defaults = {item.get('Extension', '').lower(): item.get('ContentType')
                for item in types.findall(_TYPES + 'Default')}
    return overrides, defaults


def _check_relationships(archive, names, story, refs, types, checked, updates):
    # IDs belong to the referring part. Only footnotes may borrow a missing binding.
    rels = 'word/_rels/' + story.split('/')[-1] + '.rels'
    if any(not rid or rid != rid.strip() for rid in refs):
        raise _invalid(story, 'empty or malformed image relationship ID')
    if rels in names:
        root, local = _relationships(archive, rels, refs)
    else:
        root = etree.Element(f'{{{_RELS}}}Relationships', nsmap={None: _RELS})
        local = {}

    missing = refs.keys() - local.keys()
    candidates = {}
    if story == _FOOTNOTES and missing and _MAIN_RELS in names:
        _, candidates = _relationships(archive, _MAIN_RELS, missing)

    overrides, defaults = types
    for rid, source in refs.items():
        part = rels if rid in local else _MAIN_RELS
        rel = local.get(rid, candidates.get(rid))
        if rel is None:
            raise _invalid(rels, f'no image relationship for {rid!r}')
        if rel.get('Type') != _IMAGE or rel.get('TargetMode', 'Internal') != 'Internal':
            raise _invalid(part, f'expected an internal image relationship for {rid!r}')
        # Resolve only package media, never paths on the host or external URLs.
        target = rel.get('Target', '')
        name = target[1:] if target.startswith('/') else 'word/' + target
        segments = [unquote(segment) for segment in name.split('/')]
        if (not name.startswith('word/media/')
                or any(s in ('', '.', '..') or any(c in s for c in '/\\:?#') for s in segments)):
            raise _invalid(part, f'unsafe image target for {rid!r}')
        if name not in names:
            raise _invalid(part, f'missing media part for {rid!r}')
        if name not in checked:
            mime = overrides.get('/' + name, defaults.get(name.rsplit('.', 1)[-1].lower()))
            if not mime or not mime.startswith('image/'):
                raise _invalid('[Content_Types].xml', f'expected an image content type for {rid!r}')
            problem = _image_problem(archive.read(name), name, mime)
            if problem:
                label = _source_label(source)
                location = f'{name} ({rid})' + (f' from {label}' if label else '')
                problem = f'{location} may not display correctly: {problem}.'
            checked[name] = problem
        if rid in missing:
            root.append(deepcopy(rel))
    if missing:
        updates[rels] = root


def _remove_source_descriptions(root, sources, refs):
    changed = False
    for picture in root.iter(qn('pic:pic')):
        props = picture.find(qn('pic:nvPicPr') + '/' + qn('pic:cNvPr'))
        if props is None or props.get('descr') not in sources:
            continue
        ids = [blip.get(_EMBED) for blip in picture.iter(*_BLIPS) if blip.get(_EMBED)]
        if ids:
            for rid in ids:
                refs[rid] = props.get('descr')
            del props.attrib['descr']
            changed = True
    return changed


def picture_updates(archive, sources):
    """Check each referenced media part once and collect nonfatal display warnings."""
    large = any(len(src) >= 10_000_000 for src in sources)
    names = set(archive.namelist())
    if len(names) != len(archive.infolist()):
        raise _invalid('data', 'duplicate ZIP entries')
    updates = {}
    checked = {}
    types = None
    stories = ('word/document.xml', _FOOTNOTES, 'word/endnotes.xml', 'word/comments.xml')
    headers = sorted(n for n in names if n.startswith(('word/header', 'word/footer')) and n.endswith('.xml'))
    for part in (*stories, *headers):
        if part not in names:
            continue
        root = _xml(archive, part, large=large)
        refs = dict.fromkeys(node.get(_EMBED) for node in root.iter(*_BLIPS) if _EMBED in node.attrib)
        if not refs:
            continue
        if sources and part in stories and _remove_source_descriptions(root, sources, refs):
            updates[part] = root
        if types is None:
            types = _image_types(archive)
        _check_relationships(archive, names, part, refs, types, checked, updates)
    changes = {name: etree.tostring(root, encoding='UTF-8', xml_declaration=True, standalone=True)
               for name, root in updates.items()}
    return changes, {name: message for name, message in checked.items() if message}
