<!-- Generated from typeast-examples aa413726e82bd6e0fdca66a8ccca14ee9da2e213 (aa413726e82bd6e0fdca66a8ccca14ee9da2e213) by scripts/sync-tender.mjs -->

<!-- #region combined -->
~~~md
[封面与目录](front.md){.compose}

[商务与报价](commercial/index.md){.compose}

[技术与交付](technical/index.md){.compose}

[响应矩阵](matrix/index.md){.compose}
~~~
<!-- #endregion combined -->

<!-- #region answer -->
~~~md
[三个服务台共用一份流通账，归还确认后其他点位即可查到新状态。]{.answer req=R01}
~~~
<!-- #endregion answer -->

<!-- #region versions -->
[tender · aa41372][tender-workspace] · [Typeast 0.2.0a11][tender-project]
<!-- #endregion versions -->

<!-- #region preview -->
<DocumentPreview base="https://raw.githubusercontent.com/chrisis58/typeast-examples/aa413726e82bd6e0fdca66a8ccca14ee9da2e213/tender/preview/pages" :pages='[[1,"cover","Cover","封面",true],[2,"contents","Contents","两级目录"],[5,"prices","Itemized prices","分项报价",true],[10,"transfer","Book transfer","跨馆归还",true],[18,"recovery","Recovery timeline","故障恢复"],[19,"schedule","Delivery schedule","实施进度"]]' />
<!-- #endregion preview -->

<!-- #region clone -->
git clone https://github.com/chrisis58/typeast-examples.git
git -C typeast-examples checkout --detach aa413726e82bd6e0fdca66a8ccca14ee9da2e213
cd typeast-examples/tender
<!-- #endregion clone -->

<!-- #region links -->
[tender-workspace]: https://github.com/chrisis58/typeast-examples/tree/aa413726e82bd6e0fdca66a8ccca14ee9da2e213/tender
[tender-project]: https://github.com/chrisis58/typeast-examples/blob/aa413726e82bd6e0fdca66a8ccca14ee9da2e213/tender/pyproject.toml
[tender-license]: https://github.com/chrisis58/typeast-examples/blob/aa413726e82bd6e0fdca66a8ccca14ee9da2e213/tender/LICENSE
[tender-brief]: https://github.com/chrisis58/typeast-examples/blob/aa413726e82bd6e0fdca66a8ccca14ee9da2e213/tender/BRIEF.md
[combined]: https://github.com/chrisis58/typeast-examples/blob/aa413726e82bd6e0fdca66a8ccca14ee9da2e213/tender/manuscript/main.md
[commercial]: https://github.com/chrisis58/typeast-examples/blob/aa413726e82bd6e0fdca66a8ccca14ee9da2e213/tender/manuscript/commercial.md
[technical]: https://github.com/chrisis58/typeast-examples/blob/aa413726e82bd6e0fdca66a8ccca14ee9da2e213/tender/manuscript/technical.md
[items]: https://github.com/chrisis58/typeast-examples/blob/aa413726e82bd6e0fdca66a8ccca14ee9da2e213/tender/manuscript/commercial/items.csv
[requirements]: https://github.com/chrisis58/typeast-examples/blob/aa413726e82bd6e0fdca66a8ccca14ee9da2e213/tender/manuscript/matrix/requirements.csv
[answer]: https://github.com/chrisis58/typeast-examples/blob/aa413726e82bd6e0fdca66a8ccca14ee9da2e213/tender/manuscript/technical/scope.md
[bid-data]: https://github.com/chrisis58/typeast-examples/blob/aa413726e82bd6e0fdca66a8ccca14ee9da2e213/tender/src/tenderkit/data.py
[bid-review]: https://github.com/chrisis58/typeast-examples/blob/aa413726e82bd6e0fdca66a8ccca14ee9da2e213/tender/src/tenderkit/review.py
[bid-format]: https://github.com/chrisis58/typeast-examples/blob/aa413726e82bd6e0fdca66a8ccca14ee9da2e213/tender/src/tenderkit/formatting.py
[bid-styles]: https://github.com/chrisis58/typeast-examples/blob/aa413726e82bd6e0fdca66a8ccca14ee9da2e213/tender/src/tenderkit/styles.py
[transfer]: https://github.com/chrisis58/typeast-examples/blob/aa413726e82bd6e0fdca66a8ccca14ee9da2e213/tender/manuscript/technical/assets/transfer.svg
[recovery]: https://github.com/chrisis58/typeast-examples/blob/aa413726e82bd6e0fdca66a8ccca14ee9da2e213/tender/manuscript/technical/assets/recovery.svg
[matrix]: https://raw.githubusercontent.com/chrisis58/typeast-examples/aa413726e82bd6e0fdca66a8ccca14ee9da2e213/tender/preview/pages/matrix.png
[Bid-docx]: https://raw.githubusercontent.com/chrisis58/typeast-examples/aa413726e82bd6e0fdca66a8ccca14ee9da2e213/tender/preview/docx/Library-Bid.docx
[Bid-pdf]: https://raw.githubusercontent.com/chrisis58/typeast-examples/aa413726e82bd6e0fdca66a8ccca14ee9da2e213/tender/preview/Library-Bid.pdf
[Price-docx]: https://raw.githubusercontent.com/chrisis58/typeast-examples/aa413726e82bd6e0fdca66a8ccca14ee9da2e213/tender/preview/docx/Library-Price.docx
[Price-pdf]: https://raw.githubusercontent.com/chrisis58/typeast-examples/aa413726e82bd6e0fdca66a8ccca14ee9da2e213/tender/preview/Library-Price.pdf
[Technical-docx]: https://raw.githubusercontent.com/chrisis58/typeast-examples/aa413726e82bd6e0fdca66a8ccca14ee9da2e213/tender/preview/docx/Library-Technical.docx
[Technical-pdf]: https://raw.githubusercontent.com/chrisis58/typeast-examples/aa413726e82bd6e0fdca66a8ccca14ee9da2e213/tender/preview/Library-Technical.pdf
<!-- #endregion links -->
