<!-- Generated from typeast-examples article-v0.3.0 (322c6769e3bc779dd05d79fd9ca6c693e83ae1fe) by scripts/sync-article.mjs -->

<!-- #region sections -->
~~~md
[Summary](sections/summary.md){.compose #summary}

[Statement of need](sections/need.md){.compose #need}

[Showcases](sections/showcases.md){.compose #showcases}

[Funding](sections/funding.md){.compose #funding}
~~~
<!-- #endregion sections -->

<!-- #region equation -->
~~~md
::: {#eq_bos}

$$
J_{BOS} = W_1 EFF^{2} + W_2 ACC_{smoothing} + W_3 BOS
$$

:::
~~~
<!-- #endregion equation -->

<!-- #region counts -->
~~~csv
Side length,Steps,Shortest routes
1,2,2
2,4,6
3,6,20
4,8,70
~~~
<!-- #endregion counts -->

<!-- #region table -->
~~~md
---
parser: csv-table
classes: [data-table]
source: counts.csv
anchor: tab_paths
---

Shortest routes from one corner to the opposite corner.
~~~
<!-- #endregion table -->

<!-- #region write -->
~~~python
@renderer.write("Div.article Table, Div.data-table Table", name="article-table",
                docs="articlekit::docs/csv-table.md",
                summary="Format native body tables with three horizontal rules and a repeating header.")
def article_table(ctx: WriteContext) -> None:
    table = ctx.native
    rule_table(table, column_width(ctx.meta.inject("page", default={})))
    ctx.report.update(rows=len(table.rows), columns=len(table.columns))
~~~
<!-- #endregion write -->

<!-- #region versions -->
[article-v0.3.0][article-workspace] · [Typeast 0.2.0a11][article-project]
<!-- #endregion versions -->

<!-- #region preview -->
<DocumentPreview base="https://raw.githubusercontent.com/chrisis58/typeast-examples/article-v0.3.0/article/preview/pages" :pages='[[1,"paper-1","Title page","首页与摘要",true],[2,"paper-2","Motivation","研究背景"],[3,"paper-3","Figure and code","插图与代码"],[4,"paper-4","Equations","编号公式",true],[5,"paper-5","Plot and table","图表与数据",true],[6,"paper-6","References","参考文献"]]' />
<!-- #endregion preview -->

<!-- #region clone -->
git clone --branch article-v0.3.0 --depth 1 https://github.com/chrisis58/typeast-examples.git
cd typeast-examples/article
<!-- #endregion clone -->

<!-- #region links -->
[article-workspace]: https://github.com/chrisis58/typeast-examples/tree/article-v0.3.0/article
[examples]: https://github.com/chrisis58/typeast-examples
[sections]: https://github.com/chrisis58/typeast-examples/blob/article-v0.3.0/article/manuscript/paper/index.md
[equation]: https://github.com/chrisis58/typeast-examples/blob/article-v0.3.0/article/manuscript/paper/sections/showcases.md
[counts]: https://github.com/chrisis58/typeast-examples/blob/article-v0.3.0/article/manuscript/brief/counts.csv
[table]: https://github.com/chrisis58/typeast-examples/blob/article-v0.3.0/article/manuscript/brief/counts.md
[write]: https://github.com/chrisis58/typeast-examples/blob/article-v0.3.0/article/src/articlekit/body.py
[article-project]: https://github.com/chrisis58/typeast-examples/blob/article-v0.3.0/article/pyproject.toml
[summary]: https://github.com/chrisis58/typeast-examples/blob/article-v0.3.0/article/manuscript/paper/sections/summary.md
[register]: https://github.com/chrisis58/typeast-examples/blob/article-v0.3.0/article/src/articlekit/__init__.py
[image]: https://github.com/chrisis58/typeast-examples/blob/article-v0.3.0/article/manuscript/paper/sections/implementation.md
[costs]: https://github.com/chrisis58/typeast-examples/blob/article-v0.3.0/article/manuscript/paper/tables/costs.md
[brief]: https://github.com/chrisis58/typeast-examples/blob/article-v0.3.0/article/manuscript/brief/index.md
[issue]: https://github.com/chrisis58/typeast-examples/blob/article-v0.3.0/article/manuscript/paper/issue.yml
[defaults]: https://github.com/chrisis58/typeast-examples/blob/article-v0.3.0/article/manuscript/defaults.yml
[parser]: https://github.com/chrisis58/typeast-examples/blob/article-v0.3.0/article/src/articlekit/inputs.py
[content]: https://github.com/chrisis58/typeast-examples/blob/article-v0.3.0/article/src/articlekit/content.py
[layout]: https://github.com/chrisis58/typeast-examples/blob/article-v0.3.0/article/src/articlekit/layout.py
[release]: https://github.com/chrisis58/typeast-examples/blob/article-v0.3.0/article/src/articlekit/release.py
[notice]: https://github.com/chrisis58/typeast-examples/blob/article-v0.3.0/article/NOTICE.md
[brief-pipeline]: https://github.com/chrisis58/typeast-examples/blob/article-v0.3.0/article/preview/GridPaths.pipeline.md
[pipeline]: https://github.com/chrisis58/typeast-examples/blob/article-v0.3.0/article/preview/MocoExtendProblem.pipeline.md
[paper-docx]: https://raw.githubusercontent.com/chrisis58/typeast-examples/article-v0.3.0/article/preview/MocoExtendProblem.docx
[paper-pdf]: https://raw.githubusercontent.com/chrisis58/typeast-examples/article-v0.3.0/article/preview/MocoExtendProblem.pdf
[brief-docx]: https://raw.githubusercontent.com/chrisis58/typeast-examples/article-v0.3.0/article/preview/GridPaths.docx
[brief-pdf]: https://raw.githubusercontent.com/chrisis58/typeast-examples/article-v0.3.0/article/preview/GridPaths.pdf
<!-- #endregion links -->
