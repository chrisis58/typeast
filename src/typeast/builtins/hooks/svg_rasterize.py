"""Rasterize local SVG image targets before dispatch to Markdown renderers."""
from base64 import b64encode
from io import BytesIO
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit
from urllib.request import url2pathname

from lxml import etree
from PIL import Image
from resvg_py import svg_to_bytes

from typeast.engine import nodes, pre_render
from typeast.engine.html_images import image_dimensions


SVG = '{http://www.w3.org/2000/svg}'
RASTER = '{urn:typeast:svg}raster'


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


def read_svg(path):
    try:
        parser = etree.XMLParser(resolve_entities=False, no_network=True)
        tree = etree.parse(str(path), parser)
    except (OSError, etree.XMLSyntaxError) as exc:
        raise ValueError(f'{path}: cannot read SVG: {exc}') from exc
    root = tree.getroot()
    if root.tag not in (SVG + 'svg', 'svg'):
        raise ValueError(f'{path}: expected an SVG document')
    metadata_tag = SVG + 'metadata' if root.tag.startswith(SVG) else 'metadata'
    metadata = [child for group in root.findall(metadata_tag) for child in group
                if child.tag == RASTER]
    svg = etree.tostring(tree, encoding='unicode')
    if not metadata:
        return svg, {}, []
    if len(metadata) != 1:
        raise ValueError(f'{path}: SVG metadata must contain at most one raster element in the typeast namespace')

    settings = metadata[0].attrib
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
    try:
        png = svg_to_bytes(svg_string=svg, resources_dir=str(path.parent), dpi=96, **options)
        if len(options) != 2:
            return png
        # resvg fits inside the requested box. Two dimensions specify the exact PNG size.
        size = options['width'], options['height']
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
    for index, (path, uses) in enumerate(images.items()):
        ctx.advance('SVG', index, len(images), path=path)
        svg, options, dimensions = read_svg(path)
        png = b64encode(rasterize_png(path, svg, options)).decode('ascii')
        uri = f'data:image/png;base64,{png}'
        for attr, target in uses:
            target[0] = uri
            explicit = dict(attr[2])
            attr[2].extend([axis, value] for axis, value in dimensions if axis not in explicit)
        references += len(uses)
    ctx.report.update(references=references, converted=len(images), cache_hits=references - len(images))
    if references:
        ctx.advance('SVG', len(images), len(images))
        ctx.log.info(f'Converted {len(images)} SVG files for {references} references')
