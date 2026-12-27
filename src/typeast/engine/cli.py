"""Expand Markdown or render an editable DOCX with Pandoc."""
import argparse
import sys
from pathlib import Path

from . import RenderEngine, expanded_markdown, render_docx
from .arguments import add_assignments


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("-o", "--output", type=Path, required=True)
    parser.add_argument("--profile", help="Select an entry profile instead of build.profile")
    parser.add_argument("--extension", type=Path, action="append", default=[],
                        help="Python file or directory containing decorated extensions; repeatable")
    engine = RenderEngine()
    registry = None
    if '-h' in sys.argv or '--help' in sys.argv:
        probe = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
        probe.add_argument('--extension', type=Path, action='append', default=[])
        known, _ = probe.parse_known_args()
        engine.load_extensions(*known.extension)
        registry = engine.cli_options
    add_assignments(parser, sys.argv[1:], registry=registry)
    args = parser.parse_args()
    output = args.output.resolve()
    if output.suffix.lower() not in {".docx", ".md"} or output.exists():
        parser.error("Choose a new .docx or .md output file")
    try:
        engine.load_extensions(*args.extension)
        engine.skip_hooks = args.skip_hooks
        options = dict(engine=engine, profile=args.profile, overrides=args.overrides.resolve(engine.cli_options))
        if output.suffix.lower() == ".md":
            data = expanded_markdown(args.source, output.parent, **options)
        else:
            data = render_docx(args.source, output_dir=output.parent, **options)
        with output.open("xb") as stream:
            stream.write(data)
    except (ValueError, OSError, ImportError) as exc:
        parser.exit(1, f"Error: {exc}\n")


if __name__ == "__main__":
    main()
