"""Render to an editable DOCX with Pandoc. Apply optional Word layout after citeproc."""
from io import BytesIO
import json
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from urllib.parse import unquote
from zipfile import ZIP_STORED, BadZipFile, ZipFile

from .pandoc_io import nodes, pandoc, pandoc_message, run_pandoc
from .pipeline import rebase_resources, relative_target
from .resources import CITATION_FILES, image_target, local_resource_path
from .diagnostics import DiagnosticError
from .layouts import dispatch_layouts
from .tracking import Tracking
from .metadata import from_meta, plain
from .docx_options import (
    check_keys, compress_images, mapping, numeric, page_size, paper_margins, positive, printable_area, style_typography, text_value,
)


def docx_options(meta, where, *, extra_keys=()):
    """Validate the final Pandoc metadata against the resolved layout plan."""
    node = meta.get('docx', {'t': 'MetaMap', 'c': {}})
    options = node['c'] if node.get('t') == 'MetaMap' else None
    check_keys(options, where, extra_keys)
    return options


def style_display_name(styles, name):
    """Resolve the Word display name for a configuration style key."""
    definition = styles.get(name, {})
    node = definition['c'].get('display-name') if definition.get('t') == 'MetaMap' else None
    if node is None:
        return name
    where = f'docx.styles.{name}.display-name'
    label = text_value(node, where)
    if not label.strip() or label != label.strip() or any(c in label for c in ',"\\\r\n\t'):
        raise ValueError(f'{where}: expected a nonempty Word style name without commas, quotes or control characters')
    return label


def apply_style_display_names(doc, config, style_ids):
    """Rename styles after resolution of references and application of layout."""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    styles = config.get('styles', {}).get('c', {})
    labels = {name: style_display_name(styles, name) for name in styles}
    labels = {name: label for name, label in labels.items() if label != name}
    if not labels:
        return
    used = {}
    for style in doc.styles:
        aliases = style.element.find(qn('w:aliases'))
        names = [style.name, *(aliases.get(qn('w:val'), '').split(',') if aliases is not None else [])]
        for name in names:
            if name:
                used.setdefault(name.strip().casefold(), set()).add(style.style_id)

    for name, label in labels.items():
        options = styles[name]['c']
        alias = options.get('retain-name-alias')
        if alias is not None and alias.get('t') != 'MetaBool':
            raise ValueError(f'docx.styles.{name}.retain-name-alias must be boolean')
        try:
            style = doc.styles[name]
        except KeyError:
            continue  # A display-only entry for an optional rule style.
        if style.builtin:
            raise ValueError(f'docx.styles.{name}.display-name: Word localizes built-in styles')
        if used.get(label.casefold(), set()) - {style.style_id}:
            raise ValueError(f'docx.styles.{name}.display-name: style name already in use: {label}')
        used.setdefault(label.casefold(), set()).add(style.style_id)
        if alias and alias['c']:
            aliases = style.element.find(qn('w:aliases'))
            if aliases is None:
                aliases = OxmlElement('w:aliases')
                style.element.find(qn('w:name')).addnext(aliases)
            previous = [item.strip() for item in aliases.get(qn('w:val'), '').split(',') if item.strip()]
            aliases.set(qn('w:val'), ','.join(dict.fromkeys([style.name, *previous])))
        style.name = label
        style_ids[label.casefold()] = style.style_id


def table_style_properties(style, node, where) -> int | None:
    """Configure the table style and return its optional data-row minimum in twips."""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    options = mapping(node, where, {'borders', 'header-border-bottom-pt', 'cell-padding-pt',
                                   'vertical-alignment', 'alignment', 'allow-row-split',
                                   'body-row-min-height-cm'})

    def child(parent, tag):
        value = parent.find(qn('w:' + tag))
        if value is None:
            value = OxmlElement('w:' + tag); parent.append(value)
        return value

    def border(parent, side, value, label):
        width = numeric(value, label, zero=True)
        if width > 12 or (width and width < 0.25):
            raise ValueError(label + ': border width must be 0 or between 0.25 and 12 pt')
        item = child(parent, side)
        item.set(qn('w:val'), 'single' if width else 'nil')
        item.set(qn('w:sz'), str(round(width * 8)))
        item.set(qn('w:color'), '000000')

    props = child(style.element, 'tblPr')
    if 'borders' in options:
        edges = mapping(options['borders'], where + '.borders',
                        {'top', 'bottom', 'left', 'right', 'insideH', 'insideV'})
        borders = child(props, 'tblBorders')
        for side, value in edges.items():
            border(borders, side, value, where + '.borders.' + side)
    if 'alignment' in options:
        value = text_value(options['alignment'], where + '.alignment')
        if value not in {'left', 'center', 'right'}:
            raise ValueError(where + '.alignment: expected left, center or right')
        child(props, 'jc').set(qn('w:val'), value)
    if 'cell-padding-pt' in options:
        width = numeric(options['cell-padding-pt'], where + '.cell-padding-pt', zero=True)
        margins = child(props, 'tblCellMar')
        for side in ('top', 'left', 'bottom', 'right'):
            edge = child(margins, side)
            edge.set(qn('w:type'), 'dxa'); edge.set(qn('w:w'), str(round(width * 20)))
    if 'allow-row-split' in options:
        value = options['allow-row-split']
        if value.get('t') != 'MetaBool':
            raise ValueError(where + '.allow-row-split must be true or false')
        row_props = child(style.element, 'trPr')
        cells = style.element.find(qn('w:tcPr'))
        if cells is not None:
            style.element.remove(row_props)
            style.element.insert(list(style.element).index(cells), row_props)
        child(row_props, 'cantSplit').set(qn('w:val'), '0' if value['c'] else '1')
    if 'vertical-alignment' in options:
        value = text_value(options['vertical-alignment'], where + '.vertical-alignment')
        if value not in {'top', 'center', 'bottom'}:
            raise ValueError(where + '.vertical-alignment: expected top, center or bottom')
        child(child(style.element, 'tcPr'), 'vAlign').set(qn('w:val'), value)
    if 'header-border-bottom-pt' in options:
        for old in list(style.element.findall(qn('w:tblStylePr'))):
            if old.get(qn('w:type')) == 'firstRow':
                style.element.remove(old)
        header = OxmlElement('w:tblStylePr'); header.set(qn('w:type'), 'firstRow')
        style.element.append(header)
        border(child(child(header, 'tcPr'), 'tcBorders'), 'bottom',
               options['header-border-bottom-pt'], where + '.header-border-bottom-pt')
    # CT_TblPr has an ordered sequence even when options were supplied in another order.
    order = ('tblStyle', 'tblpPr', 'tblOverlap', 'bidiVisual', 'tblStyleRowBandSize',
             'tblStyleColBandSize', 'tblW', 'jc', 'tblCellSpacing', 'tblInd', 'tblBorders',
             'shd', 'tblLayout', 'tblCellMar', 'tblLook', 'tblCaption', 'tblDescription', 'tblPrChange')
    rank = {qn('w:' + name): index for index, name in enumerate(order)}
    for item in sorted(list(props), key=lambda node: rank.get(node.tag, len(order))):
        props.append(item)
    if 'body-row-min-height-cm' in options:
        height = numeric(options['body-row-min-height-cm'], where + '.body-row-min-height-cm')
        return round(height * 1440 / 2.54)
    return None


