"""Render to an editable DOCX with Pandoc. Apply optional Word layout after citeproc."""
from io import BytesIO
import json
import math
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from zipfile import ZIP_STORED, BadZipFile, ZipFile

from .pipeline import nodes, pandoc, rebase_resources, relative_target
from .diagnostics import DiagnosticError
from .docx_validation import validate_docx
from .layouts import LayoutPlan, dispatch_layouts
from .keep_together import apply_groups, mark_groups
from .metadata import metadata_mapping, metadata_text, plain


def mapping(node, where, keys=None):
    return metadata_mapping(node['c'] if node.get('t') == 'MetaMap' else None, where, keys)


def text_value(node, where, *, nonempty=False):
    value = plain(node) if node and node.get('t') in ('MetaString', 'MetaInlines') else None
    return metadata_text(value, where, nonempty=nonempty)


def docx_options(meta, where, *, defaults=None):
    """Validate document settings and the options owned by the installed defaults."""
    keys = {"styles", "margin-cm", "footer-distance-cm", "page-size", "header-distance-cm",
            "defaults", "grid", "compress-images", "reference-doc", "typography"}
    if defaults:
        keys.update(defaults.keys)
    options = mapping(meta["docx"], f"{where}: docx", keys) if "docx" in meta else {}
    if defaults:
        defaults.validate(meta, options, where)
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
            continue  # A display-only entry for an optional renderer style.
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


def table_style_properties(style, node, where):
    """Configure native Word table styles, independent of any document template."""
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
    if 'body-row-min-height-cm' in options:
        numeric(options['body-row-min-height-cm'], where + '.body-row-min-height-cm')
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


def _paper_geometry(doc, config):
    from docx.shared import Cm

    if 'page-size' in config:
        size = text_value(config['page-size'], 'docx.page-size').upper()
        sizes = {'A4': (21, 29.7), 'A3': (29.7, 42), 'LETTER': (21.59, 27.94)}
        if size not in sizes:
            raise ValueError('docx.page-size must be A4, A3 or Letter')
        for section in doc.sections:
            section.page_width, section.page_height = map(Cm, sizes[size])
    if 'margin-cm' in config:
        margin = Cm(positive(config['margin-cm'], 'docx.margin-cm'))
        for section in doc.sections:
            section.top_margin = section.bottom_margin = margin
            section.left_margin = section.right_margin = margin


def _page_layout(doc, config):
    from docx.oxml.ns import qn
    from docx.shared import Cm

    _paper_geometry(doc, config)
    if 'compress-images' in config:
        option = config['compress-images']
        if option['t'] != 'MetaBool':
            raise ValueError('docx.compress-images must be true or false')
        setting = _child(doc.settings.element, 'w:doNotAutoCompressPictures',
                         'w:shapeDefaults', 'w:decimalSymbol', 'w:listSeparator')
        setting.set(qn('w:val'), '0' if option['c'] else '1')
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


