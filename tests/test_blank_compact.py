"""The built-in blank-compact step preserves Markdown syntax and queue order."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from typeast import RenderEngine, hook, nodes, toolkit
from typeast.builtins import parse_markdown
from typeast.workspace import configure_pandoc


class BlankCompactTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        configure_pandoc()

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8', newline='\n')
        return path

    def test_compacts_parsed_text_without_changing_markdown_structure(self):
        source = self.write('source.md', """---
build:
  post-parse: [blank-compact]
keywords: ['模 型 ABC', 'Demo Model']
---

# 汉 字 #

- 模型 **Demo Model** 示 意
> 「 英文词组 Demo Model 」

正文 [中文 链接](https://example.invalid/a "标题 字") 结 尾。\x20\x20
Let $x$ be positive，公式 $\\text{中文 ABC}$ 有 效。
换 行
另 一行\u00a0保 留。

| 名 称 | 值 |
| --- | --- |
| 字 符 | 样例 2 |

    缩进 代码

```text
围栏 代码
```

保留 `中文 ABC` 和外部网址 https://example.invalid/a。
保留 `跨 行代码
内部 空 格`。
保留 $\\text{跨 行
数学 样例}$。

$$
\\text{公式 内部}
$$
""")
        original = source.read_bytes()
        self.assertIn('汉 字', toolkit.plain(RenderEngine().parse(source)['blocks']))
        tree = RenderEngine().render(source)
        self.assertIn('汉字', toolkit.plain(tree['blocks']))
        self.assertIn('模型Demo Model示意', toolkit.plain(tree['blocks']))
        self.assertEqual([toolkit.plain(value) for value in tree['meta']['keywords']['c']], ['模型ABC', 'Demo Model'])
        encoded = json.dumps(tree)
        self.assertIn('"t": "LineBreak"', encoded)
        self.assertIn('"t": "SoftBreak"', encoded)
        self.assertIn('另一行\u00a0保留。', toolkit.plain(tree['blocks']))
        self.assertIn('名称', toolkit.plain(list(nodes(tree['blocks'], 'Table'))))
        self.assertIn('样例2', toolkit.plain(list(nodes(tree['blocks'], 'Table'))))
        self.assertEqual([code for _, code in nodes(tree['blocks'], 'CodeBlock')], ['缩进 代码', '围栏 代码'])
        self.assertEqual([code for _, code in nodes(tree['blocks'], 'Code')], ['中文 ABC', '跨 行代码 内部 空 格'])
        self.assertIn((['中文链接', 'https://example.invalid/a'], '标题 字'),
                      [([toolkit.plain(label), url], title) for _, label, (url, title) in nodes(tree['blocks'], 'Link')])
        maths = [math for _, math in nodes(tree['blocks'], 'Math')]
        self.assertEqual(maths[0], 'x')
        for phrase in ('中文 ABC', '跨 行', '数学 样例', '公式 内部'):
            self.assertTrue(any(phrase in value for value in maths))
        self.assertEqual(source.read_bytes(), original)

    def test_pandoc_structural_boundaries_survive_compaction(self):
        examples = (
            ('文字 _Mamba_ 文字', 'Emph', 'Mamba'),
            ('文字 __Mamba__ 文字', 'Strong', 'Mamba'),
            ('术语\n: 定义 文字', 'DefinitionList', '定义文字'),
            ('术语\n~ 定义 文字', 'DefinitionList', '定义文字'),
            ('术 语\n: 定义', 'DefinitionList', '术语'),
            ('"中 文"', 'Quoted', '中文'),
            ('| 一 行\n| 二 行', 'LineBlock', '一行'),
            ('# 标 题 #', 'Header', '标题'),
            ('左 列     右 列\n------   ------\n样例 一   样例 二\n\nTable: 表 格 题',
             'Table', '表格题'),
            ('+----------+----------+\n| 样例 一  | 样例 二  |\n+==========+==========+\n'
             '| 样例 三  | 样例 四  |\n+----------+----------+\n\nTable: 表 格 题',
             'Table', '表格题'),
        )
        for source, kind, text in examples:
            with self.subTest(kind=kind, source=source):
                before = parse_markdown(source, self.root)
                entry = self.write('structure.md', '---\nbuild:\n  post-parse: [blank-compact]\n---\n' + source)
                after = RenderEngine().render(entry)
                self.assertEqual(len(list(nodes(before, kind))), 1)
                self.assertEqual(len(list(nodes(after, kind))), 1)
                self.assertIn(text, toolkit.plain(after['blocks']))

    def test_nested_queue_compacts_before_next_step_and_retains_shared_definitions(self):
        observed = []

        @hook.pre_parse('before')
        def before(ctx):
            observed.append(ctx.template.body)
            ctx.template.body = ctx.template.body.replace('Inner', 'Changed')
            return ctx.template

        @hook.post_parse('after')
        def after(ctx):
            blocks = [node['c'][1] for node in ctx.sources if not any(b['t'] == 'Div' for b in node['c'][1])]
            observed.append(tuple(toolkit.plain(body) for body in blocks))
            blocks[0].append({'t': 'Para', 'c': [{'t': 'Str', 'c': '后 加 空 格。'}]})

        root = self.write('root.md', '---\nbuild:\n  pre-parse: [before]\n  post-parse: [blank-compact, after]\n---\n'
                          '[Inner](nested/inner.md){.compose}\n\n[Defs](defs.md){.compose}\n')
        self.write('nested/inner.md', '[Text](text.md){.compose}\n')
        self.write('nested/text.md', '---\nbuild:\n  pre-parse: [before]\n  post-parse: [blank-compact]\n---\n'
                   '汉 字 [中文 链接][shared] 和 [^note]。\n队 列 说明。\n')
        self.write('defs.md', '定义 说明。\n\n[shared]: https://example.invalid/a\n\n'
                   '[^note]: 脚注 内容。\n')
        engine = RenderEngine(before, after)
        tree = engine.render(root)
        self.assertIn('[Inner](nested/inner.md)', observed[0])
        self.assertIn('汉字中文链接和脚注 内容。', observed[1][0])
        self.assertIn('队列说明。', observed[1][0])
        self.assertIn('定义说明。', observed[1][1])
        self.assertIn('后 加 空 格。', toolkit.plain(tree['blocks']))
        links = list(nodes(tree['blocks'], 'Link'))
        self.assertEqual([(toolkit.plain(label), target[0]) for _, label, target in links],
                         [('中文链接', 'https://example.invalid/a')])
        self.assertEqual([toolkit.plain(note) for note in nodes(tree['blocks'], 'Note')], ['脚注 内容。'])

    def test_source_step_after_ast_step_is_rejected(self):
        @hook.pre_parse('rewrite')
        def rewrite(ctx):
            self.fail('an invalid mixed queue must not execute')

        entry = self.write('invalid.md', '---\nbuild:\n  post-parse: [blank-compact, rewrite]\n---\n文 字')
        with self.assertRaisesRegex(ValueError, "preprocessor 'rewrite' belongs in build.pre-parse"):
            RenderEngine(rewrite).render(entry)
