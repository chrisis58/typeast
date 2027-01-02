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
      'guide/workspace-and-config',
      'guide/writing-and-composition',
      'guide/styling-and-layout',
      'guide/working-with-agents',
    ],
  },
  {
    en: 'Examples',
    zh: '使用案例',
    pages: ['examples/index', 'examples/article', 'examples/tender', 'examples/manual', 'examples/report', 'examples/exam'],
  },
  {
    en: 'Built-in Extensions',
    zh: '内置扩展',
    pages: [
      'builtins/index',
      'builtins/filesystem',
      'builtins/git-review',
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
      'extending/extension-points',
      'extending/plugin-tutorial',
      'extending/renderer',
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
  {
    en: 'Contributing',
    zh: '参与贡献',
    pages: ['contributing/design-principles'],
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
  if (/^(?:https?:|mailto:)/.test(target)) return target
  // Plain Markdown drops VitePress heading IDs. Link to the rendered section for fragments.
  if (target.startsWith('#')) return htmlUrl(currentPage, localePrefix) + target
  const [rawPath, hash] = target.split('#')
  const suffix = hash ? `#${hash}` : ''

  let normalized
  if (rawPath.startsWith('/')) {
    normalized = rawPath.replace(/^\/+/, '')
  } else {
    // Resolve against the Markdown file. Stripping /index first loses its directory.
    const baseDir = posix.dirname(`${localePrefix}${currentPage}`)
    normalized = posix.normalize(posix.join(baseDir === '.' ? '' : baseDir, rawPath)).replace(/^\/+/, '')
  }

  if (isImage) {
    return `${siteUrl}${normalized}${suffix}`
  }

  const withoutMd = normalized.replace(/\.md$/, '').replace(/\/$/, '')
  const candidateLocale = withoutMd.startsWith('zh-CN/') ? 'zh-CN/' : ''
  const candidatePage = candidateLocale ? withoutMd.slice('zh-CN/'.length) : withoutMd
  const page = KNOWN_PAGES.has(candidatePage) ? candidatePage : `${candidatePage}/index`
  if (KNOWN_PAGES.has(page)) {
    return hash ? htmlUrl(page, candidateLocale) + suffix : mdUrl(page, candidateLocale)
  }
  return `${siteUrl}${normalized}${suffix}`
}

function cleanMarkdown(raw, currentPage, localePrefix) {
  const { meta, body } = splitFrontmatter(raw)

  // Expand VitePress @include directives first (some sit inside fenced blocks).
  let text = body.replace(/<!--\s*@include:\s*([^>\s]+)\s*-->/g, (_, spec) => readIncludeRegion(spec))
  // Strip auto-sync comments and Vue interactive components.
  text = text.replace(/^<!-- Auto-synced from [^>]+ -->\n+/m, '')
  text = text.replace(/^<DocumentPreview\b[^>]*\/>\n?/gm, '')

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
    // Keep syntax examples inside code spans, including Markdown links and emphasis.
    const singleLine = trimmed
      .replace(/(`+).*?\1|\[([^\]]+)\](?:\([^)]+\)|\[[^\]]+\])|\*\*([^*]+)\*\*/g,
        (match, ticks, label, bold) => ticks ? match : label ?? bold)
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
  const dirs = new Set([...KNOWN_PAGES].map((page) => posix.dirname(page)))
  for (const dir of dirs) {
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
      '> Typeast 将 Markdown 原稿转换为可编辑的 Word 文档。用 YAML 共享样式，通过 Python 插件扩展解析、渲染与发布流程。',
      '',
      '## 给 AI Agent 的快速指引',
      '',
      `- 先读[协作指南](${siteUrl}zh-CN/guide/working-with-agents.md)，了解如何检查工作区、选择命令、排查诊断并核对交付结果。`,
      '- 用 `typeast inspect --builtins --json` 查看已安装的内置扩展。在可信工作区中，`typeast inspect --json` 还会加载工作区插件。按名查询的示例为 `typeast inspect renderer transform::section --lang zh-CN --json`。',
      '- 从 `pyproject.toml` 或 `--config` 指定文件的 `[tool.typeast]` 读取配置。用实际入口替换示例中的路径。`typeast parse manuscript/main.md --json` 检查组合后的原稿，`typeast inspect pipeline manuscript/main.md --json` 还会预览匹配。加 `--final` 会执行至 `defer`。',
      `- 先对照[格式与版本](${siteUrl}zh-CN/reference/build-report.md)区分 CLI 输出与构建报告。按实际发布路径查找同名 \`.build.json\`，核对 \`status\`、\`warnings\`、\`word_toc_update\`、\`word_navigation\` 和 \`post_publish\`。清理前先运行 \`typeast clean --dry-run\`。`,
      `- 各章节链接指向纯 Markdown 文件。可通过 [llms-full.txt](${siteUrl}zh-CN/llms-full.txt) 一次读取完整中文文档。`,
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
      '> Typeast turns Markdown into editable Word documents. Share styles in YAML and extend parsing, rendering and publication with Python plugins.',
      '',
      '## Quick guidance for AI agents',
      '',
      `- Start with [Working with AI Agents](${siteUrl}guide/working-with-agents.md) to inspect the workspace, choose commands, diagnose failures and verify the result.`,
      '- Use `typeast inspect --builtins --json` for installed built-ins. In a trusted workspace, `typeast inspect --json` also loads workspace plugins. For named help, try `typeast inspect renderer transform::section --json`.',
      '- Read `[tool.typeast]` in `pyproject.toml` or the file selected by `--config`. Use the actual entry path in these commands. `typeast parse manuscript/main.md --json` checks the assembled manuscript. `typeast inspect pipeline manuscript/main.md --json` also previews matches. Adding `--final` executes through `defer`.',
      `- Check the [format and version](${siteUrl}reference/build-report.md) for CLI output and build reports separately. Find the matching \`.build.json\` beside the published file. Check \`status\`, \`warnings\`, \`word_toc_update\`, \`word_navigation\` and \`post_publish\`. Preview cleanup with \`typeast clean --dry-run\`.`,
      `- Section links point to plain Markdown files. Read [llms-full.txt](${siteUrl}llms-full.txt) for the entire English documentation in one file.`,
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

      // Existing guide links are public. Keep both web bookmarks and raw Markdown URLs usable.
      if (page === 'examples/article' || page === 'examples/tender') {
        const legacy = join(outDir, 'guide', `${page.split('/')[1]}-example`)
        const target = `../${page}`
        writeFileSync(`${legacy}.md`, `${cleaned.body}\n`)
        writeFileSync(`${legacy}.html`, `<!doctype html><html lang="${isZh ? 'zh-CN' : 'en'}">
<meta charset="utf-8"><title>${title}</title>
<script>location.replace('${target}' + location.search + location.hash)</script>
<noscript><meta http-equiv="refresh" content="0;url=${target}"></noscript>
<a href="${target}">${title}</a></html>\n`)
      }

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
      `- [完整纯 Markdown 文档包](${siteUrl}zh-CN/llms-full.txt): 包含使用指南、内置扩展、扩展开发、参考手册和贡献者文档`,
      `- [English llms.txt](${siteUrl}llms.txt): 英文精简索引与完整文档入口`,
      '- [GitHub 仓库](https://github.com/chrisis58/typeast): 源码、Issue 与发布记录',
      '- [示例工作区仓库](https://github.com/chrisis58/typeast-examples): 期刊论文、数学短稿、社区图书馆投标文件、PackBox Studio 使用手册、统计月报和考试试卷',
      '- [PyPI 发行包](https://pypi.org/project/typeast/): Python 发行包页面',
      '',
    )
  } else {
    indexLines.push(
      '## Optional',
      '',
      `- [Complete plain-Markdown bundle](${siteUrl}llms-full.txt): Guides, built-ins, extension development, reference and contributor documentation`,
      `- [简体中文 llms.txt](${siteUrl}zh-CN/llms.txt): Simplified Chinese index and full bundle`,
      '- [GitHub repository](https://github.com/chrisis58/typeast): Source code, issues, and releases',
      '- [Examples repository](https://github.com/chrisis58/typeast-examples): Journal article, math note, community library bid, PackBox Studio manual, monthly report and arithmetic exam',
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
