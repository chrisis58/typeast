# Markdown renderer

**English** · [简体中文](markdown.zh-CN.md)

The default `markdown` renderer returns the Pandoc blocks in `ctx.blocks` and supplies a running title when it has a section. The DOCX writer applies the document’s styles. For source syntax, file composition and Markdown-to-AST examples, see the [Composable Markdown parser](composable-markdown.md) or run `typeast inspect parsers composable-markdown`.

```markdown
---
renderer: markdown
header-title: Field notes
---

# Introduction

A paragraph with **emphasis**.
```

Omit `renderer: markdown` to use the default. In this example the heading stays “Introduction” and a layout can use “Field notes” in its header.

## What reaches the renderer

- The entry’s `post-parse` and `pre-render` hooks have run. Local image paths in the body are encoded absolute paths.
- Nested renderers run first. A parent receives their results in `ctx.blocks`. The default renderer preserves captions, image alt text, links and math.
- When [numbered-references](numbered-references.md) runs, empty reference links can already contain labels. A custom renderer can read `ctx.meta.inject("numbered-references", default=())` to put matching numbers beside captions or equations.

## Section output

When it owns or inherits a section, `markdown` calls `ctx.section.export("header-title", title)` for [page-layout](layout.md). A container without a section skips this step. Title selection tries nonempty text or numeric `header-title`, then `title`, the first rendered level-one heading, the first other heading and finally the filename stem. Structured titles remain available to Pandoc. Other renderers define their own outputs.

## Bind a renderer in the body

After registering `callout`, use a Pandoc Div.

```markdown
::: {#tip .note renderer="callout" kind="warning"}

Read this first.

:::
```

Inner bindings run first. Each parent receives the rendered children in `ctx.blocks` and string attributes such as `kind` through `ctx.meta.param("kind")`. The engine consumes `renderer` and keeps IDs, classes and other attributes. A Div with only `renderer` is replaced by its result. A class alone does not trigger dispatch.

### Lists, booleans and nested parameters

Put simple text in Div attributes. For richer values, make a `{.yaml .typeast-params}` code block the first direct child of a renderer-bound Div. The example requires the `callout` extension.

````markdown
::: {renderer="callout" level="warning"}

```{.yaml .typeast-params}
tags: [important, warning]
icon:
  name: alert
  size: 16
collapsible: true
```

Read this first.

:::
````

The renderer reads `level`, `tags`, `icon` and `collapsible` with `ctx.meta.param("level")` and the corresponding keys. Only the body reaches `ctx.blocks`. Each nested Div has its own parameters and leaves document metadata untouched.

A renderer can keep shared document fields such as `ctx.meta.get("title")` separate from its private defaults. For example, `params.renderer.note.level` supplies `ctx.meta.param("level")` in `note`. Local Div fields and child front matter take precedence for that occurrence. A local `params.renderer.note.level` is more specific still.

> **Only the entry's effective `build` settings control the build.** Div settings cannot change queues, output paths or read-only status. For example, set `build: {pre-render: [svg-rasterize]}` in entry front matter to enable SVG conversion.

- Editors use `.yaml` for syntax highlighting. The engine recognizes `.typeast-params` or a bare `typeast-params` fence label.
- Ordinary YAML examples, later code blocks and code in unbound Divs stay in the content.
- The top level must be a mapping. Use unique string keys at every level. Top-level keys cannot duplicate attributes. YAML aliases are unsupported here.
- Div attributes are strings. Put booleans such as `collapsible: true` in the parameter block. Quote identifiers to retain their spelling.

Use `typeast inspect renderers` to list names and `typeast check entry.md` to validate bindings and parameters.

### Shared subtree settings

````markdown
:::: {renderer="panel"}

```{.yaml .typeast-params}
provide:
  theme: {ink: blue}
```

::: {renderer="note"}
Note text
:::

::::
````

With `panel` and `note` registered, both can call `ctx.meta.inject("theme.ink", default="black")` to get `"blue"`. Siblings outside the panel are unaffected. Descendants can override selected fields with their own `provide`. This mapping stays outside `ctx.meta`. Only missing paths use the required default. Null and false values survive. Shared mappings are read-only and lists become tuples.

### Local profiles and source paths

Declare `profiles: {draft: {}}` on the entry and select `--profile draft`. The following binding switches `level` to `info` and `icon.size` to integer 12 while retaining `icon.name`. Lists replace earlier lists. Other bindings can omit `draft`.

````markdown
::: {renderer="callout" level="warning"}

```{.yaml .typeast-params}
icon: {name: alert, size: 16}
profiles:
  draft:
    level: info
    icon: {size: 12}
typeast:
  context:
    source: chapters/note.md
```

Note body

:::
````

Child front matter can also define `profiles.draft`. Each instance merges only its own parameters. Local `build` is ignored. Local profiles cannot switch parsers or renderers, load includes or nest profiles. Text stays literal, including Markdown. YAML numbers, booleans, lists, mappings and nulls retain their types.

Optional `typeast.context.source` sets `ctx.path` and the base for images and links. Here paths resolve under `chapters/` without reading `note.md`. Nested bindings inherit the parent's source or resolve an override relative to its directory. The engine consumes this field and exposes the result through `ctx.path`.