def style_document(doc, config):
    from docx.enum.style import WD_STYLE_TYPE
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt, RGBColor

    _page_layout(doc, config)
    if "styles" not in config:
        return
    styles = mapping(config["styles"], "docx.styles")
    font_options = {"kerning-pt", "font", "font-latin", "font-east-asian", "font-color", "size-pt", "bold"}
    paragraph_options = {"line-spacing", "line-spacing-pt", "alignment", "space-before-pt", "space-after-pt",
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
            table_style_properties(style, options['table'], where + '.table')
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
        if "bold" in options:
            if options["bold"]["t"] != "MetaBool":
                raise ValueError(f"{where}.bold must be true or false")
            style.font.bold = options["bold"]["c"]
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
            style.paragraph_format.alignment = WD_ALIGN_PARAGRAPH[align]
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


def table_row_min_heights(doc, config):
    """Set a configurable minimum on data rows; repeating headers remain automatic."""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    heights = {}
    for name, declaration in config.get('styles', {}).get('c', {}).items():
        options = declaration.get('c', {}).get('table', {}).get('c', {})
        if 'body-row-min-height-cm' in options:
            height = numeric(options['body-row-min-height-cm'],
                             'docx.styles.' + name + '.table.body-row-min-height-cm')
            heights[doc.styles[name].style_id] = round(height * 1440 / 2.54)
    for table in doc._element.body.xpath('.//w:tbl'):
        styles = table.xpath('./w:tblPr/w:tblStyle/@w:val')
        if not styles or styles[0] not in heights:
            continue
        for row in table.xpath('./w:tr'):
            header = row.xpath('./w:trPr/w:tblHeader')
            if header and header[0].get(qn('w:val')) not in {'0', 'false', 'off'}:
                continue
            props = row.get_or_add_trPr()
            for old in props.findall(qn('w:trHeight')):
                props.remove(old)
            height = OxmlElement('w:trHeight')
            height.set(qn('w:val'), str(heights[styles[0]]))
            height.set(qn('w:hRule'), 'atLeast')
            # Row height precedes repeating-header and cell-spacing properties.
            following = next((child for child in props if child.tag in {
                qn('w:tblHeader'), qn('w:tblCellSpacing'), qn('w:jc'), qn('w:hidden'),
                qn('w:ins'), qn('w:del'), qn('w:trPrChange')}), None)
            props.insert(list(props).index(following), height) if following is not None else props.append(height)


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


def table_header_rules(doc, config):
    """Draw header and subgroup rules without cutting vertically merged cells."""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    rules = {}
    for name, options in config.get('styles', {}).get('c', {}).items():
        table = options.get('c', {}).get('table', {}).get('c', {})
        if 'header-border-bottom-pt' in table:
            rules[doc.styles[name].style_id] = numeric(table['header-border-bottom-pt'],
                                                       'docx.styles.' + name + '.table.header-border-bottom-pt', zero=True)
    for table in doc._element.body.xpath('.//w:tbl'):
        selected = table.xpath('./w:tblPr/w:tblStyle/@w:val')
        if not selected or selected[0] not in rules:
            continue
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
        rule_width = rules[selected[0]]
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


def prepare_document(data, config):
    try:
        from docx import Document
    except ImportError as exc:
        raise ValueError("Configured DOCX output requires python-docx>=1.1 in this Python environment") from exc
    from docx.oxml.ns import qn

    doc = Document(BytesIO(data))
    style_document(doc, config)
    # Raw OpenXML blocks may name styles instead of relying on reference-specific
    # IDs. Resolve only values that are not already valid style identifiers.
    style_ids = {style.style_id for style in doc.styles}
    style_names = {style.name: style.style_id for style in doc.styles}
    for node in doc._element.body.xpath('.//w:pStyle | .//w:rStyle | .//w:tblStyle'):
        value = node.get(qn('w:val'))
        if value not in style_ids and value in style_names:
            node.set(qn('w:val'), style_names[value])
    table_header_rules(doc, config)
    table_row_min_heights(doc, config)
    return doc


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


def _page_before(element):
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    if element.tag == qn("w:p"):
        element.get_or_add_pPr().get_or_add_pageBreakBefore().val = True
    else:
        # A table or a content control cannot carry paragraph pagination.
        paragraph = OxmlElement("w:p")
        paragraph.add_r().add_br().set(qn("w:type"), "page")
        element.addprevious(paragraph)


def build_sections(doc, plan):
    """Resolve adjacent requests at the next content block, never at document edges."""
    from docx.oxml.ns import qn

    sections = iter(list(doc.sections))
    section = next(sections)
    current, boundaries = plan.initial, plan.boundaries
    consumed = set()
    created = False
    mapping = []
    body = doc._element.body
    previous = None
    target, new_page = None, False
    for element in list(body):
        if element.tag == qn("w:p"):
            marker = "".join(element.xpath("./w:r/w:t/text()"))
            if marker in boundaries:
                if marker in consumed:
                    raise ValueError("Renderer duplicated a section or page boundary")
                consumed.add(marker)
                request = boundaries[marker]
                if request.target is not None:
                    target = request.target
                new_page = new_page or request.new_page
                body.remove(element)
                continue
        if element.tag not in {qn("w:p"), qn("w:tbl"), qn("w:sdt")}:
            continue
        if target is not None:
            if previous is not None:
                mapping.append((current, created))
                _split_before(element, section, new_page)
                created = True
            current = target
        elif new_page and previous is not None:
            _page_before(element)
        target, new_page = None, False
        if element.tag == qn("w:p") and element.xpath("./w:pPr/w:sectPr"):
            mapping.append((current, created))
            section = next(sections)
            created = False
            previous = None
        else:
            previous = element
    if len(consumed) != len(boundaries):
        raise ValueError("DOCX writer lost a requested section or page boundary")
    mapping.append((current, created))
    return [(section, boundary, created)
            for section, (boundary, created) in zip(doc.sections, mapping, strict=True)]


def finish_document(doc, config, keep_groups, display_style_ids):
    apply_groups(doc, keep_groups)
    if "typography" in config:
        apply_typography(doc, config["typography"])
    apply_style_display_names(doc, config, {} if display_style_ids is None else display_style_ids)
    output = BytesIO()
    doc.save(output)
    return output.getvalue()


def _pandoc_output(options, directory, data, conversion_warnings):
    try:
        return pandoc(options, directory, data)
    except ValueError as error:
        # Pandoc can embed the original SVG even if its optional PNG fallback
        # fails. Keep the normal strict policy for every other Pandoc warning.
        if conversion_warnings is None or 'conversion from SVG failed' not in str(error):
            raise
        with TemporaryDirectory(prefix='typeast-image-') as folder:
            log = Path(folder) / 'pandoc.json'
            result = pandoc([*options, f'--log={log}'], directory, data, fail_on_warnings=False)
            records = json.loads(log.read_text(encoding='utf-8'))
            for record in records:
                if record['verbosity'] != 'WARNING':
                    continue
                if record['type'] != 'CouldNotConvertImage' or 'conversion from SVG failed' not in record['message']:
                    raise
                conversion_warnings.append(record['path'])
            return result


def pandoc_docx(tree, directory, *, reference_doc=None, conversion_warnings=None):
    options = ["-f", "json", "-t", "docx", "--citeproc", "-o", "-"]
    if reference_doc is not None:
        # A relative path also avoids treating a '#' in a shared parent folder
        # (for example a Windows sandbox temp root) as a URI fragment.
        try:
            reference_path = os.path.relpath(reference_doc, directory)
        except ValueError:  # Different Windows drives.
            reference_path = str(reference_doc)
        options.append(f"--reference-doc={reference_path}")
    data = json.dumps(tree).encode()
    try:
        return _pandoc_output(options, directory, data, conversion_warnings)
    except ValueError as exc:
        # Some Pandoc distributions ship zh-Hans/Hant but only try the
        # geographical tag and zh.yaml for regional Chinese documents.
        if "translations/zh.yaml not found" not in str(exc):
            raise
        tag = plain(tree["meta"].get("lang")).lower().split("-")
        if tag[0] != "zh":
            raise
    traditional = "hant" in tag or ("hans" not in tag and bool({"tw", "hk", "mo"}.intersection(tag)))
    script = "zh-Hant" if traditional else "zh-Hans"
    with TemporaryDirectory(prefix="pandoc-locale-") as folder:
        translations = Path(folder) / "translations"
        translations.mkdir()
        alias = pandoc([f"--print-default-data-file=translations/{script}.yaml"], directory)
        (translations / "zh.yaml").write_bytes(alias)
        return _pandoc_output([*options, f"--data-dir={folder}"], directory, data, conversion_warnings)


def render_docx(source, *, engine=None, output_dir=None, overrides=None, profile=None):
    """Return DOCX bytes. A caller may pass an engine with registered renderers."""
    source = Path(source).resolve()
    from . import RenderEngine

    engine = engine or RenderEngine()
    parsed = engine._parse_document(source, overrides=overrides, profile=profile)
    return validate_docx(_write_docx(parsed, engine, output_dir), path=source)


def _render_docx_from_ast(parsed, *, engine, output_dir, link_base):
    """Export an assembled Pandoc AST using the configured leaf renderers."""
    return _write_docx(parsed, engine, output_dir, link_base=link_base)


def rebase_docx_links(data, directory, base):
    """Relocate a retained copy without repeating renderers or post-render hooks."""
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


def _normalize_pictures(data, tree, *, path=None, transient=False, trace=None, conversion_warnings=()):
    """Check embedded media, repair footnote references and remove redundant descriptions."""
    from .docx_pictures import picture_updates

    sources = {target[0] for _, _, target in nodes(tree, 'Image')}
    try:
        with ZipFile(BytesIO(data)) as source:
            updates, issues = picture_updates(source, sources)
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


def _write_docx(parsed, engine, output_dir, *, link_base=None):
    root = parsed[0]
    source = root.path
    plan = LayoutPlan(parsed, engine)
    engine.display_style_ids = {}
    tree = engine._render_ast(parsed, wrap_part=plan.mark)
    keep_groups = mark_groups(tree)
    meta = tree["meta"]
    config = docx_options(meta, str(source), defaults=plan.defaults).copy()
    meta.pop("docx", None)
    meta.pop("layout", None)
    if plan.defaults:
        plan.defaults.configure(meta, config)
    reference_doc = None
    if "reference-doc" in config:
        reference_doc = (source.parent / text_value(config.pop("reference-doc"), "docx.reference-doc")).resolve()
        if not reference_doc.is_file():
            raise ValueError(f"docx.reference-doc: file does not exist: {reference_doc}")
    if output_dir is not None:
        # Images are embedded from source.parent; hyperlinks live in the output package.
        rebase_resources(tree, link_base or source.parent, Path(output_dir).resolve(), kinds=("Link",))

    conversion_warnings = []

    def generate(reference):
        return pandoc_docx(tree, source.parent, reference_doc=reference, conversion_warnings=conversion_warnings)

    engine.notify("Pandoc: generate DOCX and embed resources")
    if reference_doc is None and 'page-size' in config:
        # Pandoc fits pictures and tables to its input section *before* emitting
        # OOXML. Set the printable width in its own blank document up front.
        from docx import Document

        blank = Document(BytesIO(pandoc(["--print-default-data-file=reference.docx"], source.parent)))
        _paper_geometry(blank, config)
        with TemporaryDirectory(prefix='typeast-paper-') as directory:
            paper = Path(directory) / 'paper.docx'
            blank.save(paper)
            data = generate(paper)
    else:
        data = generate(reference_doc)
    needs_layout = bool(config or plan.initial.scopes or plan.boundaries or keep_groups)
    data = _normalize_pictures(data, tree, path=source, transient=needs_layout,
                               trace=engine.trace, conversion_warnings=conversion_warnings)
    if not needs_layout:
        return data
    engine.notify("Apply document styles and establish Word sections")
    doc = prepare_document(data, config)
    if plan.defaults:
        plan.defaults.prepare(doc, config)
    sections = build_sections(doc, plan)
    engine.notify("Apply layouts")
    dispatch_layouts(doc, sections, plan, config)
    return finish_document(doc, config, keep_groups, engine.display_style_ids)