def apply_typography(doc, node):
    """Override only explicitly configured document-wide typography settings."""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    where = "docx.typography"
    options = mapping(node, where, {"punctuation-compression",
                                  "balance-fullwidth-halfwidth", "compatibility-mode"})
    for key, value in options.items():
        if key == "compatibility-mode":
            # Pandoc represents YAML numbers as metadata text.
            if value["t"] not in {"MetaInlines", "MetaString"} or plain(value) not in {"11", "12", "14", "15"}:
                raise ValueError(f"{where}.{key}: expected a supported integer mode (11, 12, 14, 15)")
        elif value["t"] != "MetaBool":
            raise ValueError(f"{where}.{key}: expected true or false")

    def update(parent, tag, matches=None, successors=()):
        existing = parent.findall(qn(tag)) if matches is None else matches
        item = existing[0] if existing else OxmlElement(tag)
        for duplicate in existing[1:]:
            if tag == "w:compat":
                item.extend(list(duplicate))
            parent.remove(duplicate)
        if not existing:
            following = {qn(tag) for tag in successors}
            next_item = next((child for child in parent if child.tag in following), None)
            if next_item is None:
                parent.append(item)
            else:
                next_item.addprevious(item)
        return item

    settings = doc.settings.element
    after_compat = ("w:docVars", "w:rsids", "m:mathPr", "w:attachedSchema",
                    "w:themeFontLang", "w:clrSchemeMapping", "w:doNotIncludeSubdocsInStats",
                    "w:doNotAutoCompressPictures", "w:forceUpgrade", "w:captions",
                    "w:readModeInkLockDown", "w:smartTagType", "sl:schemaLibrary",
                    "w:shapeDefaults", "w:doNotEmbedSmartTags", "w:decimalSymbol", "w:listSeparator")
    if "punctuation-compression" in options:
        successors = ("w:printTwoOnOne", "w:strictFirstAndLastChars", "w:noLineBreaksAfter",
                      "w:noLineBreaksBefore", "w:savePreviewPicture", "w:doNotValidateAgainstSchema",
                      "w:saveInvalidXml", "w:ignoreMixedContent", "w:alwaysShowPlaceholderText",
                      "w:doNotDemarcateInvalidXml", "w:saveXmlDataOnly", "w:useXSLTWhenSaving",
                      "w:saveThroughXslt", "w:showXMLTags", "w:alwaysMergeEmptyNamespace",
                      "w:updateFields", "w:hdrShapeDefaults", "w:footnotePr", "w:endnotePr",
                      "w:compat", *after_compat)
        item = update(settings, "w:characterSpacingControl", successors=successors)
        item.set(qn("w:val"), "compressPunctuation" if options["punctuation-compression"]["c"] else "doNotCompress")
    if {"balance-fullwidth-halfwidth", "compatibility-mode"} & options.keys():
        compat = update(settings, "w:compat", successors=after_compat)
        if "balance-fullwidth-halfwidth" in options:
            item = update(compat, "w:balanceSingleByteDoubleByteWidth", successors=("w:compatSetting",))
            item.set(qn("w:val"), "1" if options["balance-fullwidth-halfwidth"]["c"] else "0")
        if "compatibility-mode" in options:
            uri = "http://schemas.microsoft.com/office/word"
            matches = [item for item in compat.findall(qn("w:compatSetting"))
                       if item.get(qn("w:name")) == "compatibilityMode"
                       and item.get(qn("w:uri")) == uri]
            item = update(compat, "w:compatSetting", matches)
            item.set(qn("w:name"), "compatibilityMode")
            item.set(qn("w:uri"), uri)
            item.set(qn("w:val"), plain(options["compatibility-mode"]))


def _child(parent, tag, *following):
    """Find or insert a Word property in schema order, including untyped nodes."""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    node = parent.find(qn(tag))
    if node is None:
        node = OxmlElement(tag)
        successors = {qn(name) for name in following}
        sibling = next((c for c in parent if c.tag in successors), None)
        if sibling is None:
            parent.append(node)
        else:
            sibling.addprevious(node)
    return node


def _document_defaults(doc, node):
    """Set fallback fonts and languages independently of the Normal style."""
    from docx.oxml.ns import qn

    fields = {'font-latin': ('w:rFonts', ('ascii', 'hAnsi', 'cs')),
              'font-east-asian': ('w:rFonts', ('eastAsia',)),
              'language': ('w:lang', ('val',)), 'language-east-asian': ('w:lang', ('eastAsia',))}
    options = mapping(node, 'docx.defaults', set(fields) | {'reset'})
    defaults = _child(doc.styles.element, 'w:docDefaults', 'w:latentStyles', 'w:style')
    if 'reset' in options:
        if options['reset']['t'] != 'MetaBool':
            raise ValueError('docx.defaults.reset must be true or false')
        if options['reset']['c']:
            defaults.clear()
    run = _child(_child(defaults, 'w:rPrDefault', 'w:pPrDefault'), 'w:rPr')
    for key, value in options.items():
        if key == 'reset':
            continue
        tag, attrs = fields[key]
        text = text_value(value, 'docx.defaults.' + key, nonempty=True)
        prop = _child(run, tag)
        if tag == 'w:rFonts':
            run.insert(0, prop)
        for attr in attrs:
            if tag == 'w:rFonts':
                prop.attrib.pop(qn('w:' + attr + ('theme' if attr == 'cs' else 'Theme')), None)
            prop.set(qn('w:' + attr), text)


def _complete_paper(section):
    """Make Word's implicit paper and margins visible to Pandoc in the private reference."""
    from docx.shared import Inches

    # Word supplies each missing axis independently, even with w:orient="landscape".
    changed = False
    for field, inches in (('page_width', 8.5), ('page_height', 11),
                          ('top_margin', 1), ('bottom_margin', 1),
                          ('left_margin', 1.25), ('right_margin', 1.25)):
        if getattr(section, field) is None:
            setattr(section, field, Inches(inches))
            changed = True
    return changed


