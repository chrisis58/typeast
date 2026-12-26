<script setup lang="ts">
import { computed, ref } from 'vue'
import { useData } from 'vitepress'

const props = defineProps<{ base: string }>()
const { lang, frontmatter } = useData()
const zh = computed(() => lang.value === 'zh-CN')
const pages = computed(() => frontmatter.value.layout === 'home' ? [1, 4, 5] : [1, 2, 3, 4, 5, 6])
const labels = computed(() => zh.value
  ? ['首页与摘要', '研究背景', '插图与代码', '编号公式', '图表与数据', '参考文献']
  : ['Title page', 'Motivation', 'Figure and code', 'Equations', 'Plot and table', 'References'])
const viewer = ref<HTMLDialogElement>()
const current = ref(1)
const image = (page: number) => props.base + '/paper-' + page + '.png'
const label = (page: number) => (zh.value ? '第 ' + page + ' 页' : 'Page ' + page) + ' · ' + labels.value[page - 1]

function open(event: MouseEvent, page: number) {
  if (!viewer.value?.showModal || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return
  event.preventDefault()
  current.value = page
  viewer.value.showModal()
}

function step(delta: number) {
  current.value = Math.min(labels.value.length, Math.max(1, current.value + delta))
}
</script>

<template>
  <div class="paper-pages">
    <a v-for="page in pages" :key="page" :href="image(page)" :aria-label="label(page)"
       @click="open($event, page)">
      <img :src="image(page)" alt="" width="849" height="1200" loading="lazy" />
      <span><b>{{ String(page).padStart(2, '0') }}</b> {{ labels[page - 1] }}</span>
    </a>
  </div>
  <dialog ref="viewer" class="page-viewer" :aria-label="zh ? '论文预览' : 'Article preview'"
          @keydown.left.prevent="step(-1)" @keydown.right.prevent="step(1)"
          @click.self="viewer?.close()">
    <div class="page-controls">
      <button type="button" :aria-disabled="current === 1" :aria-label="zh ? '上一页' : 'Previous page'" @click="step(-1)">←</button>
      <a :href="image(current)" aria-live="polite" target="_blank" rel="noopener"
         :title="zh ? '查看原图' : 'Open full-size page'">{{ label(current) }} ↗</a>
      <button type="button" :aria-disabled="current === labels.length" :aria-label="zh ? '下一页' : 'Next page'" @click="step(1)">→</button>
      <button type="button" autofocus :aria-label="zh ? '关闭' : 'Close'" @click="viewer?.close()">×</button>
    </div>
    <img :key="current" :src="image(current)" :alt="label(current)" loading="lazy" width="849" height="1200" />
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
