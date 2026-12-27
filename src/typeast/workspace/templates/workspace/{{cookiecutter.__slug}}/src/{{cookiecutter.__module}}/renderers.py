"""Render a labeled note while preserving the Markdown blocks inside it."""

from typeast import CliOption, StyleSet, StyleSpec, renderer

LABEL = StyleSpec(
    "Reading Note Label",
    kind="paragraph",
    options={"bold": True, "font-color": "174B67", "keep-with-next": True},
)
NOTE_STYLES = StyleSet("reading.notes", styles=(LABEL,))


@renderer("reading-note", styles=(NOTE_STYLES,), summary="Add a styled label above a note.",
          cli={"--note-label": CliOption("label", metavar="TEXT", help="Default reading note label")})
def render_note(ctx):
    """Use a reading-note Div with an optional text label."""
    fallback = ctx.meta.inject("reading.label", default="{% if cookiecutter.language == 'zh-CN' %}提示{% else %}Note{% endif %}")
    label = ctx.meta.param("label", fallback)
    if not isinstance(label, str) or not label.strip():
        raise ValueError(f"{ctx.path}: reading-note requires a nonempty label")
    title = {"t": "Para", "c": [{"t": "Str", "c": label.strip()}]}
    ctx.report["body_blocks"] = len(ctx.blocks)
    return [LABEL.wrap([title]), *ctx.blocks]
