// Update the bilingual walkthrough from a local clone, e.g. from docs/:
// pnpm run sync:article ../../typeast-examples article-v0.2.0
// Publish the tag and update both READMEs. Keep the rendered files in typeast-examples/article/preview.
// Commit the small include so normal builds need neither GitHub nor a second checkout.
import { execFileSync } from 'node:child_process'
import { writeFileSync } from 'node:fs'

const [, , repo, tag] = process.argv
if (!repo || !/^article-v[\w.-]+$/.test(tag)) {
  throw new Error('Usage: node scripts/sync-article.mjs <examples-repo> article-v<version>')
}
const git = (...args) => execFileSync('git', ['-C', repo, ...args], { encoding: 'utf8' }).trimEnd()
const sha = git('rev-parse', '--verify', `refs/tags/${tag}^{commit}`)
const root = 'https://github.com/chrisis58/typeast-examples'
const raw = `https://raw.githubusercontent.com/chrisis58/typeast-examples/${tag}/article`
const files = new Set(git('ls-tree', '-r', '--name-only', sha, 'article').split('\n'))
const parts = [`<!-- Generated from typeast-examples ${tag} (${sha}) by scripts/sync-article.mjs -->`]
const links = [
  `[workspace]: ${root}/tree/${tag}/article`,
  `[examples]: ${root}`,
]
function region(key, body) {
  parts.push(`<!-- #region ${key} -->\n${body}\n<!-- #endregion ${key} -->`)
}
function link(key, file, download = false) {
  if (!files.has(`article/${file}`)) throw new Error(`Missing ${file} at ${tag}`)
  const url = download ? raw : `${root}/blob/${tag}/article`
  links.push(`[${key}]: ${url}/${file}`)
}
function dedent(text) {
  const lines = text.split('\n')
  const indents = lines
    .filter((line) => line.trim())
    .map((line) => line.match(/^[ \t]*/)[0].length)
  const minIndent = indents.length ? Math.min(...indents) : 0
  return minIndent ? lines.map((line) => line.slice(minIndent)).join('\n') : text
}
function excerpt(key, file, lang, selection = /[\s\S]+/) {
  link(key, file)
  const source = git('show', `${sha}:article/${file}`)
  const match = source.match(selection)?.[0]
  if (!match || match.includes('~~~') || match.includes('<!--')) {
    throw new Error(`Check the ${key} excerpt in ${file} at ${tag}`)
  }
  const snippet = dedent(match)
  region(key, `~~~${lang}\n${snippet}\n~~~`)
}

excerpt('sections', 'manuscript/paper/index.md', 'md', /^\[Summary\][\s\S]*?^\[Funding\].*$/m)
excerpt('equation', 'manuscript/paper/sections/showcases.md', 'md', /^::: \{#eq_bos\}[\s\S]*?^:::$/m)
excerpt('counts', 'manuscript/brief/counts.csv', 'csv')
excerpt('table', 'manuscript/brief/counts.md', 'md')
excerpt('write', 'src/articlekit/body.py', 'python', /^@renderer\.write\("Div\.article Table,[\s\S]*?(?=\n\n)/m)
link('project', 'pyproject.toml')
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
for (let page = 1; page <= 6; page++) {
  if (!files.has(`article/preview/pages/paper-${page}.png`)) throw new Error(`Missing page ${page}`)
}
const project = git('show', `${sha}:article/pyproject.toml`)
const typeast = project.match(/"typeast==([\w.-]+)"/)?.[1]
if (!typeast) throw new Error(`Missing Typeast version pin at ${tag}`)
region('versions', `[${tag}][workspace] · [Typeast ${typeast}][project]`)
region('preview', `<ArticlePreview base="${raw}/preview/pages" />`)
region('clone', `git clone --branch ${tag} --depth 1 ${root}.git\ncd typeast-examples/article`)
region('links', links.join('\n'))
writeFileSync(new URL('../.vitepress/article.inc', import.meta.url), parts.join('\n\n') + '\n')
