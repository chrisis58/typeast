"""Word operations private to the built-in page layout and DOCX defaults."""
from copy import deepcopy
import math

from typeast.engine import DiagnosticError
from typeast.engine.docx_options import mapping, text_value


def set_header_style(paragraph, name, *, required=True, where='docx.header-style'):
    try:
        paragraph.style = name
    except KeyError as exc:
        if required:
            raise ValueError(f'{where}: paragraph style does not exist: {name}') from exc
    except ValueError as exc:
        raise ValueError(f'{where}: expected a paragraph style: {name}') from exc


def style_existing_header(section, name):
    """Give a linked native header its own style without losing text or media."""
    from docx.text.paragraph import Paragraph
    header = section.header
    source = header.part
    if header.is_linked_to_previous:
        children = [deepcopy(element) for element in source.element]
        relations = list(source.rels.values())
        header.is_linked_to_previous = False
        target = header.part
        remap = {rel.rId: target.relate_to(rel.target_ref if rel.is_external else rel.target_part,
            rel.reltype, is_external=rel.is_external) for rel in relations}
        for element in list(target.element):
            target.element.remove(element)
        for element in children:
            for node in element.iter():
                for key, value in list(node.attrib.items()):
                    if key.startswith('{http://schemas.openxmlformats.org/officeDocument/2006/relationships}') and value in remap:
                        node.set(key, remap[value])
            target.element.append(element)
    for element in header.part.element.xpath('.//w:p'):
        set_header_style(Paragraph(element, header.part), name)


def numbering(node, where):
    values = mapping(node, where, {"format", "start"})
    field = where + '.format'
    try:
        fmt = text_value(values["format"], field) if "format" in values else None
        if fmt is not None and fmt not in {"decimal", "upperRoman", "lowerRoman"}:
            raise ValueError(f"{field}: expected decimal, upperRoman or lowerRoman")
        start = None
        if "start" in values:
            field = where + '.start'
            raw = text_value(values["start"], field)
            if not raw.isascii() or not raw.isdecimal() or int(raw) < 1:
                raise ValueError(f"{field} must be a positive integer")
            start = int(raw)
        return fmt, start
    except ValueError as error:
        raise DiagnosticError('invalid_layout_params', str(error), field=field) from error


def group_layout(node, where):
    options = mapping(node, where, {"page-numbering", "header"})
    numbers = numbering(options["page-numbering"], where + ".page-numbering") if "page-numbering" in options else None
    header = None
    if "header" in options:
        location = where + '.header'
        values = mapping(options['header'], location, {'style', 'text', 'heading', 'left', 'right'})
        if not values:
            raise ValueError(location + ': specify style, text, heading or left/right')
        columns = {'left', 'right'}.intersection(values)
        content = {'text', 'heading'}.intersection(values)
        if (columns and content) or len(content) > 1:
            raise ValueError(location + ': left/right, text and heading are mutually exclusive')
        header = {}
        for key, value in values.items():
            if key in {'left', 'right'} and value['t'] == 'MetaMap':
                binding = mapping(value, location + '.' + key, {'title'})
                if binding.get('title') != {'t': 'MetaBool', 'c': True}:
                    raise ValueError(location + '.' + key + ': expected {title: true}')
                header[key] = ('title',)
                continue
            text = text_value(value, location + '.' + key)
            if key == 'style' and not text.strip():
                raise ValueError(location + '.style: expected a nonempty paragraph style name')
            if key == 'heading' and (len(text) != 1 or text not in '123456789'):
                raise ValueError(location + '.heading: expected a heading level from 1 to 9')
            header[key] = text
    return numbers, header


def cached_field(paragraph, instruction, result):
    """Keep the Word field live and supply an initial display run."""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    fields = paragraph._p.xpath(f".//w:fldSimple[@w:instr='{instruction}']")
    if fields:
        field = fields[0]
        if result is None and len(field):
            return
        for child in list(field):
            field.remove(child)
    else:
        field = OxmlElement("w:fldSimple")
        field.set(qn("w:instr"), instruction)
        paragraph._p.append(field)
    run = paragraph.add_run(result or " ")
    field.append(run._r)
    return run


