<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useData, withBase } from 'vitepress'

const { lang, page } = useData()
const zh = computed(() => lang.value === 'zh-CN')

const visible = computed(() => {
  if (page.value.isNotFound) return false
  const rel = page.value.relativePath || ''
  return /^(?:zh-CN\/)?(?:guide|examples|builtins|extending|reference|contributing)\/.+\.md$/.test(rel)
})

const mdHref = computed(() => withBase('/' + page.value.relativePath))
const llmsHref = computed(() => withBase(zh.value ? '/zh-CN/llms.txt' : '/llms.txt'))

const status = ref<'idle' | 'copying' | 'copied' | 'error'>('idle')
let resetTimer: ReturnType<typeof setTimeout> | undefined

function clearReset() {
  if (resetTimer !== undefined) {
    clearTimeout(resetTimer)
    resetTimer = undefined
  }
}

watch(
  () => page.value.relativePath,
  () => {
    clearReset()
    status.value = 'idle'
  },
)

onBeforeUnmount(clearReset)

async function writeClipboard(text: string) {
  if (navigator.clipboard?.writeText) {
    await navigator.clipboard.writeText(text)
    return
  }
  const textarea = document.createElement('textarea')
  textarea.value = text
  textarea.setAttribute('readonly', '')
  textarea.style.position = 'fixed'
  textarea.style.opacity = '0'
  document.body.appendChild(textarea)
  textarea.select()
  const ok = document.execCommand('copy')
  document.body.removeChild(textarea)
  if (!ok) throw new Error('Clipboard copy failed')
}

async function copyMarkdown() {
  if (status.value === 'copying') return
  clearReset()
  status.value = 'copying'
  try {
    const response = await fetch(mdHref.value)
    if (!response.ok) throw new Error(`HTTP ${response.status}`)
    const text = await response.text()
    await writeClipboard(text)
    status.value = 'copied'
  } catch {
    status.value = 'error'
  }
  resetTimer = setTimeout(() => {
    status.value = 'idle'
    resetTimer = undefined
  }, 2000)
}

const buttonLabel = computed(() => {
  if (status.value === 'copying') return zh.value ? '复制中…' : 'Copying…'
  if (status.value === 'copied') return zh.value ? '已复制 Markdown' : 'Copied Markdown'
  if (status.value === 'error') return zh.value ? '复制失败' : 'Copy failed'
  return zh.value ? '复制 Markdown' : 'Copy Markdown'
})
</script>

<template>
  <div v-if="visible" class="md-actions" role="region" :aria-label="zh ? 'Markdown 与 AI 工具操作' : 'Markdown and AI tools'">
    <button
      type="button"
      class="md-copy-btn"
      :class="{ 'is-copied': status === 'copied', 'is-error': status === 'error' }"
      :disabled="status === 'copying'"
      :aria-live="'polite'"
      @click="copyMarkdown"
    >
      <svg v-if="status === 'copied'" viewBox="0 0 16 16" width="14" height="14" aria-hidden="true">
        <path fill="currentColor" d="M13.78 4.22a.75.75 0 0 1 0 1.06l-7.25 7.25a.75.75 0 0 1-1.06 0L2.22 9.28a.75.75 0 1 1 1.06-1.06L6 10.94l6.72-6.72a.75.75 0 0 1 1.06 0Z" />
      </svg>
      <svg v-else viewBox="0 0 16 16" width="14" height="14" aria-hidden="true">
        <path fill="currentColor" d="M0 6.75C0 5.784.784 5 1.75 5h1.5a.75.75 0 0 1 0 1.5h-1.5a.25.25 0 0 0-.25.25v7.5c0 .138.112.25.25.25h7.5a.25.25 0 0 0 .25-.25v-1.5a.75.75 0 0 1 1.5 0v1.5A1.75 1.75 0 0 1 9.25 16h-7.5A1.75 1.75 0 0 1 0 14.25Z" />
        <path fill="currentColor" d="M5 1.75C5 .784 5.784 0 6.75 0h7.5C15.216 0 16 .784 16 1.75v7.5A1.75 1.75 0 0 1 14.25 11h-7.5A1.75 1.75 0 0 1 5 9.25Zm1.75-.25a.25.25 0 0 0-.25.25v7.5c0 .138.112.25.25.25h7.5a.25.25 0 0 0 .25-.25v-7.5a.25.25 0 0 0-.25-.25Z" />
      </svg>
      <span>{{ buttonLabel }}</span>
    </button>
    <a class="md-link" :href="mdHref" target="_blank" rel="noopener">
      {{ zh ? '查看 .md' : 'View .md' }} ↗
    </a>
    <a class="md-link" :href="llmsHref" target="_blank" rel="noopener">
      llms.txt ↗
    </a>
  </div>
</template>

<style scoped>
.md-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
  margin-bottom: 12px;
  font-size: 12px;
  line-height: 1;
}

.md-copy-btn,
.md-link {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 5px 10px;
  border-radius: 6px;
  border: 1px solid var(--vp-c-divider);
  background: var(--vp-c-bg-soft);
  color: var(--vp-c-text-2);
  font-weight: 500;
  text-decoration: none;
  cursor: pointer;
  transition: color 0.15s, border-color 0.15s, background-color 0.15s;
}

.md-copy-btn:hover,
.md-copy-btn:focus-visible,
.md-link:hover,
.md-link:focus-visible {
  color: var(--vp-c-brand-1);
  border-color: var(--vp-c-brand-1);
}

.md-copy-btn.is-copied {
  color: var(--vp-c-green-1, #15803d);
  border-color: var(--vp-c-green-1, #15803d);
}

.md-copy-btn.is-error {
  color: var(--vp-c-danger-1, #dc2626);
  border-color: var(--vp-c-danger-1, #dc2626);
}

.md-copy-btn:disabled {
  opacity: 0.7;
  cursor: wait;
}

@media (max-width: 640px) {
  .md-actions {
    justify-content: flex-start;
  }
}
</style>
