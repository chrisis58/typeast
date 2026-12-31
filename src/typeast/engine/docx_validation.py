"""Check the DOCX package at an output boundary without opening desktop Word."""
from io import BytesIO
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


def validate_docx(data, *, path=None):
    """Check ZIP integrity, the package entry point and the Word document body."""
    try:
        if not isinstance(data, bytes):
            raise _invalid('data', 'expected DOCX bytes')
        with ZipFile(BytesIO(data)) as archive:
            names = archive.namelist()
            if len(names) != len(set(names)):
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
    except DiagnosticError as error:
        if path is not None:
            error.at(path)
        raise
    except (BadZipFile, EOFError, OSError, RuntimeError, ValueError, zlib.error) as error:
        raise _invalid('data', str(error), path=path) from error
    return data
