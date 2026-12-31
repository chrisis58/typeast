<script setup lang="ts">
import { computed, ref } from 'vue'
import { useData } from 'vitepress'

type Page = [number, string, string, string, boolean?] // page, image stem, English, Chinese, featured
const props = defineProps<{ base: string, pages: Page[] }>()
const { lang, frontmatter } = useData()
const zh = computed(() => lang.value === 'zh-CN')
const pages = computed(() => props.pages.map(([number, file, en, cn, featured], index) => ({
  number, index, featured,
  image: `${props.base}/${file}.png`,
  title: zh.value ? cn : en,
  label: zh.value ? `第 ${number} 页 · ${cn}` : `Page ${number} · ${en}`,
})))
const thumbnails = computed(() => frontmatter.value.layout === 'home' || frontmatter.value.featuredOnly
  ? pages.value.filter(page => page.featured) : pages.value)
const viewer = ref<HTMLDialogElement>()
const current = ref(0)
const selected = computed(() => pages.value[current.value])

function open(event: MouseEvent, page: number) {
  if (!viewer.value?.showModal || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return
  event.preventDefault()
  current.value = page
  viewer.value.showModal()
}

function step(delta: number) {
  current.value = Math.min(pages.value.length - 1, Math.max(0, current.value + delta))
}
</script>

<template>
  <div class="paper-pages">
    <a v-for="page in thumbnails" :key="page.number" :href="page.image" :aria-label="page.label"
       @click="open($event, page.index)">
      <img :src="page.image" alt="" width="849" height="1200" loading="lazy" />
      <span><b>{{ String(page.number).padStart(2, '0') }}</b> {{ page.title }}</span>
    </a>
  </div>
  <dialog ref="viewer" class="page-viewer" :aria-label="zh ? '文档预览' : 'Document preview'"
          @keydown.left.prevent="step(-1)" @keydown.right.prevent="step(1)"
          @click.self="viewer?.close()">
    <div class="page-controls">
      <button type="button" :aria-disabled="current === 0" :aria-label="zh ? '上一页' : 'Previous page'" @click="step(-1)">←</button>
      <a :href="selected.image" aria-live="polite" target="_blank" rel="noopener"
         :title="zh ? '查看原图' : 'Open full-size page'">{{ selected.label }} ↗</a>
      <button type="button" :aria-disabled="current === pages.length - 1" :aria-label="zh ? '下一页' : 'Next page'" @click="step(1)">→</button>
      <button type="button" autofocus :aria-label="zh ? '关闭' : 'Close'" @click="viewer?.close()">×</button>
    </div>
    <img :key="current" :src="selected.image" :alt="selected.label" loading="lazy" width="849" height="1200" />
  </dialog>
</template>

<style scoped>
.paper-pages {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 20px 3%;
  margin: 24px 0;
}
.paper-pages a {
  color: var(--vp-c-text-2);
  text-decoration: none;
  font-size: 14px;
  line-height: 1.4;
}
.paper-pages img {
  width: 100%;
  height: auto;
  margin-bottom: 10px;
  border-radius: 3px;
  box-shadow: 0 0 0 1px var(--vp-c-divider), 0 4px 12px #0f172a14;
}
.paper-pages b {
  color: var(--vp-c-brand-1);
  margin-right: 4px;
  font-variant-numeric: tabular-nums;
}
.paper-pages a:hover img, .paper-pages a:focus-visible img {
  outline: 2px solid var(--vp-c-brand-1);
}
.page-viewer {
  position: fixed;
  margin: auto;
  padding: 0;
  border: 0;
  border-radius: 6px;
  background: var(--vp-c-bg);
  color: var(--vp-c-text-1);
  max-width: 96vw;
  max-height: 96dvh;
}
.page-viewer::backdrop { background: #0f172acc; }
.page-viewer img {
  width: min(849px, 96vw, calc((96dvh - 56px) * .7075));
  min-width: min(96vw, 340px);
  height: auto;
  margin: auto;
}
.page-controls {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 6px;
  font-size: 13px;
}
.page-controls a { flex: 1; text-align: center; }
.page-controls button {
  width: 40px;
  height: 40px;
  border-radius: 5px;
  font-size: 21px;
}
.page-controls button:not([aria-disabled="true"]):hover { background: var(--vp-c-brand-soft); }
.page-controls button[aria-disabled="true"] { opacity: .35; cursor: default; }
.page-controls button:focus-visible { outline: 2px solid var(--vp-c-brand-1); }
@media (max-width: 540px) {
  .paper-pages { gap: 14px 10px; }
  .paper-pages a { font-size: 12px; }
  .paper-pages b { display: block; }
  .page-controls { font-size: 12px; }
}
</style>
