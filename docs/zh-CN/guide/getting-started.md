# 快速开始

把两份 Markdown 文件合成一份可编辑的 Word 文档。只需准备 Python 3.10+ 环境。Typeast 已包含 Pandoc，构建示例无需安装 Microsoft Word。

## 1. 创建工作区

在终端中进入一个空目录，例如 `my-report`。推荐使用 [uv](https://docs.astral.sh/uv/getting-started/installation/)，也可以切换到你常用的环境。

::: code-group

```sh [uv（推荐）]
uvx typeast init . --lang zh-CN
```

```sh [Conda]
conda create -n my-report python=3.12 pip
conda activate my-report
python -m pip install --pre typeast
typeast init . --lang zh-CN
```

```bash [venv · Bash / Zsh]
python -m venv .venv
source .venv/bin/activate
python -m pip install --pre typeast
typeast init . --lang zh-CN
```

```powershell [venv · PowerShell]
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --pre typeast
typeast init . --lang zh-CN
```

```sh [Poetry 2]
poetry init -n
poetry add typeast --allow-prereleases
poetry run typeast init . --lang zh-CN
```

:::

`init .` 默认在当前目录生成原稿工作区（`manuscript`）。下面列出了写作时常用的文件。点击 `main.md` 查看章节顺序，点击 `overview.md` 预览第一章。

::: code-group

```text [工作区预览]
my-report/
├── pyproject.toml          # 工作区配置
└── manuscript/
    ├── main.md             # 文档入口
    ├── defaults.yml        # 共享样式
    └── chapters/
        ├── overview.md     # 项目概览
        └── next-steps.md   # 后续计划
```

```markdown [main.md]
[项目概览](chapters/overview.md){.compose}

[后续计划](chapters/next-steps.md){.compose}
```

```markdown [overview.md]
# 项目概览

这份报告记录了社区图书馆的阅读活动。读者每周选一本书，在周末分享自己的阅读笔记。

| 时间 | 活动 |
| --- | --- |
| 周一 | 选书 |
| 周六 | 读书交流 |
```

:::

## 2. 生成 Word 文档

在工作区根目录运行发布命令，指定 `manuscript/main.md` 来合并两章。

::: code-group

```sh [uv]
uv run typeast publish manuscript/main.md
```

```sh [Conda / venv]
typeast publish manuscript/main.md
```

```sh [Poetry 2]
poetry run typeast publish manuscript/main.md
```

:::

打开 **`output/main.docx`**。第一章“项目概览”里有一张读书活动表，第二章是“后续计划”。同一目录下的 `main.build.json` 是本次的[构建报告](../reference/build-report)。

## 3. 修改第一章

将 `manuscript/chapters/overview.md` 第一行改为 `# 社区读书会`，保存原稿，关闭 DOCX 后重新发布，即可看到更新后的标题。

> 长期改动请写回 Markdown 或 `manuscript/defaults.yml`——再次发布会覆盖 `output/main.docx`。只想快速校验原稿而不生成 DOCX 时，把 `publish` 换成 [`parse`](../reference/cli#parse)。

接下来可以[添加新章节](./writing-and-composition)、[调整页面样式](./styling-and-layout)，或试做[期刊论文](../examples/article)、[分册投标文件](../examples/tender)和[软件手册](../examples/manual)。
