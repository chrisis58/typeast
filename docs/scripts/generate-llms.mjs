import { mkdirSync, readdirSync, readFileSync, writeFileSync } from 'node:fs'
import { dirname, join, posix, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const __dirname = dirname(fileURLToPath(import.meta.url))
const docsRoot = resolve(__dirname, '..')
const publicRoot = join(docsRoot, 'public')
const siteOrigin = 'https://chrisis58.github.io'
const rawBase = process.env.VITEPRESS_BASE || '/typeast/'
const siteBase = rawBase.endsWith('/') ? rawBase : `${rawBase}/`
const siteUrl = `${siteOrigin}${siteBase}`

const SECTIONS = [
  {
    en: 'Guide',
    zh: '使用指南',
    pages: [
      'guide/what-is-typeast',
      'guide/getting-started',
      'guide/article-example',
      'guide/workspace-and-config',
      'guide/writing-and-composition',
      'guide/styling-and-layout',
      'guide/working-with-agents',
    ],
  },
  {
    en: 'Built-in Extensions',
    zh: '内置扩展',
    pages: [
      'builtins/index',
      'builtins/composable-markdown',
      'builtins/compose',
      'builtins/running-title',
      'builtins/section',
      'builtins/keep-together',
      'builtins/table-header',
      'builtins/layout',
      'builtins/blank-compact',
      'builtins/numbered-references',
      'builtins/svg-rasterize',
      'builtins/git-review',
      'builtins/word-update',
      'builtins/export-pdf',
      'builtins/output',
    ],
  },
  {
    en: 'Extending',
    zh: '扩展开发',
    pages: [
      'extending/architecture',
      'extending/renderer',
      'extending/plugin-tutorial',
      'extending/metadata-and-cli',
      'extending/lifecycle-and-hooks',
      'extending/word-and-postprocess',
    ],
  },
  {
    en: 'Reference',
    zh: '参考手册',
    pages: [
      'reference/cli',
      'reference/build-report',
      'reference/docx-options',
      'reference/python-api',
    ],
  },
]

const KNOWN_PAGES = new Set(SECTIONS.flatMap((section) => section.pages))
const includeCache = new Map()

function readIncludeRegion(spec) {
  const [rawPath, region] = spec.trim().split('#')
  const filePath = rawPath.startsWith('@/')
    ? join(docsRoot, rawPath.slice(2))
    : resolve(docsRoot, rawPath)
  if (!includeCache.has(filePath)) {
    includeCache.set(filePath, readFileSync(filePath, 'utf-8').replace(/\r\n/g, '\n'))
  }
  const source = includeCache.get(filePath)
  if (!region) return source
  const pattern = new RegExp(
    `<!-- #region ${region} -->\\n([\\s\\S]*?)\\n<!-- #endregion ${region} -->`,
  )
  const match = source.match(pattern)
  if (!match) {
    throw new Error(`Missing include region #${region} in ${filePath}`)
  }
  return match[1]
}

function splitFrontmatter(raw) {
  const text = raw.replace(/\r\n/g, '\n')
  const match = text.match(/^---\n([\s\S]*?)\n---\n+/)
  if (!match) return { meta: {}, body: text }
  const meta = {}
  for (const line of match[1].split('\n')) {
    const pair = line.match(/^([A-Za-z0-9_-]+):\s*(.+?)\s*$/)
    if (pair) meta[pair[1]] = pair[2].replace(/^['"]|['"]$/g, '')
  }
  return { meta, body: text.slice(match[0].length) }
}

function routePath(page, localePrefix) {
  const clean = page.endsWith('/index') ? `${page.slice(0, -'index'.length)}` : page
  return `${localePrefix}${clean}`
}

function mdUrl(page, localePrefix) {
  return `${siteUrl}${localePrefix}${page}.md`
}

function htmlUrl(page, localePrefix) {
  return `${siteUrl}${routePath(page, localePrefix)}`
}

function resolveDocLink(target, currentPage, localePrefix, isImage) {
  if (/^(?:https?:|mailto:|#)/.test(target)) return target
  const [rawPath, hash] = target.split('#')
  const suffix = hash ? `#${hash}` : ''

  let normalized
  if (rawPath.startsWith('/')) {
    normalized = rawPath.replace(/^\/+/, '')
  } else {
    const baseDir = posix.dirname(routePath(currentPage, localePrefix))
    normalized = posix.normalize(posix.join(baseDir === '.' ? '' : baseDir, rawPath)).replace(/^\/+/, '')
  }

  if (isImage) {
    return `${siteUrl}${normalized}${suffix}`
  }

  const withoutMd = normalized.replace(/\.md$/, '').replace(/\/$/, '')
  const candidateLocale = withoutMd.startsWith('zh-CN/') ? 'zh-CN/' : ''
  const candidatePage = candidateLocale ? withoutMd.slice('zh-CN/'.length) : withoutMd
  if (KNOWN_PAGES.has(candidatePage)) {
    return `${siteUrl}${candidateLocale}${candidatePage}.md${suffix}`
  }
  if (KNOWN_PAGES.has(`${candidatePage}/index`)) {
    return `${siteUrl}${candidateLocale}${candidatePage}/index.md${suffix}`
  }
  return `${siteUrl}${normalized}${suffix}`
}

function cleanMarkdown(raw, currentPage, localePrefix) {
  const { meta, body } = splitFrontmatter(raw)

  // Expand VitePress @include directives first (some sit inside fenced blocks).
  let text = body.replace(/<!--\s*@include:\s*([^>\s]+)\s*-->/g, (_, spec) => readIncludeRegion(spec))
  // Strip auto-sync comments and Vue interactive components.
  text = text.replace(/^<!-- Auto-synced from [^>]+ -->\n+/m, '')
  text = text.replace(/^<ArticlePreview\b[^>]*\/>\n?/gm, '')

  const lines = text.split('\n')
  const out = []
  let fenceChar = null
  let fenceLen = 0
  let inContainer = false
  let inCodeGroup = false

  for (const line of lines) {
    // Keep each tab's environment name attached to its commands in copied Markdown.
    if (!fenceChar && line.trim() === '::: code-group') {
      inCodeGroup = true
      continue
    }
    if (inCodeGroup && !fenceChar && line.trim() === ':::') {
      inCodeGroup = false
      continue
    }
    const fenceMatch = line.match(/^(`{3,}|~{3,})/)
    if (fenceMatch) {
      const marker = fenceMatch[1]
      if (!fenceChar) {
        fenceChar = marker[0]
        fenceLen = marker.length
        const tab = inCodeGroup && line.match(/^(\S+)\s+\[([^\]]+)\]\s*$/)
        if (tab) {
          out.push('**' + tab[2] + '**', '', tab[1])
          continue
        }
      } else if (marker[0] === fenceChar && marker.length >= fenceLen && line.trim() === marker) {
        fenceChar = null
        fenceLen = 0
      }
      out.push(line)
      continue
    }

    if (fenceChar) {
      out.push(line)
      continue
    }

    const containerStart = line.match(/^:::\s+(tip|info|warning|danger|details)(?:\s+(.*))?$/)
    if (containerStart) {
      inContainer = true
      const kind = containerStart[1].toUpperCase()
      const label = (containerStart[2] || '').trim()
      out.push(label ? `> **${kind}: ${label}**` : `> **${kind}**`)
      continue
    }

    if (inContainer && line.trim() === ':::') {
      inContainer = false
      continue
    }

    let cleaned = line
    // Remove VitePress custom heading anchor syntax such as `{#reading-card}`.
    if (/^#{1,6}\s/.test(cleaned)) {
      cleaned = cleaned.replace(/\s+\{#[A-Za-z0-9_-]+\}\s*$/, '')
    }
    // Preserve inline Markdown examples such as `![Setup](setup.png){#setup}`.
    cleaned = cleaned.replace(/(`+).*?\1|(!?\[[^\]]*\]\()([^)\s]+)(\))/g, (match, ticks, pre, target, post) => {
      if (ticks) return match
      const isImage = pre.startsWith('!')
      return `${pre}${resolveDocLink(target, currentPage, localePrefix, isImage)}${post}`
    })

    if (inContainer) {
      out.push(cleaned ? `> ${cleaned}` : '>')
    } else {
      out.push(cleaned)
    }
  }

  const normalized = out.join('\n').replace(/\n{3,}/g, '\n\n').trim()
  return { meta, body: normalized }
}

function extractTitleAndSummary(cleaned, fallbackTitle) {
  const titleMatch = cleaned.body.match(/^#\s+(.+)$/m)
  const title = (titleMatch ? titleMatch[1] : fallbackTitle).trim()
  if (cleaned.meta.description) {
    return { title, summary: cleaned.meta.description }
  }
  const paragraphs = cleaned.body.split(/\n\n+/)
  for (const para of paragraphs) {
    const trimmed = para.trim()
    if (!trimmed) continue
    if (
      trimmed.startsWith('#') ||
      trimmed.startsWith('>') ||
      trimmed.startsWith('!') ||
      trimmed.startsWith('```') ||
      trimmed.startsWith('~~~') ||
      trimmed.startsWith('|') ||
      (trimmed.startsWith('[') && /\b·\b/.test(trimmed))
    ) {
      continue
    }
    const singleLine = trimmed
      .replace(/\[([^\]]+)\]\([^)]+\)/g, '$1')
      .replace(/\[([^\]]+)\]\[[^\]]+\]/g, '$1')
      .replace(/\*\*([^*]+)\*\*/g, '$1')
      .replace(/\s+/g, ' ')
      .replace(/[:：]\s*$/, '')
      .trim()
    if (singleLine) {
      return { title, summary: singleLine }
    }
  }
  return { title, summary: '' }
}

function verifyAllPagesCovered(localeDir) {
  const found = []
  for (const dir of ['guide', 'builtins', 'extending', 'reference']) {
    const fullDir = join(localeDir, dir)
    for (const file of readdirSync(fullDir)) {
      if (!file.endsWith('.md')) continue
      const key = `${dir}/${file.slice(0, -'.md'.length)}`
      found.push(key)
    }
  }
  const missing = found.filter((key) => !KNOWN_PAGES.has(key))
  if (missing.length > 0) {
    throw new Error(`Pages missing from scripts/generate-llms.mjs (${localeDir}): ${missing.join(', ')}`)
  }
}

function buildLocale({ localePrefix, localeDir, isZh }) {
  verifyAllPagesCovered(localeDir)

  const indexLines = []
  const fullChunks = []

  if (isZh) {
    indexLines.push(
      '# Typeast',
      '',
      '> 可扩展的 Markdown 文档渲染与可配置 Word（`.docx`）构建引擎，基于 Pandoc AST、YAML/`StyleSet` 样式体系与 Python 插件扩展。',
      '',
      '给 AI Agent 的快速指引：',
      `- 先阅读 [AI Agent 协作指南](${siteUrl}zh-CN/guide/working-with-agents.md) 了解完整的发现流程、非交互参数、诊断排查与安全编辑红线。`,
      '- 处于已有 Typeast 工作区时，优先使用离线 CLI 获取与已装版本和本地插件完全一致的精确信息：`typeast inspect --json`、`typeast inspect <category> <name> --json`、`typeast inspect pipeline <entry.md> --json`、`typeast check <entry.md> --json`（按项目环境冠以 `uv run` / `poetry run`）。',
      '- 所有文档命令都必须显式传入 Markdown 入口路径；工作区配置在根目录 `pyproject.toml` 的 `[tool.typeast]`，共享样式在 `manuscript/defaults.yml`，章节以独立成段的 `[标题](路径.md){.compose}` 组合。',
      '- 发布后务必核查配套 `.build.json` 中的 `status`、`warnings`（如非阻断的 `invalid_image`）、`word_toc_update`、`word_navigation` 与 `post_publish`；清理 `output-dir` 前务必先执行 `typeast clean --dry-run`。',
      `- 下方所有链接均直接指向清洗后的纯 Markdown（\`.md\`）文件；需一次读取全部中文文档请获取 [llms-full.txt](${siteUrl}zh-CN/llms-full.txt)。`,
      '',
    )
    fullChunks.push(
      '# Typeast 完整文档（简体中文）',
      '',
      `> 自动生成自 Typeast 文档源文件。精简索引见 ${siteUrl}zh-CN/llms.txt，英文完整版见 ${siteUrl}llms-full.txt。`,
    )
  } else {
    indexLines.push(
      '# Typeast',
      '',
      '> Extensible Markdown rendering and configurable Word (`.docx`) document build engine powered by Pandoc AST, declarative YAML/`StyleSet` styling, and Python plugins.',
      '',
      'Quick guidance for AI agents:',
      `- Start with [Working with AI Agents](${siteUrl}guide/working-with-agents.md) for the complete discovery protocol, CLI decision matrix, diagnostic triage, and editing guardrails.`,
      '- Inside an existing Typeast workspace, prefer the offline CLI for exact version- and plugin-aware schemas: `typeast inspect --json`, `typeast inspect <category> <name> --json`, `typeast inspect pipeline <entry.md> --json`, and `typeast check <entry.md> --json` (prefix with `uv run` or `poetry run` as configured).',
      '- Always pass an explicit Markdown template path to document commands; workspace settings live under `[tool.typeast]` in root `pyproject.toml`, shared styles/profiles live in `manuscript/defaults.yml`, and chapters compose via standalone `[Title](path.md){.compose}` paragraphs.',
      '- After publishing, always inspect the matching `.build.json` (`status`, non-blocking `warnings` such as `invalid_image`, `word_toc_update`, `word_navigation`, `post_publish`); always run `typeast clean --dry-run` before cleaning `output-dir`.',
      `- Every link below resolves directly to clean plain Markdown (\`.md\`); for the complete documentation bundle in one fetch, read [llms-full.txt](${siteUrl}llms-full.txt).`,
      '',
    )
    fullChunks.push(
      '# Typeast Complete Documentation',
      '',
      `> Auto-generated from Typeast documentation sources. Concise index: ${siteUrl}llms.txt · Simplified Chinese bundle: ${siteUrl}zh-CN/llms-full.txt`,
    )
  }

  const outDir = localePrefix ? join(publicRoot, localePrefix.replace(/\/$/, '')) : publicRoot
  mkdirSync(outDir, { recursive: true })

  let pageCount = 0
  for (const section of SECTIONS) {
    indexLines.push(`## ${isZh ? section.zh : section.en}`, '')
    for (const page of section.pages) {
      const filePath = join(localeDir, `${page}.md`)
      const raw = readFileSync(filePath, 'utf-8')
      const cleaned = cleanMarkdown(raw, page, localePrefix)
      const { title, summary } = extractTitleAndSummary(cleaned, page)
      const rawUrl = mdUrl(page, localePrefix)
      const webUrl = htmlUrl(page, localePrefix)

      const pageOutPath = join(outDir, `${page}.md`)
      mkdirSync(dirname(pageOutPath), { recursive: true })
      writeFileSync(pageOutPath, `${cleaned.body}\n`, 'utf-8')

      indexLines.push(summary ? `- [${title}](${rawUrl}): ${summary}` : `- [${title}](${rawUrl})`)
      fullChunks.push(`\n---\n\nSource: ${rawUrl} (HTML: ${webUrl})\n\n${cleaned.body}`)
      pageCount += 1
    }
    indexLines.push('')
  }

  if (isZh) {
    indexLines.push(
      '## 可选资源',
      '',
      `- [完整纯 Markdown 文档包](${siteUrl}zh-CN/llms-full.txt): 全部指南、内置扩展与参考手册的单文件合并版`,
      `- [English llms.txt](${siteUrl}llms.txt): 英文精简索引与完整文档入口`,
      '- [GitHub 仓库](https://github.com/chrisis58/typeast): 源码、Issue 与发布记录',
      '- [示例工作区仓库](https://github.com/chrisis58/typeast-examples): 六页期刊论文与数学短稿完整示例',
      '- [PyPI 发行包](https://pypi.org/project/typeast/): Python 发行包页面',
      '',
    )
  } else {
    indexLines.push(
      '## Optional',
      '',
      `- [Complete plain-Markdown bundle](${siteUrl}llms-full.txt): All guides, built-in extension docs, and references in a single file`,
      `- [简体中文 llms.txt](${siteUrl}zh-CN/llms.txt): Simplified Chinese index and full bundle`,
      '- [GitHub repository](https://github.com/chrisis58/typeast): Source code, issues, and releases',
      '- [Examples repository](https://github.com/chrisis58/typeast-examples): Reproducible six-page journal article and math note workspace',
      '- [PyPI package](https://pypi.org/project/typeast/): Published Python distributions',
      '',
    )
  }

  writeFileSync(join(outDir, 'llms.txt'), `${indexLines.join('\n')}`, 'utf-8')
  writeFileSync(join(outDir, 'llms-full.txt'), `${fullChunks.join('\n')}\n`, 'utf-8')
  return pageCount
}

const enPages = buildLocale({ localePrefix: '', localeDir: docsRoot, isZh: false })
const zhPages = buildLocale({
  localePrefix: 'zh-CN/',
  localeDir: join(docsRoot, 'zh-CN'),
  isZh: true,
})

console.log(
  `Generated llms.txt, llms-full.txt, and raw .md pages for en (${enPages} pages) and zh-CN (${zhPages} pages).`,
)