def _paper_geometry(section, config, settings):
    """Apply the entry overrides before measuring inherited Word margins and gutter."""
    from docx.shared import Cm

    if 'page-size' in config:
        section.page_width, section.page_height = map(Cm, page_size(config['page-size']))
    mirror = None
    if 'margin-cm' in config:
        margins, mirror = paper_margins(config['margin-cm'])
        section.top_margin, section.bottom_margin, section.left_margin, section.right_margin = map(Cm, margins)
    width, height = printable_area(section, settings)
    if any(value is not None and value <= 0 for value in (width, height)):
        field = 'docx.margin-cm' if 'margin-cm' in config else 'docx.reference-doc'
        raise DiagnosticError('invalid_docx_option', 'Page margins and gutter leave no printable area',
                              field=field, stage='writer',
                              hint='Check the paper size, margins and gutter in the reference document and overrides.')
    return width, height, mirror


def _paper_reference(reference, config, work):
    """Adjust only document.xml in a private copy. Keep the template and its other parts intact."""
    from docx.oxml import parse_xml
    from docx.oxml.ns import qn
    from lxml import etree

    paper = work / 'paper.docx'
    source = reference if reference else BytesIO(_bundled_data('reference.docx', work))
    part = 'word/document.xml'
    try:
        with ZipFile(source) as archive:
            document = parse_xml(archive.read(part))
            if (document.tag != qn('w:document') or document.body is None
                    or document.getroottree().docinfo.doctype):
                raise ValueError('expected a Word document body')
            document.body.get_or_add_sectPr()
            # Pandoc uses the first reference section to size content and emits
            # its properties as the final body section in the generated document.
            section = document.sectPr_lst[0]
            settings = None
            if section.gutter and 'word/settings.xml' in archive.namelist():
                settings = parse_xml(archive.read('word/settings.xml'))
                if settings.tag != qn('w:settings') or settings.getroottree().docinfo.doctype:
                    raise ValueError('expected Word document settings')
            completed = _complete_paper(section)
            width, height, _ = _paper_geometry(section, config, settings)
            restore = None
            if section.gutter:
                # Pandoc subtracts the margins but ignores the gutter. Temporarily
                # reduce the paper size, then restore it before Write and Layout.
                restore = section.page_width, section.page_height
                if width is not None:
                    section.page_width = width + section.left_margin + section.right_margin
                if height is not None:
                    section.page_height = height + abs(section.top_margin) + abs(section.bottom_margin)
            if not completed and not restore and not {'page-size', 'margin-cm'}.intersection(config):
                return reference, None
            updated = etree.tostring(document, encoding='UTF-8', xml_declaration=True, standalone=True)
            data = _replace_parts(archive, {part: updated}, transient=True)
    except DiagnosticError:
        raise
    except (BadZipFile, KeyError, ValueError, etree.XMLSyntaxError, OSError) as exc:
        raise DiagnosticError('invalid_resource', f'Cannot prepare Word reference {reference or "document"}: {exc}',
                              stage='writer', field='docx.reference-doc') from exc
    paper.write_bytes(data)
    return paper, restore


def _page_layout(doc, config):
    from docx.oxml.ns import qn
    from docx.shared import Cm

    mirror = None
    for section in doc.sections:
        _, _, mirror = _paper_geometry(section, config, doc.settings.element)
    if mirror is not None:
        setting = _child(doc.settings.element, 'w:mirrorMargins', 'w:alignBordersAndEdges',
                         'w:bordersDoNotSurroundHeader', 'w:bordersDoNotSurroundFooter', 'w:gutterAtTop',
                         'w:proofState', 'w:attachedTemplate', 'w:trackRevisions', 'w:defaultTabStop', 'w:compat')
        setting.set(qn('w:val'), '1' if mirror else '0')
    if 'compress-images' in config:
        compress = compress_images(config['compress-images'])
        setting = _child(doc.settings.element, 'w:doNotAutoCompressPictures',
                         'w:shapeDefaults', 'w:decimalSymbol', 'w:listSeparator')
        setting.set(qn('w:val'), '0' if compress else '1')
    if 'defaults' in config:
        _document_defaults(doc, config['defaults'])
    for key, attr in (('header-distance-cm', 'header_distance'), ('footer-distance-cm', 'footer_distance')):
        if key in config:
            distance = Cm(numeric(config[key], 'docx.' + key, zero=True))
            for section in doc.sections:
                setattr(section, attr, distance)
    if 'grid' in config:
        options = mapping(config['grid'], 'docx.grid', {'type', 'line-pitch-pt'})
        kind = text_value(options['type'], 'docx.grid.type') if 'type' in options else 'lines'
        if kind not in {'default', 'lines', 'linesAndChars', 'snapToChars'}:
            raise ValueError('docx.grid.type must be default, lines, linesAndChars or snapToChars')
        for section in doc.sections:
            grid = _child(section._sectPr, 'w:docGrid', 'w:printerSettings', 'w:sectPrChange')
            grid.set(qn('w:type'), kind)
            if 'line-pitch-pt' in options:
                pitch = round(20 * positive(options['line-pitch-pt'], 'docx.grid.line-pitch-pt'))
                if not pitch:
                    raise ValueError('docx.grid.line-pitch-pt must be at least one twip')
                grid.set(qn('w:linePitch'), str(pitch))


def _apply_style_typography(style, options, where):
    from docx.enum.text import WD_TAB_ALIGNMENT, WD_TAB_LEADER
    from docx.oxml.ns import qn
    from docx.shared import Twips

    values = style_typography({key: from_meta(options[key]) for key in
                               ('type', 'letter-spacing-pt', 'small-caps', 'tab-stops') if key in options}, where)
    if 'letter-spacing-pt' in values:
        spacing = _child(style.element.get_or_add_rPr(), 'w:spacing', 'w:w', 'w:kern', 'w:position', 'w:sz',
                         'w:szCs', 'w:highlight', 'w:u', 'w:vertAlign', 'w:lang')
        spacing.set(qn('w:val'), str(values['letter-spacing-pt']))
    if 'small-caps' in values:
        if values['small-caps']:
            style.font.all_caps = False
        style.font.small_caps = values['small-caps']
    if 'tab-stops' in values:
        tabs = style.paragraph_format.tab_stops
        tabs.clear_all()
        for position, (align, leader) in values['tab-stops']:
            tabs.add_tab_stop(Twips(position), WD_TAB_ALIGNMENT[align], WD_TAB_LEADER[leader])


