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

The `.equation` class is optional. Other classes, inline math, extra text or a second formula keep a Div out of the equation index. Objects without an ID stay unnumbered. The hook leaves image alt text and math source alone. It fills eligible links even inside captions and table cells. It does not prepend numbers to captions or equations.

## Links and checks

- The hook sees the full document after [composition](compose.md). A reference can precede its target or live in another chapter. Repeated templates use the instance IDs and local links already resolved by the parser.
- Only empty local links to recognized objects receive text. Explicit labels keep their formatting. Links to headings, other existing anchors and external files keep their usual meaning.
- With `numbered-references` enabled in `build.post-parse`, `typeast parse manuscript/main.md` catches target ID collisions (`duplicate_reference`) and empty local links to missing IDs (`unknown_reference`). A labeled link can refer to an anchor a later Transform rule will create.
- The hook report records counts by kind in `targets`, matching links in `links` and automatic labels in `filled`. `RenderEngine.parse()` stops before this hook.

## Use the index in a rule

The full snapshot preserves the link labels and `provide.numbered-references` index from `post-parse`. Rendering can reuse both on resume. A Renderer can read the index in Transform to number matching figures and tables, then use Write to style their captions in Word.

```python
records = ctx.meta.inject("numbered-references", default=())
by_id = {item["id"]: item for item in records}
energy = by_id["energy"]  # kind = "equation", number = 1
```

The records are read-only and ordered by appearance. The hook numbers the tree it sees at its position in `post-parse`. Run any hook that reorders targets before it. Later Transform edits do not rebuild the index. Reserve `provide.numbered-references` for the hook. A conflicting value raises `reference_conflict`. IDs are values, so dots work as written. The generated links contain text fixed at build time. Plugins can supply Word fields, alignment and caption styles.
