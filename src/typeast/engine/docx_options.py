"""Pure DOCX option readers shared by preflight and native document creation."""
import math

from .diagnostics import DiagnosticError
from .metadata import metadata_bool, metadata_list, metadata_mapping, metadata_text, plain, to_meta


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


def paper_margins(node, *, path=None):
    """Return the four Word edges and an optional facing-pages setting."""
    field = 'docx.margin-cm'
    try:
        if node.get('t') != 'MetaMap':
            value = positive(node, field)
            return (value, value, value, value), None
        edges = node['c']
        if set(edges) == {'top', 'bottom', 'left', 'right'}:
            sides, mirror = ('left', 'right'), False
        elif set(edges) == {'top', 'bottom', 'inside', 'outside'}:
            sides, mirror = ('inside', 'outside'), True
        else:
            raise ValueError('docx.margin-cm requires top, bottom and either left/right or inside/outside')
        margins = []
        for name in ('top', 'bottom', *sides):
            field = 'docx.margin-cm.' + name
            margins.append(positive(edges[name], field))
        return tuple(margins), mirror
    except ValueError as exc:
        raise DiagnosticError('invalid_docx_option', str(exc), field=field, path=path) from exc


def printable_area(section, settings):
    """Return the available width and height in EMU, or None for an unspecified axis."""
    from docx.oxml.ns import qn

    gutter = section.gutter or 0
    top = settings.find(qn('w:gutterAtTop')) if gutter and settings is not None else None
    at_top = top is not None and top.get(qn('w:val'), '1').lower() not in ('0', 'false', 'off')

    def available(size, first, second, binding):
        if None in (size, first, second):
            return None
        # Negative top/bottom margins fix a distance from the page edge in Word.
        return size - abs(first) - abs(second) - binding

    return (available(section.page_width, section.left_margin, section.right_margin, 0 if at_top else gutter),
            available(section.page_height, section.top_margin, section.bottom_margin, gutter if at_top else 0))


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


def _twips(value, field, *, signed=False):
    try:
        points = float(metadata_text(value, field))
    except (ValueError, OverflowError):
        raise ValueError(f'{field} must be a finite number of points') from None
    if not math.isfinite(points) or abs(points * 20) > 2**31 - 1 or (not signed and points < 0):
        raise ValueError(f'{field} is outside the supported point range')
    return round(points * 20)


def _tabs(raw, field):
    stops = {}
    for index, item in enumerate(metadata_list(raw, field)):
        where = f'{field}[{index}]'
        tab = metadata_mapping(item, where, {'position-pt', 'alignment', 'leader'})
        pos = _twips(tab.get('position-pt'), where + '.position-pt')
        if pos in stops:
            raise ValueError(f'{where}.position-pt duplicates a tab stop after rounding to 1/20 pt')
        alignment = metadata_text(tab.get('alignment', 'left'), where + '.alignment').lower()
        leader = metadata_text(tab.get('leader', 'none'), where + '.leader').lower()
        if alignment not in ('left', 'center', 'right', 'decimal', 'bar', 'clear'):
            raise ValueError(f'{where}.alignment: expected left, center, right, decimal, bar or clear')
        if leader not in ('none', 'dots', 'dashes', 'lines', 'heavy', 'middle-dot'):
            raise ValueError(f'{where}.leader: expected none, dots, dashes, lines, heavy or middle-dot')
        stops[pos] = (alignment.upper(), 'SPACES' if leader == 'none' else leader.replace('-', '_').upper())
    return sorted(stops.items())


def style_typography(options, where, path=None):
    """Read portable style properties without importing python-docx or opening a reference."""
    result = {}
    for key in ('letter-spacing-pt', 'small-caps', 'tab-stops'):
        if key not in options:
            continue
        field = f'{where}.{key}'
        try:
            if key == 'letter-spacing-pt':
                result[key] = _twips(options[key], field, signed=True)
            elif key == 'small-caps':
                result[key] = metadata_bool(options[key], field)
            else:
                if options.get('type') == 'character':
                    raise ValueError(f'{field} is not valid for character styles')
                result[key] = _tabs(options[key], field)
        except ValueError as exc:
            raise DiagnosticError('invalid_docx_option', str(exc), field=field, path=path) from exc
    return result


def check_docx_option(key, value, path):
    """Read one cheap value without converting styles or opening a reference document."""
    field = 'docx.' + key
    if key == 'margin-cm':
        paper_margins(to_meta(value), path=path)
        return
    if key == 'styles' and isinstance(value, dict):
        for name, options in value.items():
            if isinstance(options, dict):
                style_typography(options, f'{field}.{name}', path)
        return
    try:
        if key in ('styles', 'defaults', 'grid', 'typography'):
            metadata_mapping(value, field)
        elif key == 'page-size':
            page_size(to_meta(value))
        elif key == 'compress-images':
            compress_images(to_meta(value))
        elif key in ('header-distance-cm', 'footer-distance-cm'):
            numeric(to_meta(value), field, zero=True)
        elif key == 'reference-doc':
            text_value(to_meta(value), field)
    except ValueError as error:
        raise DiagnosticError('invalid_docx_option', str(error), path=path, field=field) from error
