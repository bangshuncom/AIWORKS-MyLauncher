<script setup lang="ts">
// ════════════════════════════════════════════
// 图标选择器（Lucide 图标网格 + 上传图片）
// ════════════════════════════════════════════

import { ref, computed } from 'vue'
import { pickAndCopyImage } from '@/composables/useAssetImagePicker'
import { ICON_GROUPS, ALL_ICON_NAMES } from '@/data/iconRegistry'
import { useI18n } from '@/composables/useI18n'
import AppIcon from '@/components/AppIcon.vue'

const props = defineProps<{
  currentType: string
  currentSource: string
  uploadDir: string
}>()

const emit = defineEmits<{
  (e: 'select-icon', name: string): void
  (e: 'upload', relPath: string): void
}>()

const { t } = useI18n()
const activeTab = ref(ICON_GROUPS[0]?.id ?? '')
const keyword = ref('')

const activeIcons = computed(() => {
  if (keyword.value.trim()) {
    const kw = keyword.value.trim().toLowerCase()
    return ALL_ICON_NAMES.filter(n => n.toLowerCase().includes(kw))
  }
  const group = ICON_GROUPS.find(g => g.id === activeTab.value)
  return group ? group.icons : []
})

async function handleUpload() {
  const rel = await pickAndCopyImage(props.uploadDir)
  if (rel) emit('upload', rel)
}
</script>

<template>
  <div class="icon-picker">
    <!-- 搜索框 -->
    <input
      v-model="keyword"
      class="input icon-search"
      :placeholder="t('icon.search')"
      type="text"
    />

    <!-- 分类标签页（搜索时隐藏） -->
    <div v-if="!keyword.trim()" class="emoji-tabs">
      <button
        v-for="group in ICON_GROUPS"
        :key="group.id"
        class="emoji-tab"
        :class="{ active: activeTab === group.id }"
        @click="activeTab = group.id"
      >{{ t(group.labelKey) }}</button>
    </div>

    <!-- 图标网格 -->
    <div class="emoji-grid">
      <button
        v-for="name in activeIcons"
        :key="name"
        class="emoji-btn"
        :class="{ active: currentType === 'lucide' && currentSource === name }"
        :title="name"
        @click="emit('select-icon', name)"
      >
        <AppIcon :name="name" :size="18" />
      </button>
      <div v-if="activeIcons.length === 0" class="icon-empty">{{ t('icon.noResult') }}</div>
    </div>

    <!-- 上传图片行 -->
    <div class="icon-upload-row">
      <button class="btn" @click="handleUpload"><AppIcon name="Upload" :size="13" /> {{ t('icon.upload') }}</button>
      <span v-if="currentType === 'custom'" class="icon-current">{{ t('icon.customInUse') }}</span>
      <span v-else-if="currentType === 'lucide'" class="icon-current">{{ t('icon.current') }}：{{ currentSource }}</span>
    </div>
  </div>
</template>

<style scoped>
.icon-search {
  width: 100%;
  margin-bottom: 6px;
  font-size: 12px;
}
.emoji-tabs {
  display: flex;
  flex-wrap: wrap;
  gap: 2px;
  margin-bottom: 6px;
}
.emoji-tab {
  padding: 3px 8px;
  font-size: 11.5px;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-sm);
  background: var(--color-bg-card);
  color: var(--color-text-secondary);
  cursor: pointer;
  transition: all var(--transition);
  white-space: nowrap;
}
.emoji-tab:hover {
  border-color: var(--color-primary);
  color: var(--color-primary);
}
.emoji-tab.active {
  border-color: var(--color-primary);
  background: var(--color-primary-bg);
  color: var(--color-primary);
  font-weight: 500;
}
.emoji-grid {
  display: flex;
  flex-wrap: wrap;
  gap: 3px;
  margin-bottom: 8px;
  max-height: 168px;
  overflow-y: auto;
}
.emoji-btn {
  width: 30px;
  height: 30px;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-sm);
  background: var(--color-bg-card);
  color: var(--color-text);
  cursor: pointer;
  display: flex;
  align-items: center;
  justify-content: center;
  transition: all var(--transition);
  padding: 0;
}
.emoji-btn:hover {
  border-color: var(--color-primary);
  background: var(--color-primary-bg);
}
.emoji-btn.active {
  border-color: var(--color-primary);
  background: var(--color-primary-bg);
  box-shadow: 0 0 0 2px var(--color-primary-light);
}
.icon-empty {
  font-size: 12px;
  color: var(--color-text-tertiary);
  padding: 8px;
}
.icon-upload-row {
  display: flex;
  align-items: center;
  gap: 8px;
}
.icon-current {
  font-size: 12px;
  color: var(--color-text-tertiary);
  word-break: break-all;
}
</style>
