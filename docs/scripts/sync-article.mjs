// Update the bilingual walkthrough from a local clone, e.g. from docs/:
// pnpm run sync:article ../../typeast-examples <full-commit-or-article-tag>
// Use a published ref in both READMEs. Keep the rendered files in typeast-examples/article/preview.
// Commit the small include so normal builds need neither GitHub nor a second checkout.
import { exampleSource } from './example-source.mjs'

const { excerpt, link, links, root, save } = exampleSource('article')
links.push(`[examples]: ${root}`)

excerpt('sections', 'manuscript/paper/index.md', 'md', /^\[Summary\][\s\S]*?^\[Funding\].*$/m)
excerpt('equation', 'manuscript/paper/sections/showcases.md', 'md', /^::: \{#eq_bos\}[\s\S]*?^:::$/m)
excerpt('counts', 'manuscript/brief/counts.csv', 'csv')
excerpt('table', 'manuscript/brief/counts.md', 'md')
excerpt('write', 'src/articlekit/body.py', 'python', /^@renderer\.write\("Div\.article Table,[\s\S]*?(?=\n\n)/m)
link('article-project', 'pyproject.toml')
link('summary', 'manuscript/paper/sections/summary.md')
link('register', 'src/articlekit/__init__.py')
link('image', 'manuscript/paper/sections/implementation.md')
link('costs', 'manuscript/paper/tables/costs.md')
link('brief', 'manuscript/brief/index.md')
link('issue', 'manuscript/paper/issue.yml')
link('defaults', 'manuscript/defaults.yml')
link('parser', 'src/articlekit/inputs.py')
link('content', 'src/articlekit/content.py')
link('layout', 'src/articlekit/layout.py')
link('release', 'src/articlekit/release.py')
link('notice', 'NOTICE.md')
link('brief-pipeline', 'preview/GridPaths.pipeline.md')
link('pipeline', 'preview/MocoExtendProblem.pipeline.md')
link('paper-docx', 'preview/MocoExtendProblem.docx', true)
link('paper-pdf', 'preview/MocoExtendProblem.pdf', true)
link('brief-docx', 'preview/GridPaths.docx', true)
link('brief-pdf', 'preview/GridPaths.pdf', true)
save([
  [1, 'paper-1', 'Title page', '首页与摘要', true],
  [2, 'paper-2', 'Motivation', '研究背景'],
  [3, 'paper-3', 'Figure and code', '插图与代码'],
  [4, 'paper-4', 'Equations', '编号公式', true],
  [5, 'paper-5', 'Plot and table', '图表与数据', true],
  [6, 'paper-6', 'References', '参考文献'],
])
