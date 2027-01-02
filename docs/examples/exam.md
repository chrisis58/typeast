---
title: One question bank, three Word layouts
description: Compare a standard arithmetic paper, a large-print booklet and a teacher key. The same 36 questions keep their numbers and marks across all three.
---

# One question bank, three Word layouts

Compare question 20 on [page 10 of the standard paper][exam-standard-pdf] and [page 11 of the large-print booklet][exam-large-pdf]. The standard version puts the multiplication in a square grid below question 19. In large print the same problem has a page to itself. The [teacher key][exam-key-pdf] puts the expression, answer and two marks on a single row.

<!-- @include: @/.vitepress/exam.inc#preview -->

The previews show the standard grid, a large-print page of fractions and the second page of the key. The editable files contain Word tables for working space and native equations for fractions.

## Choose a layout for each reader

The [entry][exam-entry] includes all 36 questions once. This is the entire [source for question 20][exam-questions].

<!-- @include: @/.vitepress/exam.inc#exam-questions -->

| Profile | How the page is used | Editable copy | Word export |
| --- | --- | --- | --- |
| `standard` | Up to three questions share a page. | [DOCX][exam-standard-docx] | [20-page PDF][exam-standard-pdf] |
| `large` | Each of the four `.method` questions gets a full page. | [DOCX][exam-large-docx] | [24-page PDF][exam-large-pdf] |
| `answers` | Two tables hold 18 answers each. | [DOCX][exam-key-docx] | [2-page PDF][exam-key-pdf] |

The [profiles][exam-defaults] list the last question on each page in `page-ends`. Around question 20 the standard list ends pages at 18 and 20. The large-print list ends them at 19 and 20. The [`paper` hook][exam-plan] checks the breaks, IDs and 40-mark total during `post-parse`. It marks where the next page starts.

[`transform::typeset-question`][exam-write] records the question number, marks and edition in `ctx.local`. For each pupil question, `write::answer-space` uses these values to build the grid or answer lines. The pupil profiles mirror the inside and outside margins for binding. [`layout::booklet`][exam-layout] places page numbers on the outside edge.

## Keep answers out of pupil copies

Only `answers` reads [the answer file][exam-answers] and registers it as a snapshot dependency. The pupil booklets build without that file. The [tests][exam-tests] read the calculations and answers back from the Word tables and check the arithmetic. When distributing a practice paper, share only the pupil file. The public repository includes the solutions.

## Build the three editions

<!-- @include: @/.vitepress/exam.inc#versions -->

Use Git, [uv](https://docs.astral.sh/uv/) and Python 3.10 or later. Each profile writes a separate DOCX in `output/`.

```sh
<!-- @include: @/.vitepress/exam.inc#clone -->
uv sync --locked
uv run --locked typeast publish manuscript/main.md
uv run --locked typeast publish manuscript/main.md --profile large
uv run --locked typeast publish manuscript/main.md --profile answers
```

For PDF export and a page-by-page comparison with the original booklets, see the [workspace guide][exam-guide].

These are independent practice editions of the 2024 KS2 arithmetic paper. Consult the [original materials and marking guidance][exam-notice] for scoring decisions.

© Crown copyright 2024. Contains material developed by the Standards and Testing Agency for 2024 national curriculum assessments and licensed under [Open Government Licence v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/)

<!-- @include: @/.vitepress/exam.inc#links -->