def style_document(doc, config) -> dict[str, int]:
    from docx.enum.style import WD_STYLE_TYPE
    from docx.enum.text import WD_PARAGRAPH_ALIGNMENT
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt, RGBColor

    _page_layout(doc, config)
    if "styles" not in config:
        return {}
    row_minimums = {}
    styles = mapping(config["styles"], "docx.styles")
    font_options = {"kerning-pt", "font", "font-latin", "font-east-asian", "font-color", "size-pt", "bold",
                    "letter-spacing-pt", "small-caps"}
    paragraph_options = {"line-spacing", "line-spacing-pt", "alignment", "tab-stops", "space-before-pt", "space-after-pt",
                         "space-before-lines", "space-after-lines", "first-line-chars",
                         "page-break-before", "keep-with-next", "keep-together", "border-bottom-pt",
                         "left-indent-pt", "left-indent-chars", "hanging-indent-pt", "hanging-indent-chars"}
    paragraph_options.update({'outline-level', 'numbering', 'snap-to-grid', 'widow-control',
                              'border-bottom-space-pt'})
    for name, node in styles.items():
        where = f"docx.styles.{name}"
        options = mapping(node, where, font_options | paragraph_options | {"type", "table", "display-name", "retain-name-alias", "built-in", "inherit"})
        for flag in ('built-in', 'inherit'):
            if flag in options and options[flag]['t'] != 'MetaBool':
                raise ValueError(f'{where}.{flag} must be true or false')
        requested_type = None
        if "type" in options:
            kind = text_value(options["type"], where + ".type")
            types = {'paragraph': WD_STYLE_TYPE.PARAGRAPH, 'character': WD_STYLE_TYPE.CHARACTER,
                     'table': WD_STYLE_TYPE.TABLE}
            if kind not in types:
                raise ValueError(f"{where}.type: expected paragraph, character or table")
            requested_type = types[kind]
        try:
            style = doc.styles[name]
        except KeyError as exc:
            if options.keys() == {'display-name'}:
                continue
            if requested_type is None:
                raise ValueError(f"{where}: paragraph style does not exist in the generated DOCX; declare type to create it") from exc
            style = doc.styles.add_style(name, requested_type)
            if requested_type == WD_STYLE_TYPE.PARAGRAPH:
                style.base_style = doc.styles['Normal']
        if 'built-in' in options:
            if options['built-in']['c']:
                style.element.attrib.pop(qn('w:customStyle'), None)
            else:
                style.element.set(qn('w:customStyle'), '1')
        if 'inherit' in options and not options['inherit']['c']:
            style.base_style = None
        if style.type not in {WD_STYLE_TYPE.PARAGRAPH, WD_STYLE_TYPE.CHARACTER, WD_STYLE_TYPE.TABLE}:
            raise ValueError(f"{where}: expected a paragraph, character or table style")
        if requested_type is not None and style.type != requested_type:
            raise ValueError(f"{where}.type does not match the existing style")
        if 'table' in options:
            if style.type != WD_STYLE_TYPE.TABLE:
                raise ValueError(where + '.table requires a table style')
            minimum = table_style_properties(style, options['table'], where + '.table')
            if minimum is not None:
                row_minimums[style.style_id] = minimum
        if 'outline-level' in options:
            raw = text_value(options['outline-level'], where + '.outline-level')
            if raw == 'body':
                level = 9
            elif raw.isascii() and raw.isdecimal() and 1 <= int(raw) <= 9:
                level = int(raw) - 1
            else:
                raise ValueError(where + '.outline-level must be 1 to 9 or body')
            props = style.element.get_or_add_pPr()
            node = props.find(qn('w:outlineLvl'))
            if node is None:
                node = OxmlElement('w:outlineLvl')
                props.insert_element_before(node, 'w:divId', 'w:cnfStyle', 'w:rPr', 'w:sectPr', 'w:pPrChange')
            node.set(qn('w:val'), str(level))
        if 'numbering' in options:
            if options['numbering'] != {'t': 'MetaBool', 'c': False}:
                raise ValueError(where + '.numbering currently accepts false to suppress inherited numbering')
            props = style.element.get_or_add_pPr().get_or_add_numPr()
            props.get_or_add_numId().set(qn('w:val'), '0')
        if style.type == WD_STYLE_TYPE.CHARACTER and paragraph_options.intersection(options):
            raise ValueError(f"{where}: character styles cannot define paragraph layout")
        if "font" in options:
            font = text_value(options["font"], where + ".font")
            style.font.name = font
            fonts = style.element.get_or_add_rPr().rFonts
            for attr in list(fonts.attrib):
                if attr.lower().endswith("theme"):
                    del fonts.attrib[attr]
            for attr in ("eastAsia", "cs"):
                fonts.set(qn("w:" + attr), font)
        for key, attrs in (("font-latin", ("ascii", "hAnsi", "cs")), ("font-east-asian", ("eastAsia",))):
            if key in options:
                fonts = style.element.get_or_add_rPr().get_or_add_rFonts()
                for attr in attrs:
                    for old in list(fonts.attrib):
                        if old.rsplit('}', 1)[-1].lower() == attr.lower() + 'theme':
                            del fonts.attrib[old]
                    fonts.set(qn("w:" + attr), text_value(options[key], where + "." + key))
        if "font-color" in options:
            color_key = where + ".font-color"
            color = text_value(options["font-color"], color_key)
            if not re.fullmatch(r"#?[0-9A-Fa-f]{6}", color):
                raise ValueError(f"{color_key}: expected a six-digit hexadecimal RGB color")
            # Replacing the Word color node also clears its theme, tint and shade.
            style.font.color.rgb = RGBColor.from_string(color.removeprefix("#").upper())
        if 'kerning-pt' in options:
            size = numeric(options['kerning-pt'], where + '.kerning-pt', zero=True)
            kern = _child(style.element.get_or_add_rPr(), 'w:kern', 'w:sz', 'w:szCs', 'w:lang')
            kern.set(qn('w:val'), str(round(2 * size)))
        if "size-pt" in options:
            style.font.size = Pt(positive(options["size-pt"], where + ".size-pt"))
            # python-docx writes only w:sz. Override any stale complex-script
            # size as well, using the same half-point rounding as w:sz.
            props = style.element.get_or_add_rPr()
            size = props.find(qn("w:sz"))
            complex_size = props.find(qn("w:szCs"))
            if complex_size is None:
                complex_size = OxmlElement("w:szCs")
                size.addnext(complex_size)
            complex_size.set(qn("w:val"), size.get(qn("w:val")))
        if "bold" in options:
            if options["bold"]["t"] != "MetaBool":
                raise ValueError(f"{where}.bold must be true or false")
            style.font.bold = options["bold"]["c"]
        if options.keys() & {'letter-spacing-pt', 'small-caps', 'tab-stops'}:
            _apply_style_typography(style, options, where)
        if "line-spacing" in options:
            if "line-spacing-pt" in options:
                raise ValueError(f"{where}: specify line-spacing or line-spacing-pt, not both")
            style.paragraph_format.line_spacing = positive(options["line-spacing"], where + ".line-spacing")
        if "line-spacing-pt" in options:
            style.paragraph_format.line_spacing = Pt(positive(options["line-spacing-pt"], where + ".line-spacing-pt"))
        if "alignment" in options:
            align = text_value(options["alignment"], where + ".alignment").upper()
            if align not in {"LEFT", "CENTER", "RIGHT", "JUSTIFY"}:
                raise ValueError(f"{where}.alignment: expected left, center, right or justify")
            style.paragraph_format.alignment = WD_PARAGRAPH_ALIGNMENT[align]
        for edge in ('before', 'after'):
            point_key, line_key = f'space-{edge}-pt', f'space-{edge}-lines'
            if point_key in options and line_key in options:
                raise ValueError(f'{where}: specify {point_key} or {line_key}, not both')
            if point_key in options or line_key in options:
                spacing = style.element.get_or_add_pPr().get_or_add_spacing()
                spacing.attrib.pop(qn('w:' + edge + 'Autospacing'), None)
                spacing.attrib.pop(qn('w:' + edge + 'Lines'), None)
                if point_key in options:
                    setattr(style.paragraph_format, f'space_{edge}', Pt(numeric(options[point_key], where + '.' + point_key, zero=True)))
                else:
                    spacing.set(qn('w:' + edge), '0')
                    spacing.set(qn('w:' + edge + 'Lines'), str(round(100 * numeric(options[line_key], where + '.' + line_key, zero=True))))
        if 'first-line-chars' in options:
            if {'hanging-indent-pt', 'hanging-indent-chars'}.intersection(options):
                raise ValueError(f'{where}: specify first-line-chars or hanging-indent, not both')
            chars = numeric(options['first-line-chars'], where + '.first-line-chars', zero=True)
            indent = style.element.get_or_add_pPr().get_or_add_ind()
            for key in ('hanging', 'hangingChars'):
                indent.attrib.pop(qn('w:' + key), None)
            indent.set(qn('w:firstLineChars'), str(round(chars * 100)))
            inherited = style
            while inherited is not None and inherited.font.size is None:
                inherited = inherited.base_style
            if inherited is not None:
                indent.set(qn('w:firstLine'), str(round(chars * inherited.font.size.pt * 20)))
            else:
                indent.attrib.pop(qn('w:firstLine'), None)
        for kind, attribute in [('left', 'left'), ('hanging', 'hanging')]:
            points, chars_key = f'{kind}-indent-pt', f'{kind}-indent-chars'
            if points in options and chars_key in options:
                raise ValueError(f'{where}: specify {points} or {chars_key}, not both')
            if not {points, chars_key}.intersection(options):
                continue
            indent = style.element.get_or_add_pPr().get_or_add_ind()
            if kind == 'hanging':
                for key in ('firstLine', 'firstLineChars'):
                    indent.attrib.pop(qn('w:' + key), None)
            if points in options:
                indent.attrib.pop(qn('w:' + attribute + 'Chars'), None)
                indent.set(qn('w:' + attribute), str(round(20 * numeric(options[points], where + '.' + points, zero=True))))
            else:
                chars = numeric(options[chars_key], where + '.' + chars_key, zero=True)
                indent.set(qn('w:' + attribute + 'Chars'), str(round(100 * chars)))
                inherited = style
                while inherited is not None and inherited.font.size is None:
                    inherited = inherited.base_style
                if inherited is not None:
                    indent.set(qn('w:' + attribute), str(round(chars * inherited.font.size.pt * 20)))
                else:
                    indent.attrib.pop(qn('w:' + attribute), None)
        if 'snap-to-grid' in options:
            value = options['snap-to-grid']
            if value['t'] != 'MetaBool':
                raise ValueError(f'{where}.snap-to-grid must be true or false')
            _child(style.element.get_or_add_pPr(), 'w:snapToGrid', 'w:spacing', 'w:ind', 'w:jc',
                   'w:outlineLvl').set(qn('w:val'), '1' if value['c'] else '0')
        if 'border-bottom-space-pt' in options and 'border-bottom-pt' not in options:
            raise ValueError(f'{where}.border-bottom-space-pt requires border-bottom-pt')
        if 'border-bottom-pt' in options:
            width = numeric(options['border-bottom-pt'], where + '.border-bottom-pt', zero=True)
            ppr = style.element.get_or_add_pPr()
            borders = ppr.find(qn('w:pBdr'))
            if borders is None:
                borders = OxmlElement('w:pBdr')
                ppr.insert_element_before(borders, 'w:shd', 'w:tabs', 'w:spacing', 'w:ind', 'w:jc', 'w:rPr')
            bottom = borders.find(qn('w:bottom'))
            if bottom is None:
                bottom = OxmlElement('w:bottom'); borders.append(bottom)
            bottom.set(qn('w:val'), 'nil' if width == 0 else 'single')
            bottom.set(qn('w:sz'), str(round(width * 8)))
            bottom.set(qn('w:color'), 'auto')
            if 'border-bottom-space-pt' in options:
                space = numeric(options['border-bottom-space-pt'], where + '.border-bottom-space-pt', zero=True)
                if not space.is_integer() or space > 31:
                    raise ValueError(f'{where}.border-bottom-space-pt must be an integer from 0 to 31')
                bottom.set(qn('w:space'), str(int(space)))
        for key, attr in [('widow-control', 'widow_control'), ('page-break-before', 'page_break_before'), ('keep-with-next', 'keep_with_next'), ('keep-together', 'keep_together')]:
            if key in options:
                if options[key]['t'] != 'MetaBool':
                    raise ValueError(f'{where}.{key} must be true or false')
                setattr(style.paragraph_format, attr, options[key]['c'])
    return row_minimums


