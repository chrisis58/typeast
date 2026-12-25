"""Convert raw Markdown HTML images to native Pandoc images."""
from html.parser import HTMLParser
import re


_DIMENSION = re.compile(r'([0-9]+(?:\.[0-9]+)?|\.[0-9]+)(?:cm|mm|in|pt|px)')
_TAG = re.compile(r"""<img\b(?:[^"'<>]|"[^"]*"|'[^']*')*>""", re.IGNORECASE)


class ImageTag(HTMLParser):
    def __init__(self):
        super().__init__()
        self.attrs = {}

    def handle_starttag(self, tag, attrs):
        if tag == 'img':
            self.attrs = dict(attrs)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)


def image_dimensions(attributes):
    """Apply DOCX overrides after either raw-HTML or Pandoc HTML parsing."""
    attributes = dict(attributes)
    for axis in ('width', 'height'):
        key = 'docx-' + axis
        # Pandoc's HTML reader strips the data- prefix from custom attributes.
        value = attributes.pop('data-' + key, attributes.pop(key, None))
        if value is None:
            continue
        value = value.strip().lower()
        match = _DIMENSION.fullmatch(value)
        if not match or not float(match[1]) > 0:
            raise ValueError(f'Invalid data-{key}: {value!r}; expected a positive size in cm, mm, in, pt or px')
        attributes[axis] = '0' + value if value.startswith('.') else value
    return [list(item) for item in attributes.items()]


def normalize_html_images(tree, resource_target=None):
    """Convert img tags before renderer dispatch without changing other HTML."""
    def walk(value):
        if isinstance(value, list):
            return [walk(item) for item in value]
        if not isinstance(value, dict):
            return value
        kind = value.get('t')
        if kind == 'Image':
            image_attrs = value['c'][0]
            if any(key in ('data-docx-width', 'data-docx-height', 'docx-width', 'docx-height')
                   for key, _ in image_attrs[2]):
                image_attrs[2] = image_dimensions(image_attrs[2])
        if kind in ('RawInline', 'RawBlock'):
            fmt, html = value['c']
            if fmt == 'html' and _TAG.fullmatch(html.strip()):
                parser = ImageTag()
                parser.feed(html)
                parser.close()
                attrs = parser.attrs
                src = (attrs.get('src') or '').strip()
                if src:
                    alt = []
                    for word in (attrs.get('alt') or '').split():
                        if alt:
                            alt.append({'t': 'Space'})
                        alt.append({'t': 'Str', 'c': word})
                    dimensions = image_dimensions(
                        (key, val or '') for key, val in attrs.items()
                        if key in ('width', 'height', 'data-docx-width', 'data-docx-height'))
                    target = resource_target(src) if resource_target else src
                    image = {'t': 'Image', 'c': [
                        [attrs.get('id') or '', (attrs.get('class') or '').split(), dimensions],
                        alt, [target, attrs.get('title') or '']]}
                    return {'t': 'Para', 'c': [image]} if kind == 'RawBlock' else image
        return {key: walk(item) for key, item in value.items()}

    tree['blocks'] = walk(tree['blocks'])
    return tree
