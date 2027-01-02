<!-- Generated from typeast-examples 8edf4289af14a4d34cb22ffb38407da93fedb1fc (8edf4289af14a4d34cb22ffb38407da93fedb1fc) by scripts/sync-article.mjs -->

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
[article · 8edf428][article-workspace] · [Typeast 0.2.0a13][article-project]
<!-- #endregion versions -->

<!-- #region preview -->
<DocumentPreview base="https://raw.githubusercontent.com/chrisis58/typeast-examples/8edf4289af14a4d34cb22ffb38407da93fedb1fc/article/preview/pages" :pages='[[1,"paper-1","Title page","首页与摘要",true],[2,"paper-2","Motivation","研究背景"],[3,"paper-3","Figure and code","插图与代码"],[4,"paper-4","Equations","编号公式",true],[5,"paper-5","Plot and table","图表与数据",true],[6,"paper-6","References","参考文献"]]' />
<!-- #endregion preview -->

<!-- #region clone -->
git clone https://github.com/chrisis58/typeast-examples.git
git -C typeast-examples checkout --detach 8edf4289af14a4d34cb22ffb38407da93fedb1fc
cd typeast-examples/article
<!-- #endregion clone -->

<!-- #region links -->
[article-workspace]: https://github.com/chrisis58/typeast-examples/tree/8edf4289af14a4d34cb22ffb38407da93fedb1fc/article
[examples]: https://github.com/chrisis58/typeast-examples
[sections]: https://github.com/chrisis58/typeast-examples/blob/8edf4289af14a4d34cb22ffb38407da93fedb1fc/article/manuscript/paper/index.md
[equation]: https://github.com/chrisis58/typeast-examples/blob/8edf4289af14a4d34cb22ffb38407da93fedb1fc/article/manuscript/paper/sections/showcases.md
[counts]: https://github.com/chrisis58/typeast-examples/blob/8edf4289af14a4d34cb22ffb38407da93fedb1fc/article/manuscript/brief/counts.csv
[table]: https://github.com/chrisis58/typeast-examples/blob/8edf4289af14a4d34cb22ffb38407da93fedb1fc/article/manuscript/brief/counts.md
[write]: https://github.com/chrisis58/typeast-examples/blob/8edf4289af14a4d34cb22ffb38407da93fedb1fc/article/src/articlekit/body.py
[article-project]: https://github.com/chrisis58/typeast-examples/blob/8edf4289af14a4d34cb22ffb38407da93fedb1fc/article/pyproject.toml
[summary]: https://github.com/chrisis58/typeast-examples/blob/8edf4289af14a4d34cb22ffb38407da93fedb1fc/article/manuscript/paper/sections/summary.md
[register]: https://github.com/chrisis58/typeast-examples/blob/8edf4289af14a4d34cb22ffb38407da93fedb1fc/article/src/articlekit/__init__.py
[image]: https://github.com/chrisis58/typeast-examples/blob/8edf4289af14a4d34cb22ffb38407da93fedb1fc/article/manuscript/paper/sections/implementation.md
[costs]: https://github.com/chrisis58/typeast-examples/blob/8edf4289af14a4d34cb22ffb38407da93fedb1fc/article/manuscript/paper/tables/costs.md
[brief]: https://github.com/chrisis58/typeast-examples/blob/8edf4289af14a4d34cb22ffb38407da93fedb1fc/article/manuscript/brief/index.md
[issue]: https://github.com/chrisis58/typeast-examples/blob/8edf4289af14a4d34cb22ffb38407da93fedb1fc/article/manuscript/paper/issue.yml
[defaults]: https://github.com/chrisis58/typeast-examples/blob/8edf4289af14a4d34cb22ffb38407da93fedb1fc/article/manuscript/defaults.yml
[parser]: https://github.com/chrisis58/typeast-examples/blob/8edf4289af14a4d34cb22ffb38407da93fedb1fc/article/src/articlekit/inputs.py
[content]: https://github.com/chrisis58/typeast-examples/blob/8edf4289af14a4d34cb22ffb38407da93fedb1fc/article/src/articlekit/content.py
[layout]: https://github.com/chrisis58/typeast-examples/blob/8edf4289af14a4d34cb22ffb38407da93fedb1fc/article/src/articlekit/layout.py
[release]: https://github.com/chrisis58/typeast-examples/blob/8edf4289af14a4d34cb22ffb38407da93fedb1fc/article/src/articlekit/release.py
[notice]: https://github.com/chrisis58/typeast-examples/blob/8edf4289af14a4d34cb22ffb38407da93fedb1fc/article/NOTICE.md
[brief-pipeline]: https://github.com/chrisis58/typeast-examples/blob/8edf4289af14a4d34cb22ffb38407da93fedb1fc/article/preview/GridPaths.pipeline.md
[pipeline]: https://github.com/chrisis58/typeast-examples/blob/8edf4289af14a4d34cb22ffb38407da93fedb1fc/article/preview/MocoExtendProblem.pipeline.md
[paper-docx]: https://raw.githubusercontent.com/chrisis58/typeast-examples/8edf4289af14a4d34cb22ffb38407da93fedb1fc/article/preview/MocoExtendProblem.docx
[paper-pdf]: https://raw.githubusercontent.com/chrisis58/typeast-examples/8edf4289af14a4d34cb22ffb38407da93fedb1fc/article/preview/MocoExtendProblem.pdf
[brief-docx]: https://raw.githubusercontent.com/chrisis58/typeast-examples/8edf4289af14a4d34cb22ffb38407da93fedb1fc/article/preview/GridPaths.docx
[brief-pdf]: https://raw.githubusercontent.com/chrisis58/typeast-examples/8edf4289af14a4d34cb22ffb38407da93fedb1fc/article/preview/GridPaths.pdf
<!-- #endregion links -->
