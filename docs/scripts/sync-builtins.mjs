import { copyFileSync, mkdirSync, readdirSync, readFileSync, writeFileSync } from 'node:fs'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const __dirname = dirname(fileURLToPath(import.meta.url))
const docsRoot = resolve(__dirname, '..')
const sourceDir = resolve(docsRoot, '..', 'src', 'typeast', 'docs')

const enTargetDir = join(docsRoot, 'builtins')
const zhTargetDir = join(docsRoot, 'zh-CN', 'builtins')
const imagesTargetDir = join(docsRoot, 'public', 'images')

mkdirSync(enTargetDir, { recursive: true })
mkdirSync(zhTargetDir, { recursive: true })
mkdirSync(imagesTargetDir, { recursive: true })

const files = readdirSync(sourceDir).sort()
const topics = new Set(
  files
    .filter((name) => name.endsWith('.md') && !name.endsWith('.zh-CN.md'))
    .map((name) => name.slice(0, -'.md'.length)),
)

function transformMarkdown(raw, sourceFile, isZh) {
  let content = raw.replace(/\r\n/g, '\n')

  // Remove the manual bilingual header link; VitePress provides native locale switching.
  content = content.replace(
    /^(# [^\n]+\n)\n(?:\*\*English\*\* · \[简体中文\]\([^)]+\)|\[English\]\([^)]+\) · \*\*简体中文\*\*)\n+/m,
    '$1\n',
  )

  // Rewrite sibling built-in doc links to VitePress routes.
  content = content.replace(
    /\]\(([a-z0-9-]+)(?:\.zh-CN)?\.md(#[^)]+)?\)/g,
    (match, stem, hash = '') => {
      if (!topics.has(stem)) return match
      return `](./${stem}${hash})`
    },
  )

  const notice = `<!-- Auto-synced from src/typeast/docs/${sourceFile}. Edit the source file instead. -->\n\n`
  return notice + content
}

let syncedCount = 0

for (const topic of topics) {
  const enSource = `${topic}.md`
  const enContent = readFileSync(join(sourceDir, enSource), 'utf-8')
  writeFileSync(
    join(enTargetDir, `${topic}.md`),
    transformMarkdown(enContent, enSource, false),
    'utf-8',
  )
  syncedCount += 1

  const zhSource = `${topic}.zh-CN.md`
  const zhPath = join(sourceDir, zhSource)
  const zhContent = readFileSync(zhPath, 'utf-8')
  writeFileSync(
    join(zhTargetDir, `${topic}.md`),
    transformMarkdown(zhContent, zhSource, true),
    'utf-8',
  )
  syncedCount += 1
}

for (const svg of ['pipeline.svg', 'pipeline.zh-CN.svg']) {
  copyFileSync(join(sourceDir, svg), join(imagesTargetDir, svg))
}

console.log(`Synced ${syncedCount} built-in docs and 2 pipeline SVGs from src/typeast/docs/.`)
