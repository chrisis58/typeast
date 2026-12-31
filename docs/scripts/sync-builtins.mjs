import { copyFileSync, existsSync, mkdirSync, readdirSync, readFileSync, unlinkSync, writeFileSync } from 'node:fs'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const __dirname = dirname(fileURLToPath(import.meta.url))
const docsRoot = resolve(__dirname, '..')
const sourceDir = resolve(docsRoot, '..', 'src', 'typeast', 'docs')
const imagesTargetDir = join(docsRoot, 'public', 'images')
const sections = new Map()

// The wheel keeps sibling files. The site groups the same topics by audience.
for (const name of readdirSync(sourceDir).sort()) {
  if (!name.endsWith('.md') || name.endsWith('.zh-CN.md')) continue
  const topic = name.slice(0, -3)
  sections.set(topic, topic === 'extension-points' ? 'extending' : 'builtins')
}

const marker = '<!-- Auto-synced from src/typeast/docs/'

function transformMarkdown(raw, sourceFile, section) {
  let content = raw.replace(/\r\n/g, '\n')

  // VitePress supplies the language switcher.
  content = content.replace(
    /^(# [^\n]+\n)\n(?:\*\*English\*\* · \[简体中文\]\([^)]+\)|\[English\]\([^)]+\) · \*\*简体中文\*\*)\n+/m,
    '$1\n',
  )

  content = content.replace(
    /\]\(([a-z0-9-]+)(?:\.zh-CN)?\.md(#[^)]+)?\)/g,
    (match, stem, hash = '') => {
      const target = sections.get(stem)
      if (!target) return match
      const dir = target === section ? '.' : `../${target}`
      return `](${dir}/${stem}${hash})`
    },
  )

  const source = `---\nhelpSource: src/typeast/docs/${sourceFile}\n---\n\n`
  const notice = `${marker}${sourceFile}. Edit the source file instead. -->\n\n`
  return source + notice + content
}

let syncedCount = 0
for (const [locale, suffix] of [['', ''], ['zh-CN', '.zh-CN']]) {
  for (const section of ['builtins', 'extending']) {
    const folder = join(docsRoot, locale, section)
    mkdirSync(folder, { recursive: true })

    // Retire only previously generated pages that moved or disappeared.
    for (const name of readdirSync(folder)) {
      if (!/^[a-z0-9-]+\.md$/.test(name) || name === 'index.md') continue
      const path = join(folder, name)
      const page = readFileSync(path, 'utf-8')
      const generated = page.replace(/^---\r?\nhelpSource: [^\r\n]+\r?\n---\r?\n\r?\n/, '').startsWith(marker)
      if (sections.get(name.slice(0, -3)) === section) {
        if (!generated) throw new Error(`Refusing to overwrite an authored page: ${path}`)
      } else if (generated) {
        unlinkSync(path)
        const raw = join(docsRoot, 'public', locale, section, name)
        if (existsSync(raw)) unlinkSync(raw)
      }
    }
  }

  for (const [topic, section] of sections) {
    const source = `${topic}${suffix}.md`
    const content = readFileSync(join(sourceDir, source), 'utf-8')
    writeFileSync(
      join(docsRoot, locale, section, `${topic}.md`),
      transformMarkdown(content, source, section),
      'utf-8',
    )
    syncedCount += 1
  }
}

mkdirSync(imagesTargetDir, { recursive: true })
for (const svg of ['pipeline.svg', 'pipeline.zh-CN.svg']) {
  copyFileSync(join(sourceDir, svg), join(imagesTargetDir, svg))
}

console.log(`Synced ${syncedCount} packaged help pages and 2 pipeline SVGs from src/typeast/docs/.`)
