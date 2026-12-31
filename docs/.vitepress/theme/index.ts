import { h } from 'vue'
import { inBrowser, type Theme } from 'vitepress'
import DefaultTheme from 'vitepress/theme'
import DocumentPreview from './DocumentPreview.vue'
import CopyMarkdown from './CopyMarkdown.vue'
import './custom.css'

export default {
  extends: DefaultTheme,
  Layout() {
    return h(DefaultTheme.Layout, null, {
      'doc-before': () => h(CopyMarkdown),
    })
  },
  enhanceApp({ app, router }) {
    app.component('DocumentPreview', DocumentPreview)

    // VitePress handles clicks while the initial page module is still loading.
    // An early route change would hydrate the new page against the old HTML.
    if (inBrowser) {
      let firstRoute = true
      router.onBeforeRouteChange = (to) => {
        if (!firstRoute && !router.route.component) {
          window.location.assign(to)
          return false
        }
        firstRoute = false
      }
    }
  },
} satisfies Theme
