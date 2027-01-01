"""Check the DOCX package at an output boundary without opening desktop Word."""
from io import BytesIO
import posixpath
from urllib.parse import unquote
from zipfile import BadZipFile, ZipFile
import zlib

from .diagnostics import DiagnosticError


_TYPES = '{http://schemas.openxmlformats.org/package/2006/content-types}'
_RELS = '{http://schemas.openxmlformats.org/package/2006/relationships}'
_OFFICE_DOCUMENT = {
    'http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument',
    'http://purl.oclc.org/ooxml/officeDocument/relationships/officeDocument',
}
_REL_TYPE = 'application/vnd.openxmlformats-package.relationships+xml'
_MAIN_TYPE = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml'
_WORD = ('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}',
         '{http://purl.oclc.org/ooxml/wordprocessingml/main}')


def _invalid(part, reason, *, path=None):
    return DiagnosticError('invalid_docx', f'Invalid DOCX {part}: {reason}', path=path, field=part,
                           hint='Return a complete Word document package, preserving its parts and relationships.')


def read_xml_part(archive, name, *, large=False):
    """Read one DOCX part with the same XML safeguards at normalization and validation."""
    from lxml import etree as ET

    parser = ET.XMLParser(resolve_entities=False, no_network=True, huge_tree=large)
    try:
        node = ET.fromstring(archive.read(name), parser)
    except KeyError as error:
        raise _invalid(name, 'missing part') from error
    except ET.XMLSyntaxError as error:
        raise _invalid(name, str(error)) from error
    if node.getroottree().docinfo.doctype:
        raise _invalid(name, 'unexpected document type declaration')
    return node


# Native charts can be added by a Write rule *after* Pandoc produced a valid
# document. Validate only referenced parts. A series may use just its cache.
_CHARTS = {
    '{http://schemas.openxmlformats.org/drawingml/2006/chart}',
    '{http://purl.oclc.org/ooxml/drawingml/chart}',
    '{http://schemas.microsoft.com/office/drawing/2014/chartex}',
}
_CHART_TYPES = {
    'application/vnd.openxmlformats-officedocument.drawingml.chart+xml',
    'application/vnd.ms-office.chartex+xml',
}
_OFFICE_RELS = ('http://schemas.openxmlformats.org/officeDocument/2006/relationships/',
                'http://purl.oclc.org/ooxml/officeDocument/relationships/')
_LINK_IDS = tuple('{' + uri.rstrip('/') + '}id' for uri in _OFFICE_RELS)
_CHART_LINKS = {uri + 'chart' for uri in _OFFICE_RELS} | {'http://schemas.microsoft.com/office/2014/relationships/chartEx'}
_DATA_LINKS = {uri + kind for uri in _OFFICE_RELS for kind in ('package', 'oleObject')}
_STORIES = {'header', 'footer', 'footnotes', 'endnotes', 'comments'}


def _chart_targets(archive, parts, owner, root, kind):
    """Resolve the used chart or data relationships strictly inside the ZIP."""
    refs = list(root.iter(*(ns + kind for ns in _CHARTS)))
    if not refs:
        return set()
    folder, filename = posixpath.split(owner)
    part = posixpath.join(folder, '_rels', filename + '.rels')
    links = read_xml_part(archive, part)
    if links.tag != _RELS + 'Relationships':
        raise _invalid(part, 'expected a relationships part')
    by_id = {}
    for link in links.findall(_RELS + 'Relationship'):
        by_id.setdefault(link.get('Id'), []).append(link)
    result = set()
    for ref in refs:
        rid = ref.get(_LINK_IDS[0]) or ref.get(_LINK_IDS[1])
        if not rid:
            raise _invalid(owner, f'{kind} is missing its relationship ID')
        if len(by_id.get(rid, ())) != 1:
            raise _invalid(part, f'expected one {kind} relationship for {rid!r}')
        link, = by_id[rid]
        target = link.get('Target', '')
        mode = link.get('TargetMode', 'Internal')
        if mode == 'External' and kind == 'externalData' and target:
            continue  # Never follow external links or inspect workbook contents.
        expected = _CHART_LINKS if kind == 'chart' else _DATA_LINKS
        if mode != 'Internal' or not target or link.get('Type') not in expected:
            raise _invalid(part, f'invalid {kind} relationship for {rid!r}')
        # Relationship targets are relative to the owner, not the .rels file.
        # OPC names may contain literal escapes. Match the ZIP name first.
        path = target.partition('#')[0]
        name = posixpath.normpath(path[1:] if path.startswith('/') else posixpath.join(folder, path))
        if name not in parts:
            name = unquote(name)
        if name not in parts or name.startswith(('/', '../')) or '\\' in name:
            raise _invalid(part, f'missing {kind} target {target!r} for {rid!r}')
        result.add(name)
    return result