def table_row_min_heights(doc, heights: dict[str, int]):
    """Set a configurable minimum on data rows; repeating headers remain automatic."""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    if not heights:
        return
    # Rules may rename or delete styles. A table can still refer to a deleted ID.
    active_ids = heights.keys() & doc.styles.element.xpath('./w:style[@w:type="table"]/@w:styleId')
    for table in doc._element.body.xpath('.//w:tbl'):
        style_id = table.xpath('string(./w:tblPr/w:tblStyle/@w:val)')
        if style_id not in active_ids:
            continue
        for row in table.xpath('./w:tr'):
            header = row.xpath('./w:trPr/w:tblHeader')
            if header and header[0].get(qn('w:val')) not in {'0', 'false', 'off'}:
                continue
            props = row.get_or_add_trPr()
            # Row-level formatting from the source or a renderer wins over style defaults.
            height = props.find(qn('w:trHeight'))
            if height is None:
                height = OxmlElement('w:trHeight')
                props.insert_element_before(height, 'w:tblHeader', 'w:tblCellSpacing', 'w:jc', 'w:hidden',
                                            'w:ins', 'w:del', 'w:trPrChange')
            elif height.get(qn('w:val')) is not None or height.get(qn('w:hRule')) == 'auto':
                continue
            # python-docx leaves an empty element after a reset. Only auto
            # specifies a height policy without a numeric value.
            height.set(qn('w:val'), str(heights[style_id]))
            height.set(qn('w:hRule'), 'atLeast')


