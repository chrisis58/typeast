{% if cookiecutter.language == 'zh-CN' -%}
# 后续计划

下次活动将讨论如何挑选适合不同年龄段的读物。

{% if cookiecutter.starter == 'renderer' -%}
::: {renderer="reading-note" label="会前准备"}
请带上一本你想推荐的书，并选出**一段引文**。
:::
{% else -%}
请带上一本你想推荐的书，并选出**一段引文**。
{% endif -%}
{% else -%}
# Next steps

At the next meeting we will discuss how to choose books for different age groups.

{% if cookiecutter.starter == 'renderer' -%}
::: {renderer="reading-note" label="Before the meeting"}
Bring a book you would recommend and choose **one passage** to share.
:::
{% else -%}
Bring a book you would recommend and choose **one passage** to share.
{% endif -%}
{% endif -%}