def set_group_header(section, spec):
    section.header.is_linked_to_previous = False
    para = section.header.paragraphs[0]
    style = spec.get('style', 'Header') if spec else 'Header'
    set_header_style(para, style, required=bool(spec and 'style' in spec), where='header.style')
    para.clear()
    if spec is None:
        return
    if "text" in spec:
        para.add_run(spec["text"])
    elif {"left", "right"}.intersection(spec):
        from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn
        inherited_stops = set()
        style = para.style
        while style is not None:
            inherited_stops.update(int(stop.get(qn('w:pos'))) for stop in style.element.xpath('./w:pPr/w:tabs/w:tab'))
            style = style.base_style
        para.paragraph_format.tab_stops.clear_all()
        tabs = para._p.get_or_add_pPr().get_or_add_tabs()
        if any(value is None for value in (section.page_width, section.left_margin, section.right_margin)):
            raise ValueError('Left/right headers need explicit page width and margins: set docx.page-size and docx.margin-cm or use docx.reference-doc')
        width = section.page_width - section.left_margin - section.right_margin
        for pos in sorted(inherited_stops - {round(width / 635)}):
            stop = OxmlElement('w:tab')
            stop.set(qn('w:val'), 'clear'); stop.set(qn('w:pos'), str(pos))
            tabs.append(stop)
        para.paragraph_format.tab_stops.add_tab_stop(width, WD_TAB_ALIGNMENT.RIGHT)
        para.alignment = WD_ALIGN_PARAGRAPH.LEFT
        para.add_run(spec.get('left', '') + '\t' + spec.get('right', ''))
    elif 'heading' in spec:
        value = spec['heading']
        return f"Heading{value}", cached_field(para, f"STYLEREF {value}", None)


