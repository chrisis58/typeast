"""Optional actions on a successfully published DOCX."""
from pathlib import Path
from tempfile import TemporaryDirectory

from typeast import PostPublishResult, hook


@hook.post_publish('export-pdf', requires_word=True,
                   summary='Export the published DOCX as a PDF using desktop Word.',
                   docs='typeast::docs/export-pdf.md')
def export_pdf(ctx):
    """Publish the PDF only after Word has finished writing it."""
    from typeast.workspace.word import export_pdf_with_word

    target = ctx.docx.with_suffix('.pdf')
    with TemporaryDirectory(dir=target.parent, prefix='.typeast-pdf-') as folder:
        staged = Path(folder) / 'document.pdf'
        export_pdf_with_word(ctx.docx, staged, progress=ctx.log.info, report=ctx.report)
        with staged.open('rb') as stream:
            if stream.read(5) != b'%PDF-':
                raise RuntimeError(f'Word did not produce a PDF for {ctx.docx}')
        try:
            staged.replace(target)
        except PermissionError as error:
            raise PermissionError(f'Cannot replace PDF (open or read-only): {target}') from error
    return PostPublishResult('Exported PDF with Word', (target,))


@hook.post_publish('open-output', docs='typeast::docs/output.md')
def open_published_output(ctx):
    """Open the published file using its actual output path."""
    from typeast.workspace.open_output import open_path

    try:
        open_path(ctx.docx)
    except OSError as error:
        raise OSError(f'Could not open the built document at {ctx.docx}: {error}') from error
    return PostPublishResult('Requested to open the published DOCX')
