"""Render a labeled note while preserving the Markdown blocks inside it."""

from typeast import (
    CliOption, LayoutContext, LayoutTarget, StyleSet, StyleSpec, TransformContext, WriteContext, renderer,
)

LABEL = StyleSpec(
    "Reading Note Label",
    kind="paragraph",
    options={"bold": True, "font-color": "174B67", "keep-with-next": True},
)
NOTE_STYLES = StyleSet("reading.notes", styles=(LABEL,))


@renderer.transform("Div.reading-note", name="reading-note", when="leave", styles=(NOTE_STYLES,),
                    summary="Add a styled label above a note.",
                    cli={"--note-label": CliOption("label", metavar="TEXT", help="Default reading note label")})
def add_label(ctx: TransformContext) -> None:
    """Use a reading-note Div with an optional text label."""
    fallback = ctx.meta.inject("reading.label", default="{% if cookiecutter.language == 'zh-CN' %}提示{% else %}Note{% endif %}")
    label = ctx.meta.param("label", fallback)
    if not isinstance(label, str) or not label.strip():
        raise ValueError(f"{ctx.path}: reading-note requires a nonempty label")
    title = {"t": "Para", "c": [{"t": "Str", "c": label.strip()}]}
    body = ctx.node["c"][1]
    ctx.report["body_blocks"] = len(body)
    body.insert(0, LABEL.wrap([title]))


@renderer.write("Div.reading-note > Para", name="note-body", summary="Indent each note paragraph.")
def format_body(ctx: WriteContext) -> None:
    from docx.shared import Pt
    from docx.text.paragraph import Paragraph

    paragraph = ctx.native
    if isinstance(paragraph, Paragraph):
        paragraph.paragraph_format.left_indent = Pt(12)


@renderer.layout("Div.reading-page", name="reading-header", writes=LayoutTarget.HEADER_CONTENT,
                 summary="Set the reading group header.")
def reading_header(ctx: LayoutContext) -> None:
    header = ctx.section.header
    header.is_linked_to_previous = False
    header.paragraphs[0].text = ctx.meta.param("text", "{% if cookiecutter.language == 'zh-CN' %}读书会{% else %}Book club{% endif %}")
