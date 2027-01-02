# What is Typeast?

Typeast turns Markdown files into an editable Word document. Use it for a thesis, a research report or a technical specification. Keep text, figures and references with each chapter and set the typography and page layout once for the whole document.

## Why Typeast?

Suppose three people are writing a report. Each can work on a separate chapter. When the editor changes the spacing above headings, one change to the [shared styles](./styling-and-layout) applies to all three chapters. Reviewers can open the resulting DOCX in Word and edit the text and tables.

- **Reorder chapters** by moving links in a [single entry file](./writing-and-composition). The chapter files stay in place.
- **Keep references up to date** with [automatic numbering](/builtins/numbered-references) for figures, tables and equations. Pandoc formats citations from a bibliography.
- **Review changes together.** Authors and [AI agents](./working-with-agents) can compare Markdown revisions in Git. Reviewers who prefer Word can use a [marked copy](/builtins/git-review).

See how a [journal article](../examples/article) aligns equation numbers, a [library bid](../examples/tender) updates clause references and a [manual](../examples/manual) keeps captions with diagrams. For documents that change with each issue or reader, compare the [monthly reports](../examples/report) and [arithmetic booklets](../examples/exam).

## How does it work?

**Markdown → Pandoc AST → DOCX**

Typeast assembles your chapters into a structured representation of the document called an abstract syntax tree (AST). It preserves heading levels, table rows and cells. Typeast applies your project’s formatting rules and uses Pandoc to produce editable headings and tables in Word.

You can publish a DOCX with the built-in rules on Windows, macOS or Linux. Optional tasks such as [refreshing a table of contents in Word](/builtins/word-update) require Windows and desktop Word.

## Inside a workspace

In the [default workspace](./getting-started), `manuscript/main.md` lists the chapters in reading order.

```markdown
[Project overview](chapters/overview.md){.compose}

[Next steps](chapters/next-steps.md){.compose}
```

Edit the text in `manuscript/chapters/` and the shared styles in `manuscript/defaults.yml`. If you use uv, publish the entry from the workspace root.

```sh
uv run typeast publish manuscript/main.md
```

In `output/main.docx`, check that the reading group schedule appears in the first chapter and “Next steps” comes after it. The [build report](../reference/build-report) sits beside the document. Edits in Word do not sync back to Markdown automatically. Apply the changes you accept to the source files before publishing again.

## Next steps

- [Quick Start](./getting-started) walks you through setup and your first edit.
- [Writing and composition](./writing-and-composition) covers figures, tables, equations and citations.
- [Workspace and configuration](./workspace-and-config) explains how to share settings and switch between drafts and publication.
- If you need custom formatting, [build a plugin](../extending/plugin-tutorial).