def _validate_charts(archive, parts, document, types):
    names = _chart_targets(archive, parts, 'word/document.xml', document, 'chart')
    overrides = {item.get('PartName', '').lstrip('/'): item.get('ContentType', '')
                 for item in types.findall(_TYPES + 'Override')}
    # The chart's manifest entry may itself be missing, including when only
    # a header refers to it. Resolve the references from their owners first.
    for name, mime in overrides.items():
        if (mime.startswith('application/vnd.openxmlformats-officedocument.wordprocessingml.')
                and mime.rsplit('.', 1)[-1].removesuffix('+xml') in _STORIES and name in parts):
            story = read_xml_part(archive, name, large=True)
            names.update(_chart_targets(archive, parts, name, story, 'chart'))
    defaults = {item.get('Extension', '').lower(): item.get('ContentType') for item in types.findall(_TYPES + 'Default')}

    def content_type(name):
        extension = posixpath.splitext(name)[1].lstrip('.').lower()
        return overrides.get(name, defaults.get(extension))

    for name in sorted(names):
        if content_type(name) not in _CHART_TYPES:
            raise _invalid('[Content_Types].xml', f'expected a chart content type for /{name}')
        chart = read_xml_part(archive, name, large=True)
        if not any(chart.tag == ns + 'chartSpace' for ns in _CHARTS):
            raise _invalid(name, 'expected a chartSpace document')
        for target in sorted(_chart_targets(archive, parts, name, chart, 'externalData')):
            # The package reader needs a declared type even for opaque data.
            if not (content_type(target) or '').strip():
                raise _invalid('[Content_Types].xml', f'missing content type for chart data /{target}')


def validate_docx(data, *, path=None):
    """Check ZIP integrity, the Word body and native chart references."""
    try:
        if not isinstance(data, bytes):
            raise _invalid('data', 'expected DOCX bytes')
        with ZipFile(BytesIO(data)) as archive:
            names = archive.namelist()
            parts = set(names)
            if len(names) != len(parts):
                raise _invalid('data', 'duplicate ZIP entries')
            damaged = archive.testzip()
            if damaged is not None:
                raise _invalid(damaged, 'ZIP integrity check failed')

            types = read_xml_part(archive, '[Content_Types].xml')
            main = [item.get('ContentType') for item in types.findall(_TYPES + 'Override')
                    if item.get('PartName') == '/word/document.xml']
            if types.tag != _TYPES + 'Types' or main != [_MAIN_TYPE]:
                raise _invalid('[Content_Types].xml', 'expected a Word document content type for /word/document.xml')
            rel_types = [item.get('ContentType') for item in types.findall(_TYPES + 'Override')
                         if item.get('PartName') == '/_rels/.rels']
            if not rel_types:
                rel_types = [item.get('ContentType') for item in types.findall(_TYPES + 'Default')
                             if item.get('Extension', '').lower() == 'rels']
            if rel_types != [_REL_TYPE]:
                raise _invalid('[Content_Types].xml', 'expected a relationships content type for /_rels/.rels')

            rels = read_xml_part(archive, '_rels/.rels')
            links = [item for item in rels.findall(_RELS + 'Relationship') if item.get('Type') in _OFFICE_DOCUMENT]
            if (rels.tag != _RELS + 'Relationships' or len(links) != 1 or not links[0].get('Id')
                    or links[0].get('TargetMode', 'Internal') != 'Internal'
                    or links[0].get('Target') not in ('word/document.xml', '/word/document.xml')):
                raise _invalid('_rels/.rels', 'expected one internal officeDocument relationship to word/document.xml')

            document = read_xml_part(archive, 'word/document.xml')
            if not any(document.tag == ns + 'document' and len(document.findall(ns + 'body')) == 1 for ns in _WORD):
                raise _invalid('word/document.xml', 'expected a Word document with a body')
            _validate_charts(archive, parts, document, types)
    except DiagnosticError as error:
        if path is not None:
            error.at(path)
        raise
    except (BadZipFile, EOFError, OSError, RuntimeError, ValueError, zlib.error) as error:
        raise _invalid('data', str(error), path=path) from error
    return data
