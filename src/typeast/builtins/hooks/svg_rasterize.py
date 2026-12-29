"""Rasterize local SVG image targets before dispatch to Markdown rules."""
from base64 import b64encode
from io import BytesIO
from pathlib import Path
import re
from struct import unpack_from
from urllib.parse import unquote, urlsplit
from urllib.request import url2pathname

from typeast import nodes, pre_render

from ..parsers.html_images import image_dimensions


SVG = '{http://www.w3.org/2000/svg}'
RASTER = '{urn:typeast:svg}raster'
RASTER_ATTRIBUTES = {'width', 'height', 'docx-width', 'docx-height'}


def local_svg(target, base):
    url = urlsplit(target)
    if url.fragment or Path(unquote(url.path)).suffix.lower() != '.svg':
        return None
    if url.scheme == 'file' and url.netloc.lower() in ('', 'localhost'):
        return Path(url2pathname(url.path)).resolve()
    path = Path(unquote(target.split('?', 1)[0]))
    if url.netloc or (url.scheme and not path.is_absolute()):
        return None
    return (base / path).resolve()


def read_svg(path, *, warn=None):
    from lxml import etree

    try:
        parser = etree.XMLParser(resolve_entities=False, no_network=True)
        tree = etree.parse(str(path), parser)
    except (OSError, etree.XMLSyntaxError) as exc:
        raise ValueError(f'{path}: cannot read SVG: {exc}') from exc
    root = tree.getroot()
    if root.tag not in (SVG + 'svg', 'svg'):
        raise ValueError(f'{path}: expected an SVG document')
    metadata_tag = SVG + 'metadata' if root.tag.startswith(SVG) else 'metadata'
    metadata = []
    for child in root.iter('{*}raster'):
        group = child.getparent()
        if child.tag != RASTER:
            if warn and group.tag == metadata_tag and RASTER_ATTRIBUTES.intersection(child.attrib):
                namespace = etree.QName(child).namespace or '(none)'
                warn(f'Ignored raster settings in namespace {namespace!r}. Use xmlns="urn:typeast:svg" on <raster>.')
        elif group.tag != metadata_tag or group.getparent() is not root:
            if warn:
                warn('Ignored misplaced <raster>. Put it directly inside the root SVG <metadata>.')
        else:
            metadata.append(child)
    svg = etree.tostring(tree, encoding='unicode')
    if not metadata:
        return svg, {}, []
    if len(metadata) != 1:
        raise ValueError(f'{path}: SVG metadata must contain at most one raster element in the typeast namespace')

    settings = metadata[0].attrib
    unknown = sorted(set(settings) - RASTER_ATTRIBUTES)
    if warn and unknown:
        warn(f'Ignored raster attributes {", ".join(unknown)}. Use width, height, docx-width or docx-height.')
    options = {}
    for axis in ('width', 'height'):
        if axis in settings:
            value = settings[axis].strip()
            if not re.fullmatch(r'0*[1-9][0-9]*', value):
                raise ValueError(f'{path}: raster {axis} must be a positive integer in pixels')
            options[axis] = int(value)

    try:
        dimensions = image_dimensions((key, settings[key])
                                      for key in ('docx-width', 'docx-height') if key in settings)
    except ValueError as exc:
        raise ValueError(f'{path}: {exc}') from exc
    return svg, options, dimensions


def rasterize_png(path, svg, options):
    from resvg_py import svg_to_bytes

    try:
        png = svg_to_bytes(svg_string=svg, resources_dir=str(path.parent), dpi=96, **options)
        if len(options) != 2:
            return png
        # resvg fits inside the requested box. Two dimensions specify the exact PNG size.
        size = options['width'], options['height']
        from PIL import Image

        with Image.open(BytesIO(png)) as image:
            if image.size == size:
                return png
            with BytesIO() as output:
                image.resize(size, Image.Resampling.LANCZOS).save(output, format='PNG')
                return output.getvalue()
    except (ValueError, OverflowError, OSError) as exc:
        raise ValueError(f'{path}: cannot rasterize SVG: {exc}') from exc


@pre_render('svg-rasterize', docs='typeast::docs/svg-rasterize.md')
def svg_rasterize(ctx):
    """Rasterize referenced SVG images for DOCX embedding."""
    images = {}
    for attr, _, target in nodes(ctx.ast['blocks'], 'Image'):
        path = local_svg(target[0], ctx.resource_base)
        if path is not None:
            images.setdefault(path, []).append((attr, target))

    references = 0
    results = []
    for index, (path, uses) in enumerate(images.items()):
        ctx.advance('SVG', index, len(images), path=path)
        source = path.relative_to(ctx.resource_base) if path.is_relative_to(ctx.resource_base) else path
        warnings = []
        svg, options, dimensions = read_svg(path, warn=warnings.append)
        for warning in warnings:
            ctx.log.warning('%s: %s', source.as_posix(), warning)
        png = rasterize_png(path, svg, options)
        # Read the actual IHDR size, including aspect-ratio rounding by resvg.
        width, height = unpack_from('>II', png, 16)
        result = dict(source=source.as_posix(), width=width, height=height,
                      settings='metadata' if options else 'intrinsic')
        if warnings:
            result['warnings'] = warnings
        results.append(result)
        uri = 'data:image/png;base64,' + b64encode(png).decode('ascii')
        for attr, target in uses:
            target[0] = uri
            explicit = dict(attr[2])
            attr[2].extend([axis, value] for axis, value in dimensions if axis not in explicit)
        references += len(uses)
    ctx.report.update(references=references, converted=len(images), cache_hits=references - len(images),
                      images=results)
    if references:
        ctx.advance('SVG', len(images), len(images))
        ctx.log.info(f'Converted {len(images)} SVG files for {references} references')