def prepare_document(data, config, *, reference_size=None):
    try:
        from docx import Document
    except ImportError as exc:
        raise ValueError("Configured DOCX output requires python-docx>=1.1 in this Python environment") from exc
    from docx.oxml.ns import qn

    doc = Document(BytesIO(data))
    if reference_size is not None:
        last = doc.sections[-1]
        last.page_width, last.page_height = reference_size
    row_minimums = style_document(doc, config)
    # Raw OpenXML blocks may name styles instead of relying on reference-specific
    # IDs. Resolve only values that are not already valid style identifiers.
    style_ids = {style.style_id for style in doc.styles}
    style_names = {style.name: style.style_id for style in doc.styles}
    for node in doc._element.body.xpath('.//w:pStyle | .//w:rStyle | .//w:tblStyle'):
        value = node.get(qn('w:val'))
        if value not in style_ids and value in style_names:
            node.set(qn('w:val'), style_names[value])
    return doc, row_minimums


def _split_before(element, section, new_page):
    from docx.enum.section import WD_SECTION
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    completed = section._sectPr.clone()
    # Keep a real paragraph end after content. A section break on
    # a justified content paragraph can stretch its final line.
    # Use a minimal neutral carrier rather than inheriting body
    # spacing, indents or page-break/keep-with-next settings.
    separator = OxmlElement("w:p")
    props = separator.get_or_add_pPr()
    for name in ('keepNext', 'keepLines', 'pageBreakBefore'):
        item = OxmlElement('w:' + name); item.set(qn('w:val'), '0'); props.append(item)
    spacing = OxmlElement('w:spacing')
    for name, value in (('before', '0'), ('after', '0'), ('line', '20'), ('lineRule', 'exact')):
        spacing.set(qn('w:' + name), value)
    props.append(spacing)
    ind = OxmlElement('w:ind')
    for name in ('firstLine', 'firstLineChars', 'left', 'leftChars', 'right', 'rightChars'):
        ind.set(qn('w:' + name), '0')
    props.append(ind)
    align = OxmlElement('w:jc'); align.set(qn('w:val'), 'left'); props.append(align)
    run_props = OxmlElement('w:rPr')
    for name in ('sz', 'szCs'):
        size = OxmlElement('w:' + name); size.set(qn('w:val'), '2'); run_props.append(size)
    props.append(run_props)
    separator.set_sectPr(completed)
    element.addprevious(separator)
    for ref in section._sectPr.xpath("w:headerReference | w:footerReference"):
        section._sectPr.remove(ref)
    section.start_type = WD_SECTION.NEW_PAGE if new_page else WD_SECTION.CONTINUOUS


def _new_page_between(previous, current):
    # Compare the actual neighbours. An empty range between them contributes no break.
    left, right = set(previous.marked_regions()), set(current.marked_regions())
    return (any(r.frame.section_mark.page_break in ('after', 'all') for r in left - right) or
            any(r.frame.section_mark.page_break in ('before', 'all') for r in right - left))


def build_sections(doc, tracking):
    """Resolve adjacent requests at the next content block, never at document edges."""
    from docx.oxml.ns import qn

    sections = iter(list(doc.sections))
    section = next(sections)
    current, boundaries = tracking.plan.initial, tracking.boundaries
    consumed = set()
    created = False
    mapping = []
    body = doc._element.body
    has_content = False
    target = None
    # Pandoc can place several bookmark starts beside, rather than inside, the
    # first paragraph/table. Only ranges opened after the pending boundary
    # and still open at the first block belong on the new side of the break.
    leading_bookmarks = {}
    for element in list(body):
        if element.tag == qn("w:p"):
            marker = "".join(element.xpath("./w:r/w:t/text()"))
            if marker in boundaries:
                if marker in consumed:
                    raise ValueError("Duplicated a section or page boundary")
                consumed.add(marker)
                target = boundaries[marker]
                body.remove(element)
                continue
        if element.tag not in {qn("w:p"), qn("w:tbl"), qn("w:sdt")}:
            if target is not None:
                if element.tag == qn("w:bookmarkStart"):
                    leading_bookmarks[element.get(qn("w:id"))] = element
                elif element.tag == qn("w:bookmarkEnd"):
                    leading_bookmarks.pop(element.get(qn("w:id")), None)
            continue
        native_break = element.tag == qn("w:p") and element.xpath("./w:pPr/w:sectPr")
        # A paragraph containing only section properties ends the preceding content.
        # Keep the pending range for the first block after that native boundary.
        if target is not None and not (native_break and len(element) == 1):
            if has_content and tracking.plan.requires_break(current, target):
                mapping.append((current, created))
                anchor = next(iter(leading_bookmarks.values()), element)
                _split_before(anchor, section, _new_page_between(current, target))
                created = True
            current, target = target, None
        leading_bookmarks.clear()
        if native_break:
            mapping.append((current, created))
            section = next(sections)
            created = False
            has_content = False
        else:
            has_content = True
    if len(consumed) != len(boundaries):
        raise ValueError("DOCX writer lost a requested section or page boundary")
    mapping.append((current, created))
    return [(section, boundary, created)
            for section, (boundary, created) in zip(doc.sections, mapping, strict=True)]


