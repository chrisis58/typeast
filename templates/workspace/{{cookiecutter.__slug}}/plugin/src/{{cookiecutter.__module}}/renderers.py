"""Render a labeled note while preserving the Markdown blocks inside it."""

from typeast import StyleSet, StyleSpec, renderer

LABEL = StyleSpec(
    "Reading Note Label",
    kind="paragraph",
    options={"bold": True, "font-color": "174B67", "keep-with-next": True},
)
NOTE_STYLES = StyleSet("reading.notes", styles=(LABEL,))


@renderer("reading-note", styles=(NOTE_STYLES,), summary="Add a styled label above a note.")
def render_note(ctx):
    """Use a reading-note Div with an optional text label."""
    label = ctx.params.get("label", "{% if cookiecutter.language == 'zh-CN' %}提示{% else %}Note{% endif %}")
    if not isinstance(label, str) or not label.strip():
        raise ValueError(f"{ctx.path}: reading-note requires a nonempty label")
    title = {"t": "Para", "c": [{"t": "Str", "c": label.strip()}]}
    ctx.report["body_blocks"] = len(ctx.blocks)
    return [LABEL.wrap([title]), *ctx.blocks]
