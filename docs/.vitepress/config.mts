import { defineConfig, type PageData } from 'vitepress'

const repoUrl = 'https://github.com/chrisis58/typeast'

const contributing = {
  text: 'Contributing',
  items: [
    { text: 'Design principles', link: '/contributing/design-principles' },
    { text: 'Contribution guide', link: `${repoUrl}/blob/main/CONTRIBUTING.md` },
  ],
}

const contributingZh = {
  text: '参与贡献',
  items: [
    { text: '设计原则', link: '/zh-CN/contributing/design-principles' },
    { text: '贡献指南', link: `${repoUrl}/blob/main/CONTRIBUTING.zh-CN.md` },
  ],
}

function editLinkPattern({ filePath, frontmatter }: PageData): string {
  const source = frontmatter.helpSource ?? `docs/${filePath}`
  return `https://github.com/chrisis58/typeast/edit/main/${source}`
}

export default defineConfig({
  title: 'Typeast',
  base: process.env.VITEPRESS_BASE || '/typeast/',
  cleanUrls: true,
  // Agent-facing Markdown is already served as static content.
  srcExclude: ['public/**'],
  lastUpdated: true,

  head: [
    ['link', { rel: 'icon', type: 'image/svg+xml', href: '/typeast/logo.svg' }],
    ['link', { rel: 'alternate', type: 'text/plain', title: 'LLMs.txt', href: '/typeast/llms.txt' }],
  ],

  themeConfig: {
    logo: '/logo.svg',
    socialLinks: [{ icon: 'github', link: repoUrl }],
    search: {
      provider: 'local',
      options: {
        locales: {
          'zh-CN': {
            translations: {
              button: {
                buttonText: '搜索文档',
                buttonAriaLabel: '搜索文档',
              },
              modal: {
                noResultsText: '无法找到相关结果',
                resetButtonTitle: '清除查询条件',
                footer: {
                  selectText: '选择',
                  navigateText: '切换',
                  closeText: '关闭',
                },
              },
            },
          },
        },
      },
    },
  },

  locales: {
    root: {
      label: 'English',
      lang: 'en-US',
      description: 'Extensible Markdown rendering and configurable Word document builds',
      themeConfig: {
        nav: [
          { text: 'Guide', link: '/guide/what-is-typeast', activeMatch: '/guide/' },
          { text: 'Examples', link: '/examples/', activeMatch: '/examples/' },
          { text: 'Built-ins', link: '/builtins/', activeMatch: '/builtins/' },
          { text: 'Extending', link: '/extending/architecture', activeMatch: '/extending/' },
          { text: 'Reference', link: '/reference/cli', activeMatch: '/reference/' },
        ],
        sidebar: {
          '/guide/': [
            {
              text: 'Getting Started',
              items: [
                { text: 'What is Typeast?', link: '/guide/what-is-typeast' },
                { text: 'Quick Start', link: '/guide/getting-started' },
                { text: 'Workspace & Configuration', link: '/guide/workspace-and-config' },
              ],
            },
            {
              text: 'Authoring & Collaboration',
              items: [
                { text: 'Writing & Composition', link: '/guide/writing-and-composition' },
                { text: 'Styling & Page Layout', link: '/guide/styling-and-layout' },
                { text: 'Working with AI Agents', link: '/guide/working-with-agents' },
              ],
            },
          ],
          '/examples/': [
            {
              text: 'Examples',
              items: [
                { text: 'Overview', link: '/examples/' },
                { text: 'Journal Article', link: '/examples/article' },
                { text: 'Tender Document', link: '/examples/tender' },
                { text: 'User Manual', link: '/examples/manual' },
                { text: 'Monthly Report', link: '/examples/report' },
                { text: 'Arithmetic Exam', link: '/examples/exam' },
              ],
            },
          ],
          '/builtins/': [
            {
              text: 'Built-in Extensions',
              items: [
                { text: 'Overview & Discovery', link: '/builtins/' },
              ],
            },
            {
              text: 'Input Providers',
              items: [
                { text: 'Workspace files', link: '/builtins/filesystem' },
                { text: 'Git input and change review', link: '/builtins/git-review' },
              ],
            },
            {
              text: 'Parsers',
              items: [
                { text: 'Composable Markdown parser', link: '/builtins/composable-markdown' },
                { text: 'Composition links', link: '/builtins/compose' },
              ],
            },
            {
              text: 'Renderer',
              items: [
                { text: 'Running title', link: '/builtins/running-title' },
                { text: 'Independent sections', link: '/builtins/section' },
                { text: 'Keep a group together', link: '/builtins/keep-together' },
                { text: 'Table header rules', link: '/builtins/table-header' },
                { text: 'Page layout and defaults', link: '/builtins/layout' },
              ],
            },
            {
              text: 'Lifecycle Hooks',
              items: [
                { text: 'blank-compact', link: '/builtins/blank-compact' },
                { text: 'numbered-references', link: '/builtins/numbered-references' },
                { text: 'svg-rasterize', link: '/builtins/svg-rasterize' },
                { text: 'word-update', link: '/builtins/word-update' },
                { text: 'export-pdf', link: '/builtins/export-pdf' },
                { text: 'close-output & open-output', link: '/builtins/output' },
              ],
            },
          ],
          '/extending/': [
            {
              text: 'Extension Development',
              items: [
                { text: 'Rendering Pipeline & Architecture', link: '/extending/architecture' },
                { text: 'Choosing a plugin extension point', link: '/extending/extension-points' },
                { text: 'Build a Plugin (Tutorial)', link: '/extending/plugin-tutorial' },
                { text: 'Renderer', link: '/extending/renderer' },
                { text: 'Metadata & CLI Options', link: '/extending/metadata-and-cli' },
                { text: 'Lifecycle Hooks, Styles & Packaging', link: '/extending/lifecycle-and-hooks' },
                { text: 'Postprocessing & Word Automation', link: '/extending/word-and-postprocess' },
              ],
            },
          ],
          '/reference/': [
            {
              text: 'Reference',
              items: [
                { text: 'CLI Commands', link: '/reference/cli' },
                { text: 'Build Report & Diagnostics', link: '/reference/build-report' },
                { text: 'DOCX Configuration & Styles', link: '/reference/docx-options' },
                { text: 'Python API', link: '/reference/python-api' },
              ],
            },
            contributing,
          ],
          '/contributing/': [contributing],
        },
        editLink: {
          pattern: editLinkPattern,
          text: 'Edit this page on GitHub',
        },
        footer: {
          message:
            'Released under the Apache 2.0 License · For AI agents: <a href="/typeast/llms.txt">llms.txt</a> · <a href="/typeast/llms-full.txt">llms-full.txt</a>',
          copyright: 'Copyright © 2026 Typeast Contributors',
        },
      },
    },

    'zh-CN': {
      label: '简体中文',
      lang: 'zh-CN',
      link: '/zh-CN/',
      description: '可扩展的 Markdown 文档渲染与可配置 Word 构建引擎',
      themeConfig: {
        nav: [
          { text: '使用指南', link: '/zh-CN/guide/what-is-typeast', activeMatch: '/zh-CN/guide/' },
          { text: '使用案例', link: '/zh-CN/examples/', activeMatch: '/zh-CN/examples/' },
          { text: '内置扩展', link: '/zh-CN/builtins/', activeMatch: '/zh-CN/builtins/' },
          { text: '扩展开发', link: '/zh-CN/extending/architecture', activeMatch: '/zh-CN/extending/' },
          { text: '参考手册', link: '/zh-CN/reference/cli', activeMatch: '/zh-CN/reference/' },
        ],
        sidebar: {
          '/zh-CN/guide/': [
            {
              text: '开始使用',
              items: [
                { text: '什么是 Typeast', link: '/zh-CN/guide/what-is-typeast' },
                { text: '快速开始', link: '/zh-CN/guide/getting-started' },
                { text: '工作区与配置体系', link: '/zh-CN/guide/workspace-and-config' },
              ],
            },
            {
              text: '写作、排版与协作',
              items: [
                { text: '正文写作与多文件组合', link: '/zh-CN/guide/writing-and-composition' },
                { text: '样式定义与页面布局', link: '/zh-CN/guide/styling-and-layout' },
                { text: 'AI Agent 协作指南', link: '/zh-CN/guide/working-with-agents' },
              ],
            },
          ],
          '/zh-CN/examples/': [
            {
              text: '使用案例',
              items: [
                { text: '案例总览', link: '/zh-CN/examples/' },
                { text: '期刊论文', link: '/zh-CN/examples/article' },
                { text: '投标文件', link: '/zh-CN/examples/tender' },
                { text: '使用手册', link: '/zh-CN/examples/manual' },
                { text: '统计月报', link: '/zh-CN/examples/report' },
                { text: '考试试卷', link: '/zh-CN/examples/exam' },
              ],
            },
          ],
          '/zh-CN/builtins/': [
            {
              text: '内置扩展',
              items: [
                { text: '总览与离线查询', link: '/zh-CN/builtins/' },
              ],
            },
            {
              text: '输入提供器',
              items: [
                { text: '工作区文件输入', link: '/zh-CN/builtins/filesystem' },
                { text: 'Git 输入与差异审阅', link: '/zh-CN/builtins/git-review' },
              ],
            },
            {
              text: '解析器',
              items: [
                { text: 'Composable Markdown 解析器', link: '/zh-CN/builtins/composable-markdown' },
                { text: '组合链接', link: '/zh-CN/builtins/compose' },
              ],
            },
            {
              text: '渲染器',
              items: [
                { text: '页眉标题', link: '/zh-CN/builtins/running-title' },
                { text: '独立分节', link: '/zh-CN/builtins/section' },
                { text: '同页组', link: '/zh-CN/builtins/keep-together' },
                { text: '表头横线', link: '/zh-CN/builtins/table-header' },
                { text: '页面布局与默认设置', link: '/zh-CN/builtins/layout' },
              ],
            },
            {
              text: '生命周期 Hook',
              items: [
                { text: 'blank-compact（中文空格整理）', link: '/zh-CN/builtins/blank-compact' },
                { text: 'numbered-references（图、表和公式引用）', link: '/zh-CN/builtins/numbered-references' },
                { text: 'svg-rasterize（SVG 栅格化）', link: '/zh-CN/builtins/svg-rasterize' },
                { text: 'word-update（Word 域更新）', link: '/zh-CN/builtins/word-update' },
                { text: 'export-pdf（导出 PDF）', link: '/zh-CN/builtins/export-pdf' },
                { text: 'close-output & open-output', link: '/zh-CN/builtins/output' },
              ],
            },
          ],
          '/zh-CN/extending/': [
            {
              text: '扩展开发',
              items: [
                { text: '渲染管线与核心架构', link: '/zh-CN/extending/architecture' },
                { text: '如何选择插件接入点', link: '/zh-CN/extending/extension-points' },
                { text: '从零开发插件', link: '/zh-CN/extending/plugin-tutorial' },
                { text: '渲染器 Renderer', link: '/zh-CN/extending/renderer' },
                { text: '元数据与命令行参数', link: '/zh-CN/extending/metadata-and-cli' },
                { text: '生命周期 Hook、样式集与打包', link: '/zh-CN/extending/lifecycle-and-hooks' },
                { text: '后处理与 Word 自动化', link: '/zh-CN/extending/word-and-postprocess' },
              ],
            },
          ],
          '/zh-CN/reference/': [
            {
              text: '参考手册',
              items: [
                { text: 'CLI 命令行参考', link: '/zh-CN/reference/cli' },
                { text: '构建报告与诊断码', link: '/zh-CN/reference/build-report' },
                { text: 'DOCX 配置与样式速查', link: '/zh-CN/reference/docx-options' },
                { text: 'Python API 参考', link: '/zh-CN/reference/python-api' },
              ],
            },
            contributingZh,
          ],
          '/zh-CN/contributing/': [contributingZh],
        },
        editLink: {
          pattern: editLinkPattern,
          text: '在 GitHub 上编辑此页',
        },
        outline: {
          label: '页面导航',
        },
        docFooter: {
          prev: '上一页',
          next: '下一页',
        },
        lastUpdated: {
          text: '最后更新于',
        },
        returnToTopLabel: '回到顶部',
        sidebarMenuLabel: '菜单',
        darkModeSwitchLabel: '主题',
        footer: {
          message:
            '基于 Apache 2.0 许可证发布 · 面向 AI Agent：<a href="/typeast/zh-CN/llms.txt">llms.txt</a> · <a href="/typeast/zh-CN/llms-full.txt">llms-full.txt</a>',
          copyright: 'Copyright © 2026 Typeast Contributors',
        },
      },
    },
  },
})