def finish_document(doc, config, display_style_ids):
    if "typography" in config:
        apply_typography(doc, config["typography"])
    apply_style_display_names(doc, config, {} if display_style_ids is None else display_style_ids)
    output = BytesIO()
    doc.save(output)
    return output.getvalue()


def _writer_error(message, *, path=None, field=None, event=None):
    return DiagnosticError('pandoc_conversion_failed', message, stage='writer', path=path,
                           field=field, pandoc_event=event,
                           hint='Check the indicated content and resources in the selected input.')


def _writer_locations(scopes):
    """Index only on a failed conversion. Repeated content can have multiple sources."""
    locations = {}
    if scopes is not None:
        for frame in scopes.frames.values():
            if frame.kind == 'Math':
                keys = [frame.contents[1]]
            elif frame.kind == 'Image':
                target = frame.contents[2][0]
                keys = [target, unquote(target)]
                # Write rules can keep the original URL in the scope index.
                if (name := local_resource_path(target, image=True)) and Path(name).is_absolute():
                    keys.extend((name, image_target(Path(name))))
            elif frame.kind == 'Cite':
                keys = [c.get('citationId') for c in frame.contents[0]]
            else:
                continue
            for key in keys:
                locations.setdefault((frame.kind, key), set()).add(frame.path)
    return locations


def _writer_diagnostic(record, locations):
    event = record['type']
    message = record.get('message', '')
    field = key = None
    if event == 'CouldNotConvertTeXMath':
        field, key = 'Math', record.get('contents')
    elif event in ('CouldNotFetchResource', 'CouldNotConvertImage'):
        field, key = 'Image', record.get('path')
    elif event == 'CiteprocWarning':
        field = 'Cite'
        # Pandoc currently includes the unresolved key only in the message.
        if match := re.fullmatch(r'citation (.+) not found', message):
            key = match[1]
    paths = locations.get((field, key), set())
    path = next(iter(paths)) if len(paths) == 1 else None
    detail = ': '.join(str(s) for s in (event, key, message) if s)
    return _writer_error(detail, path=path, field=field, event=event)


def _bundled_data(name, work):
    """Read a Pandoc data file without starting a document conversion."""
    try:
        return pandoc([f'--print-default-data-file={name}'], work)
    except DiagnosticError:
        raise
    except ValueError as error:
        raise _writer_error(str(error) or f'Cannot load Pandoc data file {name}') from error


def _pandoc_output(options, data, conversion_warnings, scopes):
    # Evaluate the machine-readable log just once. Only a failed optional PNG
    # fallback for an embedded SVG may pass through to picture validation.
    with TemporaryDirectory(prefix='typeast-writer-') as folder:
        # A restored entry may have no directory. Local inputs were resolved
        # against the entry before encoding, independent of this private cwd.
        work = Path(folder)
        log = work / 'pandoc.json'
        result = run_pandoc([*options, f'--log={log}'], work, data, fail_on_warnings=False, check=False)
        if result.returncode:
            message = pandoc_message(result.stderr)
            raise _writer_error(message or f'Pandoc exited with status {result.returncode}')
        try:
            records = json.loads(log.read_bytes())
        except (OSError, ValueError) as error:
            raise _writer_error('Cannot read the Pandoc conversion log.') from error
        if not isinstance(records, list) or any(
            not isinstance(item, dict) or not {'type', 'verbosity'} <= item.keys() for item in records
        ):
            raise _writer_error('Invalid Pandoc conversion log.')
    failures = []
    fallbacks = []
    for record in records:
        if record['verbosity'] != 'WARNING':
            continue
        if (conversion_warnings is not None and record['type'] == 'CouldNotConvertImage'
                and 'conversion from SVG failed' in record.get('message', '')):
            fallbacks.append(record['path'])
        else:
            failures.append(record)
    if failures:
        locations = _writer_locations(scopes)
        first, *others = [_writer_diagnostic(item, locations) for item in failures]
        first.related = tuple(others)
        raise first
    if conversion_warnings is not None:
        conversion_warnings.extend(fallbacks)
    return result.stdout


def _pandoc_filename(path: str) -> str:
    """Protect literal percent signs from Pandoc's URL decoding of local filenames."""
    return path.replace('%', '%25')


def pandoc_docx(tree, *, reference_doc=None, conversion_warnings=None, scopes=None):
    options = ["-f", "json", "-t", "docx", "--citeproc", "-o", "-"]
    if reference_doc is not None:
        options.append(f"--reference-doc={_pandoc_filename(str(reference_doc))}")
    data = json.dumps(tree).encode()
    try:
        return _pandoc_output(options, data, conversion_warnings, scopes)
    except DiagnosticError as exc:
        # Some Pandoc distributions ship zh-Hans/Hant but only try the
        # geographical tag and zh.yaml for regional Chinese documents.
        if not any(item.pandoc_event == 'CouldNotLoadTranslations' and 'translations/zh.yaml not found' in item.message
                   for item in (exc, *exc.related)):
            raise
        tag = plain(tree["meta"].get("lang")).lower().split("-")
        if tag[0] != "zh":
            raise
    traditional = "hant" in tag or ("hans" not in tag and bool({"tw", "hk", "mo"}.intersection(tag)))
    script = "zh-Hant" if traditional else "zh-Hans"
    with TemporaryDirectory(prefix="pandoc-locale-") as folder:
        translations = Path(folder) / "translations"
        translations.mkdir()
        alias = _bundled_data(f"translations/{script}.yaml", Path(folder))
        (translations / "zh.yaml").write_bytes(alias)
        return _pandoc_output([*options, f"--data-dir={folder}"], data, conversion_warnings, scopes)


def rebase_docx_links(data, directory, base):
    """Relocate a retained copy without repeating rules or post-render hooks."""
    from lxml import etree

    if directory == base:
        return data
    with ZipFile(BytesIO(data)) as source:
        updates = {}
        for name in source.namelist():
            if not name.endswith('.rels'):
                continue
            root = etree.fromstring(source.read(name), etree.XMLParser(resolve_entities=False, no_network=True))
            changed = False
            for rel in root:
                if rel.get('TargetMode') != 'External' or not rel.get('Type', '').endswith('/hyperlink'):
                    continue
                target = rel.get('Target', '')
                new_target = relative_target(target, directory, base)
                if new_target != target:
                    rel.set('Target', new_target)
                    changed = True
            if changed:
                updates[name] = etree.tostring(root, encoding='UTF-8', xml_declaration=True, standalone=True)
        return _replace_parts(source, updates) if updates else data


