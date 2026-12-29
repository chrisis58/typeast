"""General pagination for explicitly grouped Markdown blocks."""
from typeast import renderer


@renderer.transform('Div.section', name='section', key='pagination.section',
                    summary='Give a document-level Div its own non-overlapping Word section.',
                    docs='typeast::docs/section.md')
def section(ctx):
    """Mark one exclusive section with optional page breaks at its edges."""
    ctx.section.mark(exclusive=True, page_break=ctx.meta.param('page-break', 'none'))


@renderer.write('Div.keep-together', name='keep-together', key='pagination.keep-together',
                summary='Keep grouped paragraphs and table rows on the same page when possible.',
                docs='typeast::docs/keep-together.md')
def keep_together(ctx):
    """Child groups run first. The outer range decides which paragraphs are terminal."""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    blocks = [obj._element for obj in ctx.elements]
    paragraphs = [p for block in blocks for p in block.iter(qn('w:p'))]
    if not paragraphs:
        return
    terminal = {paragraphs[-1]}
    if blocks[-1].tag == qn('w:tbl'):
        last_row = blocks[-1].findall(qn('w:tr'))[-1:]
        terminal = {p for row in last_row for p in row.iter(qn('w:p'))}
    for paragraph in paragraphs:
        props = paragraph.get_or_add_pPr()
        props.get_or_add_keepLines().val = True
        props.get_or_add_keepNext().val = paragraph not in terminal
    for block in blocks:
        for row in block.iter(qn('w:tr')):
            props = row.get_or_add_trPr()
            if props.find(qn('w:cantSplit')) is None:
                props.append(OxmlElement('w:cantSplit'))
