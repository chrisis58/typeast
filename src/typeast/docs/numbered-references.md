# Numbered references

**English** · [简体中文](numbered-references.zh-CN.md)

Enable `numbered-references` in the entry's `build.post-parse` queue. Give each figure, table or equation a unique Pandoc ID. Use `[](#energy)` for an automatic link label or `[the energy relation](#energy)` to keep your own words. The ID can be any name supported by the reader, with no required prefix.

```markdown
---
build:
  post-parse: [numbered-references]
---

Compare [](#setup) with [](#runs). See [](#energy).

![Test setup](assets/setup.png){#setup width=10cm}

| Run | Time (s) |
| --- | -------: |
| A   |        8 |

: Run times {#runs}

<div id="energy">

$$
E = mc^2
$$

</div>
```

The three links read “Figure 1”, “Table 1” and “Equation 1”. Each type has its own counter starting at 1 in document order. Set `lang: zh-CN` in the entry for “图 1”, “表 1” and “式 1”. Rebuild after reordering chapters to update the labels.

## How the hook recognizes a target

| Source | Pandoc structure |
| --- | --- |
| `![Setup](setup.png){#setup}` | A `Figure` owns the ID. The image inside it does not get a second number. An independently identified `Image` such as `![](setup.png){#setup}` also works. |
| `: Run times {#runs}` after a Markdown table | The ID belongs to the `Table`. Use `: {#runs}` to omit the caption. An HTML `<table id="runs">` works too. |
| `<div id="energy">` around a display equation | A `Div` contains one paragraph (`Para` or `Plain`) whose only inline is `Math(DisplayMath)`. A multi-line `aligned` or `cases` expression can still be one equation. |

For equations, **prefer the HTML Div** with a blank line on each side of the math. VS Code's built-in Markdown preview renders the math without showing the wrapper. Pandoc's fenced Div below produces the same AST. Use one spelling per target.

```markdown
::: {#energy}

$$
E = mc^2
$$

:::
```

The `.equation` class is optional. A different class, `renderer` or `layout` binding, inline math, extra text or a second formula keeps a Div out of the equation index. Objects without an ID stay unnumbered. The hook ignores HTML comments and leaves image alt text, captions, table cells and math source under the control of their renderers.

## Links and checks

- The hook sees the full document after [composition](compose.md). A reference can precede its target or live in another chapter. Repeated templates use the instance IDs and local links already resolved by the parser.
- Only empty local links to recognized objects receive text. Explicit labels keep their formatting. Links to headings, other existing anchors and external files keep their usual meaning.
- `typeast check manuscript/main.md` catches duplicate target IDs and empty local links to missing IDs. A labeled link can refer to an anchor a later renderer will create.
- The hook report records counts by kind in `targets`, matching links in `links` and automatic labels in `filled`. `RenderEngine.expand()` stops before this hook.

## Use the index in a renderer

The hook supplies numbers for reference links. The default [Markdown renderer](markdown.md) keeps captions and equation layout as authored. A custom renderer can typeset the same numbers next to the targets. For example, read the document-wide index inside the renderer.

```python
records = ctx.meta.inject("numbered-references", default=())
by_id = {item["id"]: item for item in records}
energy = by_id["energy"]  # kind = "equation", number = 1
```

The records are read-only and ordered by appearance. Reserve `provide.numbered-references` for the hook. IDs are values, so dots in an ID work as written. The hook generates ordinary Pandoc links with text fixed at build time. Renderers can choose their own Word fields, alignment and caption styles.