def _replace_parts(source, updates, *, transient=False):
    result = BytesIO()
    with ZipFile(result, 'w') as output:
        for item in source.infolist():
            content = updates[item.filename] if item.filename in updates else source.read(item)
            # python-docx will compress a transient package again after layout.
            output.writestr(item, content, compress_type=ZIP_STORED if transient else None)
        for name in updates.keys() - set(source.namelist()):
            output.writestr(name, updates[name])
    return result.getvalue()


def _normalize_properties(archive, paths, mappings, updates):
    """Remove empty mapping placeholders and restore the author's citation paths."""
    from lxml import etree

    from .docx_validation import read_xml_part

    part = 'docProps/custom.xml'
    if part not in archive.namelist():
        return
    root = read_xml_part(archive, part)
    changed = False
    for prop in root.findall('{http://schemas.openxmlformats.org/officeDocument/2006/custom-properties}property'):
        value = prop.find('{http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes}lpwstr')
        if value is None:
            continue
        name = prop.get('name')
        if name in mappings and not value.text:
            root.remove(prop)
            changed = True
            continue
        key = (name, value.text)
        if key not in paths:
            continue
        original = paths[key]
        if original is None:
            # An explicit absolute input has no portable spelling to restore.
            root.remove(prop)
        else:
            value.text = original
        changed = True
    if changed:
        updates[part] = etree.tostring(root, encoding='UTF-8', xml_declaration=True, standalone=True)


def _normalize_docx(data, sources=(), *, citation_paths=None, mappings=(), path=None, transient=False,
                    trace=None, conversion_warnings=()):
    """Normalize Pandoc's properties and embedded pictures in one package pass."""
    from .docx_pictures import picture_updates

    try:
        with ZipFile(BytesIO(data)) as source:
            updates, issues = picture_updates(source, sources)
            if citation_paths or mappings:
                _normalize_properties(source, citation_paths or {}, mappings, updates)
            if trace is not None:
                for field, message in issues.items():
                    trace.warn('invalid_image', message, path=path, field=field,
                               hint='Check the image in Word and review the source file.')
                if conversion_warnings and not any(field.endswith('.svg') for field in issues):
                    trace.warn('invalid_image', 'Pandoc could not generate an SVG fallback image.',
                               path=path, field='Image', hint='Check the SVG in Word and the image converter.')
            return _replace_parts(source, updates, transient=transient) if updates else data
    except DiagnosticError as error:
        if path is not None:
            error.at(path)
        raise
    except (BadZipFile, EOFError) as error:
        raise DiagnosticError('invalid_docx', str(error), field='data', path=path) from error


def _writer_resources(tree, resource_base):
    """Give Pandoc the same local files as the snapshot, after Transform and tracking."""
    # Collect the actual targets for picture cleanup in the same traversal.
    sources = set()
    for _, _, target in nodes(tree, 'Image'):
        if name := local_resource_path(target[0], image=True):
            target[0] = image_target(Path(os.path.abspath(resource_base / name)))
        sources.add(target[0])
    meta = tree['meta']
    citation_paths = {}
    # Plain metadata paths are literal. Decode local file: URIs once before escaping for Pandoc.
    for key in CITATION_FILES:
        node = meta.get(key)
        if node is None:
            continue
        for value in node['c'] if node['t'] == 'MetaList' else [node]:
            name = plain(value)
            path = local_resource_path(name)
            if path:
                filename = _pandoc_filename(os.path.abspath(resource_base / path))
                # Keep the spelling before normalization, including ./, file: and literal % escapes.
                citation_paths[key, filename] = None if Path(path).anchor else name
                value.update(t='MetaString', c=filename)
    return sources, citation_paths


def _render_docx_from_ast(parsed, *, engine, output_dir, link_base=None):
    """Write the parsed document with the caller's configured pipeline."""
    source = parsed[0].path
    engine.display_style_ids = {}
    tree = engine._render_ast(parsed)
    plan = engine.layout_plan
    tracking = Tracking(engine)
    meta = tree["meta"]
    config = docx_options(meta, str(source), extra_keys=plan.docx_keys).copy()
    meta.pop("docx", None)
    reference_doc = None
    if "reference-doc" in config:
        name = text_value(config.pop("reference-doc"), "docx.reference-doc")
        reference_doc = (source.parent / (local_resource_path(name) or name)).resolve()
        if not reference_doc.is_file():
            raise DiagnosticError('invalid_resource', f'docx.reference-doc: file does not exist: {reference_doc}',
                                  stage='writer', field='docx.reference-doc', path=source,
                                  hint='Supply the reference document relative to the entry or use an absolute path.')
    if output_dir is not None:
        # Images are embedded from source.parent; hyperlinks live in the output package.
        rebase_resources(tree, link_base or source.parent, Path(output_dir).resolve(), kinds=("Link",))

    # Keep mappings available to Pandoc (notably citeproc) and to extensions.
    mappings = {name for name, node in meta.items() if node['t'] == 'MetaMap'}
    tree = tracking.encode(tree)
    sources, citation_paths = _writer_resources(tree, source.parent)
    conversion_warnings = []

    def generate(reference):
        return pandoc_docx(tree, reference_doc=reference, conversion_warnings=conversion_warnings, scopes=engine.scopes)

    engine.notify("Pandoc: generate DOCX and embed resources")
    reference_size = None
    try:
        # A Layout may add native tables. Give it the same dimensions Pandoc used for images.
        if reference_doc is not None or plan.scopes or {'page-size', 'margin-cm'}.intersection(config):
            with TemporaryDirectory(prefix='typeast-paper-') as directory:
                reference, reference_size = _paper_reference(reference_doc, config, Path(directory))
                data = generate(reference)
        else:
            data = generate(None)
    except DiagnosticError as error:
        for item in (error, *error.related):
            item.at(source)
        raise
    except OSError as error:
        raise _writer_error(str(error), path=source) from error

    needs_layout = bool(config or reference_size or plan.initial.scopes or tracking.boundaries or tracking.selected)
    data = _normalize_docx(data, sources, citation_paths=citation_paths, mappings=mappings, path=source,
                           transient=needs_layout, trace=engine.trace, conversion_warnings=conversion_warnings)
    if not needs_layout:
        return data
    engine.notify("Apply document styles and establish Word sections")
    doc, row_minimums = prepare_document(data, config, reference_size=reference_size)
    tracking.apply(doc)
    sections = build_sections(doc, tracking)
    engine.notify("Apply layouts")
    dispatch_layouts(doc, sections, plan)
    table_row_min_heights(doc, row_minimums)
    return finish_document(doc, config, engine.display_style_ids)
