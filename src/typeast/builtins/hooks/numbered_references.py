"""Index native Pandoc targets in reading order after template composition."""
from collections import Counter
from urllib.parse import unquote

from typeast import DiagnosticError, post_parse


_LABELS = {
    'en': {'figure': 'Figure', 'table': 'Table', 'equation': 'Equation'},
    'zh': {'figure': '图', 'table': '表', 'equation': '式'},
}


def _equation(div):
    (_, classes, pairs), body = div
    if any(name != 'equation' for name in classes) or any(key in ('renderer', 'layout') for key, _ in pairs):
        return False
    if len(body) != 1 or body[0]['t'] not in ('Para', 'Plain'):
        return False
    items = body[0]['c']
    return (len(items) == 1 and items[0]['t'] == 'Math'
            and items[0]['c'][0] == {'t': 'DisplayMath'})


def _objects(value, *, in_figure=False):
    """Visit targets, other anchors and local links in document order."""
    if isinstance(value, dict):
        tag, value = value.get('t'), value.get('c')
        if tag == 'Link':
            url = value[2][0]
            if url.startswith('#') and len(url) > 1:
                yield 'link', value
        elif tag in ('Figure', 'Image', 'Table', 'Div'):
            identifier = value[0][0]
            if identifier:
                kind = 'anchor'
                if tag == 'Figure' or (tag == 'Image' and not in_figure):
                    kind = 'figure'
                    in_figure = True
                elif tag == 'Table':
                    kind = 'table'
                elif tag == 'Div' and _equation(value):
                    kind = 'equation'
                yield kind, identifier
            # Pandoc copies an implicit figure's caption into the image alt.
            # Visit the real caption once, leaving all alt text alone.
            if tag == 'Image':
                return
            value = value[1:]

    if not isinstance(value, list):
        return
    # Rows and cells can carry Attr triples without a tagged AST node.
    if (len(value) == 3 and isinstance(value[0], str) and
            isinstance(value[1], list) and isinstance(value[2], list)):
        if value[0]:
            yield 'anchor', value[0]
        return
    for item in value:
        if isinstance(item, (dict, list)):
            yield from _objects(item, in_figure=in_figure)


@post_parse('numbered-references', docs='typeast::docs/numbered-references.md',
            summary='Index figures, tables and equations by native ID and fill empty reference links.')
def numbered_references(ctx):
    """Keep target nodes intact so renderers own captions and equation layout."""
    language = str(ctx.meta.get('lang', 'en')).lower().split('-')[0]
    labels = _LABELS.get(language, _LABELS['en'])
    counts, anchors, targets, links = Counter(), set(), {}, []
    for kind, value in _objects(ctx.ast['blocks']):
        if kind == 'link':
            links.append(value)
            continue
        if value in anchors and (kind != 'anchor' or value in targets):
            raise DiagnosticError('duplicate_reference', f'Duplicate reference target #{value}',
                                  field='blocks', hint='Use a unique ID for each target in the document.')
        anchors.add(value)
        if kind != 'anchor':
            counts[kind] += 1
            targets[value] = dict(id=value, kind=kind, number=counts[kind])

    matched = filled = 0
    for _, text, destination in links:
        fragment = destination[0][1:]
        key = fragment if fragment in anchors else unquote(fragment)
        target = targets.get(key)
        if target is None:
            if not text and key not in anchors:
                raise DiagnosticError('unknown_reference', f'Unknown reference target #{key}',
                                      field='blocks', hint='Check the ID and include the target in the assembled document.')
            continue
        matched += 1
        destination[0] = '#' + key
        if not text:
            text.extend([{'t': 'Str', 'c': labels[target['kind']]}, {'t': 'Space'},
                         {'t': 'Str', 'c': str(target['number'])}])
            filled += 1

    # Keep IDs as values. A dot in a Pandoc ID is not a provider path separator.
    provided = ctx.ast['meta'].setdefault('provide', {})
    index = list(targets.values())
    if provided.setdefault('numbered-references', index) != index:
        raise DiagnosticError('reference_conflict', 'provide.numbered-references already has a value',
                              field='provide.numbered-references',
                              hint='Reserve this key for the numbered-references hook.')
    ctx.report.update(targets=dict(counts), links=matched, filled=filled)
