"""Map semantic fenced Divs to native Word paragraph pagination constraints."""
from uuid import uuid4

from .pipeline import nodes


def mark_groups(tree):
    """Keep existing Div attributes/styles; bracket content for the DOCX writer."""
    groups = []
    for attrs, blocks in list(nodes(tree['blocks'], 'Div')):
        if 'keep-together' not in attrs[1]:
            continue
        attrs[1][:] = [name for name in attrs[1] if name != 'keep-together']
        start, end = ('keepstart' + uuid4().hex, 'keepend' + uuid4().hex)
        groups.append((start, end))
        def marker(text):
            return {'t': 'RawBlock', 'c': ['openxml',
                '<w:p><w:r><w:t>' + text + '</w:t></w:r></w:p>']}
        blocks.insert(0, marker(start))
        blocks.append(marker(end))
    return groups


def apply_groups(document, groups):
    """Apply direct pagination properties without replacing any content styles.

    Word treats keep constraints as preferences if a group exceeds a page.
    Keep every row intact; a terminal row must not keep the following block.
    Nested groups are combined so an inner endpoint cannot break its parent.
    """
    if not groups:
        return
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    tokens = {token for pair in groups for token in pair}
    found = {}
    for paragraph in document._element.body.iter(qn('w:p')):
        text = ''.join(paragraph.xpath('./w:r/w:t/text()'))
        if text in tokens:
            found[text] = paragraph
    if found.keys() != tokens:
        raise ValueError('DOCX writer lost a keep-together boundary')
    settings = {}
    rows = set()
    for start, end in groups:
        first, last = found[start], found[end]
        if first.getparent() is not last.getparent():
            raise ValueError('keep-together content must stay within one document container')
        siblings = list(first.getparent())
        begin, stop = siblings.index(first), siblings.index(last)
        content = [element for element in siblings[begin + 1:stop]
                   if element not in found.values()]
        paragraphs = [paragraph for element in content for paragraph in element.iter(qn('w:p'))]
        if not paragraphs:
            continue
        terminal = {paragraphs[-1]}
        # Keep flags on all cells of a terminal table row must stop here.
        # Otherwise a non-final cell can pull the following paragraph along.
        final = content[-1]
        if final.tag == qn('w:tbl'):
            last_row = final.findall(qn('w:tr'))[-1:]
            terminal = {p for row in last_row for p in row.iter(qn('w:p'))}
        for paragraph in paragraphs:
            settings[paragraph] = settings.get(paragraph, False) or paragraph not in terminal
        for element in content:
            rows.update(element.iter(qn('w:tr')))
    for paragraph, keep_next in settings.items():
        properties = paragraph.get_or_add_pPr()
        properties.get_or_add_keepLines().val = True
        properties.get_or_add_keepNext().val = keep_next
    for row in rows:
        properties = row.get_or_add_trPr()
        if properties.find(qn('w:cantSplit')) is None:
            properties.append(OxmlElement('w:cantSplit'))
    for paragraph in found.values():
        paragraph.getparent().remove(paragraph)
