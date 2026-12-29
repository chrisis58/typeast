"""Pure DOCX option readers shared by preflight and native document creation."""
import math

from .diagnostics import DiagnosticError
from .metadata import metadata_mapping, metadata_text, plain, to_meta


def mapping(node, where, keys=None):
    return metadata_mapping(node['c'] if node.get('t') == 'MetaMap' else None, where, keys)


def text_value(node, where, *, nonempty=False):
    value = plain(node) if node and node.get('t') in ('MetaString', 'MetaInlines') else None
    return metadata_text(value, where, nonempty=nonempty)


def numeric(node, where, *, zero=False):
    try:
        value = float(text_value(node, where))
    except ValueError as exc:
        raise ValueError(f"{where} must be a {'nonnegative' if zero else 'positive'} number") from exc
    if not math.isfinite(value) or value < 0 or (value == 0 and not zero):
        raise ValueError(f"{where} must be a {'nonnegative' if zero else 'positive'} number")
    return value


def positive(node, where):
    return numeric(node, where)


def page_size(node):
    size = text_value(node, 'docx.page-size').upper()
    sizes = {'A4': (21, 29.7), 'A3': (29.7, 42), 'LETTER': (21.59, 27.94)}
    if size not in sizes:
        raise ValueError('docx.page-size must be A4, A3 or Letter')
    return sizes[size]


def compress_images(node):
    if node['t'] != 'MetaBool':
        raise ValueError('docx.compress-images must be true or false')
    return node['c']


_DOCUMENT_KEYS = frozenset({
    'styles', 'margin-cm', 'footer-distance-cm', 'page-size', 'header-distance-cm',
    'defaults', 'grid', 'compress-images', 'reference-doc', 'typography',
})


def check_keys(options, path, extra_keys):
    """Preflight knows registered keys. The Writer knows which layouts actually matched."""
    if not isinstance(options, dict):
        raise DiagnosticError('invalid_docx_option', 'docx must be a mapping', field='docx', path=path)
    unknown = options.keys() - _DOCUMENT_KEYS - set(extra_keys)
    if unknown:
        names = sorted(unknown)
        raise DiagnosticError('invalid_docx_option', f'docx: unknown option {", ".join(names)}',
                              field='docx.' + names[0], path=path,
                              hint='Check the spelling and the installed layout rules.')


def check_docx_parameters(options, path, extra_keys):
    """Read only cheap values. Do not convert style trees or open a reference document."""
    check_keys(options, path, extra_keys)
    for key, value in options.items():
        field = 'docx.' + key
        try:
            if key in ('styles', 'defaults', 'grid', 'typography'):
                metadata_mapping(value, field)
            elif key == 'page-size':
                page_size(to_meta(value))
            elif key == 'compress-images':
                compress_images(to_meta(value))
            elif key == 'margin-cm':
                positive(to_meta(value), field)
            elif key in ('header-distance-cm', 'footer-distance-cm'):
                numeric(to_meta(value), field, zero=True)
            elif key == 'reference-doc':
                text_value(to_meta(value), field)
        except ValueError as error:
            raise DiagnosticError('invalid_docx_option', str(error), path=path, field=field) from error
