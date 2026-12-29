"""Complex header rules are a policy of the built-in table rule."""
from typeast.engine import write
from typeast.engine.docx_options import numeric
from typeast.engine.metadata import to_meta


def add_inset_header_rule(cell, width):
    """Use a short, bottom-aligned paragraph so the rule follows the cell width."""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    cell.get_or_add_tcPr().get_or_add_vAlign().set(qn('w:val'), 'bottom')
    props = cell.add_p().get_or_add_pPr()
    borders = OxmlElement('w:pBdr')
    bottom = OxmlElement('w:bottom')
    bottom.set(qn('w:val'), 'single')
    bottom.set(qn('w:sz'), str(round(width * 8)))
    bottom.set(qn('w:color'), '000000')
    bottom.set(qn('w:space'), '0')
    borders.append(bottom)
    props.append(borders)

    # Reserve a 1 pt line and inset each end by 3 pt without indenting the label.
    spacing = props.get_or_add_spacing()
    spacing.set(qn('w:before'), '0')
    spacing.set(qn('w:after'), '0')
    spacing.set(qn('w:lineRule'), 'exact')
    spacing.set(qn('w:line'), '20')
    indent = props.get_or_add_ind()
    indent.set(qn('w:left'), '60')
    indent.set(qn('w:right'), '60')


@write('Table[custom-style]', name='table-header', key='table.header',
       summary='Draw group rules for styled, multi-level table headers.', docs='typeast::docs/table-header.md')
def table_header(ctx):
    """Draw header and subgroup rules without cutting vertically merged cells."""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    name = dict(ctx.node['c'][0][2])['custom-style']
    options = ctx.styles.get(name, {}).get('table', {})
    if 'header-border-bottom-pt' not in options:
        return
    rule_width = numeric(to_meta(options['header-border-bottom-pt']),
                         'docx.styles.' + name + '.table.header-border-bottom-pt', zero=True)
    table = ctx.native._tbl
    headers = []
    for row in table.xpath('./w:tr'):
        mark = row.xpath('./w:trPr/w:tblHeader')
        if not mark or mark[0].get(qn('w:val')) in {'0', 'false', 'off'}:
            break
        headers.append(row)
    def grid_cells(row):
        before = row.xpath('./w:trPr/w:gridBefore/@w:val')
        position = int(before[0]) if before else 0
        result = []
        for cell in row.xpath('./w:tc'):
            span = cell.xpath('./w:tcPr/w:gridSpan/@w:val')
            end = position + (int(span[0]) if span else 1)
            result.append((position, end, cell))
            position = end
        return result

    grid = [grid_cells(row) for row in headers]
    origins = {}
    for index, cells in enumerate(grid):
        last_header = index == len(grid) - 1
        following = [] if last_header else grid[index + 1]
        groups = set()
        for start, end, _ in cells:
            # A group ends where its interval is split into child columns.
            children = [(a, b) for a, b, _ in following if start <= a < b <= end]
            if (len(children) > 1 and children[0][0] == start and children[-1][1] == end
                    and all(a[1] == b[0] for a, b in zip(children, children[1:]))):
                groups.add((start, end))
        # Cell borders join at shared edges. Inset the rules when groups abut,
        # and use the same vertical placement for all group rules on that row.
        use_insets = rule_width and bool({start for start, _ in groups} & {end for _, end in groups})
        row_origins = {}
        for start, end, cell in cells:
            interval = (start, end)
            props = cell.get_or_add_tcPr()
            origin = origins.get(interval, cell) if props.vMerge_val == 'continue' else cell
            row_origins[interval] = origin
            if use_insets and interval in groups:
                add_inset_header_rule(origin, rule_width)
            width = rule_width if last_header or (interval in groups and not use_insets) else 0
            borders = props.find(qn('w:tcBorders'))
            if borders is None:
                borders = OxmlElement('w:tcBorders')
                props.insert_element_before(borders, 'w:shd', 'w:noWrap', 'w:tcMar',
                                             'w:textDirection', 'w:tcFitText', 'w:vAlign')
            bottom = borders.find(qn('w:bottom'))
            if bottom is None:
                bottom = OxmlElement('w:bottom'); borders.append(bottom)
            bottom.set(qn('w:val'), 'single' if width else 'nil')
            bottom.set(qn('w:sz'), str(round(width * 8)))
            bottom.set(qn('w:color'), '000000')
        origins = row_origins
