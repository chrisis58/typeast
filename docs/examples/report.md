---
title: Editable charts and tables in a monthly report
description: See how one observation supplies the lead paragraph, a Word chart and a table, while two issues preserve their own published figures.
---

# Editable charts and tables in a monthly report

Open the [June report][report-06-pdf]. The first paragraph says real hourly earnings fell **0.1%**. The final bar in Chart 1 drops below zero. On page 3, Table A-1 shows the same monthly change. The [report plugin][report-issue] reads that figure once for all three places.

<!-- @include: @/.vitepress/report.inc#preview -->

The previews show the June chart, Table A-2 and the two-column technical note. In the [editable DOCX][report-06-docx], select a chart and choose **Edit Data** to open its embedded worksheet.

## Follow one number through the document

The last number below is June’s monthly change. The [June data file][report-june-data] keeps 13 observations under `all.monthly.real_hourly`.

<!-- @include: @/.vitepress/report.inc#report-june-data -->

1. **Bind the issue.** The [Markdown entry][report-entry] marks a phrase with `[all.hourly]{.value}`. During `post-parse`, the `earnings` hook fills that phrase, prepares the tables and registers the issue file with `ctx.resources.add()` for [snapshot checks](../reference/python-api#restore-parse).
2. **Keep charts editable.** [`transform::trend`][report-chart] reads the observations from a Pandoc table and stores the series in `ctx.local` for that chart. `write::trend` builds a native Word chart and embeds the worksheet from the same series. Building the DOCX requires no Excel installation.
3. **Align the columns.** The [table rule][report-native] applies `Statistical Label` and `Statistical Value`. Change the dot leaders or decimal tab stops in those two Word styles to update both statistical tables.

Editing a chart’s worksheet changes that chart alone. To update the text, chart and table together, edit the issue data in a copy of the workspace and rebuild.

## Preserve each release

The May issue reported May real average weekly earnings of **387.74 US dollars**. The June issue revised the May value to **387.53**. Each issue keeps its own data file, so rebuilding May preserves the earlier figure.

| Issue | Observations | Editable report | Word export |
| --- | --- | --- | --- |
| June 2025 | [June data][report-june-data] | [DOCX][report-06-docx] | [5-page PDF][report-06-pdf] |
| May 2025 | [May data][report-may-data] | [DOCX][report-05-docx] | [5-page PDF][report-05-pdf] |

The entry selects June by default. The [`may` profile][report-defaults] switches the data file and output name while keeping the same manuscript and page styles.

<!-- @include: @/.vitepress/report.inc#report-defaults -->

These independent reprints use the U.S. Bureau of Labor Statistics’ archived *Real Earnings* releases. The example rebuilds the charts from the observations and omits official marks. [Sources and permissions][report-notice]

## Build both issues

<!-- @include: @/.vitepress/report.inc#versions -->

Use Git, [uv](https://docs.astral.sh/uv/) and Python 3.10 or later. Both DOCX files go to `output/`.

```sh
<!-- @include: @/.vitepress/report.inc#clone -->
uv sync --locked
uv run --locked typeast publish manuscript/main.md
uv run --locked typeast publish manuscript/main.md --profile may
```

The [workspace guide][report-guide] includes the optional desktop Word PDF export and comparison commands.

<!-- @include: @/.vitepress/report.inc#links -->