def page_label(number, fmt):
    if number is None:
        return None  # Continuing a section requires Word's pagination.
    if fmt == "decimal":
        return str(number)
    if number > 3999:
        return None  # Leave nonstandard Roman representations to Word.
    result = ""
    for unit, symbol in ((1000, "M"), (900, "CM"), (500, "D"), (400, "CD"),
                         (100, "C"), (90, "XC"), (50, "L"), (40, "XL"),
                         (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")):
        count, number = divmod(number, unit)
        result += symbol * count
    return result.lower() if fmt == "lowerRoman" else result


def page_number_position(node):
    where = 'docx.page-number-position'
    values = mapping(node, where, {'relative-to', 'offset-pt'})
    if 'relative-to' not in values or text_value(values['relative-to'], where + '.relative-to') != 'bottom-margin':
        raise ValueError(where + '.relative-to: expected bottom-margin')
    if 'offset-pt' not in values:
        return 0
    try:
        offset = float(text_value(values['offset-pt'], where + '.offset-pt'))
    except ValueError as exc:
        raise ValueError(where + '.offset-pt must be a finite number') from exc
    if not math.isfinite(offset):
        raise ValueError(where + '.offset-pt must be a finite number')
    return offset


def anchored_page_number(section, paragraph, offset):
    """Anchor a native footer frame at the start of the bottom margin.

    Keep PAGE in the footer story instead of a DrawingML text-box story. The
    one-point carrier locates the frame's text anchor; its distance is derived
    from the section's current bottom margin, not a fixed page coordinate.
    """
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt

    if any(value is None for value in (section.page_width, section.left_margin, section.right_margin,
                                      section.bottom_margin)):
        raise ValueError('Relative page numbers need explicit page width and margins: set docx.page-size and docx.margin-cm or use docx.reference-doc')
    width = section.page_width - section.left_margin - section.right_margin
    carrier_height = Pt(1)
    # Replacing an already generated number must not accumulate text anchors.
    if paragraph._p.xpath('./w:pPr/w:framePr'):
        previous = paragraph._p.getnext()
        if (previous is not None and previous.tag == qn('w:p')
                and previous.xpath('./w:pPr/w:spacing[@w:line="20" and @w:lineRule="exact"]')
                and previous.xpath('./w:pPr/w:rPr/w:sz[@w:val="2"]')
                and not previous.xpath('./w:r | ./w:hyperlink | ./w:sdt')):
            previous.getparent().remove(previous)
    section.footer_distance = max(0, section.bottom_margin - carrier_height)
    # The unframed carrier ends at footer_distance from the page edge. Its top
    # is therefore page_height - footer_distance - carrier_height. Compensate
    # for the zero-margin clamp without changing the requested relative offset.
    y = round((section.footer_distance + carrier_height - section.bottom_margin) / 635 + offset * 20)
    paragraph.clear()
    paragraph.paragraph_format.space_before = paragraph.paragraph_format.space_after = Pt(0)
    paragraph.paragraph_format.first_line_indent = Pt(0)
    paragraph.paragraph_format.left_indent = paragraph.paragraph_format.right_indent = Pt(0)
    paragraph.paragraph_format.line_spacing = 1
    props = paragraph._p.get_or_add_pPr()
    for old in props.xpath('./w:framePr | ./w:snapToGrid'):
        props.remove(old)
    frame = OxmlElement('w:framePr')
    for name, value in {'w': round(width / 635), 'hAnchor': 'margin', 'vAnchor': 'text',
                        'xAlign': 'center', 'y': y, 'wrap': 'notBeside',
                        'hSpace': 0, 'vSpace': 0, 'anchorLock': 1}.items():
        frame.set(qn('w:' + name), str(value))
    props.insert_element_before(frame, 'w:widowControl', 'w:numPr', 'w:pBdr', 'w:shd',
                                'w:tabs', 'w:snapToGrid', 'w:spacing', 'w:ind', 'w:jc', 'w:rPr')
    snap = OxmlElement('w:snapToGrid'); snap.set(qn('w:val'), '0')
    props.insert_element_before(snap, 'w:spacing', 'w:ind', 'w:jc', 'w:rPr')
    carrier = paragraph._parent.add_paragraph()
    paragraph._p.addnext(carrier._p)
    carrier.style = paragraph.style
    carrier.paragraph_format.space_before = carrier.paragraph_format.space_after = Pt(0)
    carrier.paragraph_format.line_spacing = carrier_height
    carrier.paragraph_format.first_line_indent = Pt(0)
    carrier.paragraph_format.keep_with_next = False
    carrier.paragraph_format.keep_together = False
    carrier.paragraph_format.page_break_before = False
    rpr = OxmlElement('w:rPr')
    for name in ('sz', 'szCs'):
        value = OxmlElement('w:' + name); value.set(qn('w:val'), '2'); rpr.append(value)
    carrier._p.get_or_add_pPr().append(rpr)
    return paragraph


def set_page_numbers(section, fmt, start, *, first_section, position=None):
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    props = section._sectPr
    page = props.find(qn("w:pgNumType"))
    if page is None:
        page = OxmlElement("w:pgNumType")
        props.insert_element_before(page, "w:cols", "w:formProt", "w:vAlign", "w:docGrid", "w:sectPrChange")
    page.set(qn("w:fmt"), fmt)
    if start is None:
        page.attrib.pop(qn("w:start"), None)
    else:
        page.set(qn("w:start"), str(start))
    # Each numbered section has its own footer; earlier unnumbered pages stay empty.
    section.footer.is_linked_to_previous = False
    para = section.footer.paragraphs[0]
    # Reference documents may use a localized/nonstandard style ID. Resolve
    # the actual style by name rather than retaining the new part's 'Footer' ID.
    try:
        para.style = 'Footer'
    except KeyError:
        # Pandoc's minimal default reference may omit a Footer style entirely.
        # Keep its inherited paragraph style unless the author defines Footer.
        pass
    if position is not None:
        para = anchored_page_number(section, para, position)
    number = 1 if first_section and start is None else start
    if position is None:
        cached_field(para, "PAGE", page_label(number, fmt))
    else:
        # Keep a result-less PAGE field in the native footer story. Word must
        # calculate the result for each displayed page, not reuse a section's
        # start number as the cached value for a multi-page footer.
        # Do not mark it dirty: that can trigger an opening confirmation.
        para.clear()
        begin = OxmlElement('w:fldChar')
        begin.set(qn('w:fldCharType'), 'begin')
        begin.set(qn('w:fldLock'), 'false')
        para.add_run()._r.append(begin)
        instruction = OxmlElement('w:instrText')
        instruction.set(qn('xml:space'), 'preserve')
        switch = {'decimal': 'Arabic', 'upperRoman': 'ROMAN', 'lowerRoman': 'roman'}[fmt]
        instruction.text = ' PAGE \\* ' + switch + ' '
        para.add_run()._r.append(instruction)
        end = OxmlElement('w:fldChar'); end.set(qn('w:fldCharType'), 'end')
        para.add_run()._r.append(end)
    para.alignment = WD_ALIGN_PARAGRAPH.CENTER


def header_style_name(node, where):
    name = text_value(node, where)
    if not name.strip():
        raise ValueError(where + ': expected a nonempty paragraph style name')
    return name


def prepare_headers(doc, config):
    if 'initial-header-style' in config:
        key = 'docx.initial-header-style'
        style = header_style_name(config['initial-header-style'], key)
        set_header_style(doc.sections[0].header.paragraphs[0], style, where=key)
    if 'header-style' in config:
        # A standalone entry selects the style of existing reference headers;
        # choosing a style does not invent header text or a title binding.
        from docx.opc.constants import RELATIONSHIP_TYPE as RT
        from docx.text.paragraph import Paragraph
        style = header_style_name(config['header-style'], 'docx.header-style')
        # Validate even when the reference has no header story.
        try:
            selected = doc.styles[style]
        except KeyError as exc:
            raise ValueError(f'docx.header-style: paragraph style does not exist: {style}') from exc
        from docx.enum.style import WD_STYLE_TYPE
        if selected.type != WD_STYLE_TYPE.PARAGRAPH:
            raise ValueError(f'docx.header-style: expected a paragraph style: {style}')
        for relation in doc.part.rels.values():
            if relation.reltype == RT.HEADER:
                for element in relation.target_part.element.xpath('.//w:p'):
                    set_header_style(Paragraph(element, relation.target_part), style)
