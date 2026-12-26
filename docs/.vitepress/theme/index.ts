import type { Theme } from 'vitepress'
import DefaultTheme from 'vitepress/theme'
import ArticlePreview from './ArticlePreview.vue'
import './custom.css'

export default {
  extends: DefaultTheme,
  enhanceApp({ app }) {
    app.component('ArticlePreview', ArticlePreview)
  },
} satisfies Theme
