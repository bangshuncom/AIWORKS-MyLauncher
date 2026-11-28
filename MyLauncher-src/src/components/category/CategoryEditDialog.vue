<script setup lang="ts">
import AppIcon from '@/components/AppIcon.vue'
// ════════════════════════════════════════════
// 分类编辑弹窗（新建 / 编辑共用）
//
// 刻意做成独立弹窗而不是行内面板：卡片布局里行内面板会把卡片撑变形、
// 还要处理滚动定位；弹窗只负责收集字段，落盘交给 CategoryManager。
// ════════════════════════════════════════════

import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import type { Category, ViewMode } from '@/types'
import { state } from '@/store'
import IconPicker from '@/components/IconPicker.vue'
import { useI18n } from '@/composables/useI18n'
import type { CategoryFormPayload } from './categoryUi'

const props = defineProps<{
  /** 编辑目标；新建时为 null */
  category: Category | null
  isNew: boolean
  /** 新建时默认挂到哪个父分类下（null = 一级分类） */
  defaultParentId: string | null
  /** 已选/已确认保存中（禁用按钮防重复提交） */
  saving?: boolean
}>()

const emit = defineEmits<{
  (e: 'save', payload: CategoryFormPayload): void
  (e: 'close'): void
}>()

const { t } = useI18n()

const name = ref(props.category?.name ?? '')
const parentId = ref<string | null>(props.category ? props.category.parent_id : props.defaultParentId)
const viewMode = ref<ViewMode>(props.category?.view_mode ?? 'icon_grid')
const hidden = ref(!!props.category?.hidden)
const syncChildren = ref(false)
const icon = ref<{ type: 'lucide' | 'custom' | 'builtin'; source: string } | null>(
  props.category?.icon ? { type: props.category.icon.type as 'lucide' | 'custom' | 'builtin', source: props.category.icon.source } : null,
)

const iconType = computed(() => icon.value?.type ?? '')
const iconSource = computed(() => icon.value?.source ?? '')
const canSave = computed(() => name.value.trim().length > 0 && !props.saving)

// 父分类候选：排除自身及所有子孙（防循环引用）
const parentOptions = computed(() => {
  const excluded = new Set<string>()
  if (props.category) {
    excluded.add(props.category.id)
    const collect = (pid: string) => {
      state.categories
        .filter(c => c.parent_id === pid)
        .forEach(c => { excluded.add(c.id); collect(c.id) })
    }
    collect(props.category.id)
  }
  const result: { id: string; name: string; depth: number }[] = []
  const visit = (pid: string | null, depth: number) => {
    state.categories
      .filter(c => c.parent_id === pid && !excluded.has(c.id))
      .sort((a, b) => a.sort_order - b.sort_order)
      .forEach(c => {
        result.push({ id: c.id, name: c.name, depth })
        visit(c.id, depth + 1)
      })
  }
  visit(null, 0)
  return result
})

function submit() {
  if (!canSave.value) return
  emit('save', {
    name: name.value.trim(),
    parent_id: parentId.value,
    view_mode: viewMode.value,
    hidden: hidden.value,
    icon: icon.value,
    syncChildren: !props.isNew && syncChildren.value,
  })
}

function onKeydown(e: KeyboardEvent) {
  if (e.key === 'Escape') {
    e.stopPropagation()
    emit('close')
  } else if (e.key === 'Enter' && (e.target as HTMLElement)?.tagName !== 'TEXTAREA') {
    e.preventDefault()
    submit()
  }
}

onMounted(() => window.addEventListener('keydown', onKeydown))
onBeforeUnmount(() => window.removeEventListener('keydown', onKeydown))
</script>

<template>
  <div class="dialog-overlay cat-edit-overlay" @click.self="emit('close')" @contextmenu.prevent>
    <div class="dialog cat-edit-dialog">
      <div class="dialog-header">
        <span>{{ isNew ? t('cat.edit.new') : t('cat.edit.edit') }}</span>
        <button class="btn btn-icon" @click="emit('close')"><AppIcon name="X" :size="14" /></button>
      </div>

      <div class="dialog-body">
        <div class="section-title">{{ t('cat.edit.icon') }}</div>
        <IconPicker
          :current-type="iconType"
          :current-source="iconSource"
          upload-dir="icons/custom"
          @select-icon="(name: string) => (icon = { type: 'lucide', source: name })"
          @upload="(rel: string) => (icon = { type: 'custom', source: rel })"
        />

        <div class="cat-edit-fields">
          <div class="form-row">
            <label class="form-label">{{ t('cat.edit.name') }}</label>
            <input v-model="name" class="input" autofocus :placeholder="t('cat.edit.namePlaceholder')" />
          </div>
          <div class="form-row">
            <label class="form-label">{{ t('cat.edit.parent') }}</label>
            <select v-model="parentId" class="select">
              <option :value="null">{{ t('cat.edit.parentNone') }}</option>
              <option v-for="opt in parentOptions" :key="opt.id" :value="opt.id">
                {{ '  '.repeat(opt.depth) }}{{ opt.depth > 0 ? '└ ' : '' }}{{ opt.name }}
              </option>
            </select>
          </div>
          <div class="form-row">
            <label class="form-label">{{ t('cat.edit.viewMode') }}</label>
            <select v-model="viewMode" class="select">
              <option value="vertical_card">{{ t('cat.manager.viewMode.vertical_card') }}</option>
              <option value="horizontal_card">{{ t('cat.manager.viewMode.horizontal_card') }}</option>
              <option value="icon_grid">{{ t('cat.manager.viewMode.icon_grid') }}</option>
              <option value="table">{{ t('cat.manager.viewMode.table') }}</option>
              <option value="waterfall">{{ t('cat.manager.viewMode.waterfall') }}</option>
            </select>
          </div>
          <div class="form-row" v-if="!isNew">
            <label class="form-label"></label>
            <label class="check-line">
              <input type="checkbox" v-model="syncChildren" />
              <span>{{ t('cat.edit.syncChildren') }}</span>
            </label>
          </div>
          <div class="form-row">
            <label class="form-label"></label>
            <label class="check-line" :title="t('cat.edit.hiddenTitle')">
              <input type="checkbox" v-model="hidden" />
              <span>{{ t('cat.edit.hidden') }}</span>
            </label>
          </div>
        </div>
      </div>

      <div class="dialog-footer">
        <button class="btn" @click="emit('close')">{{ t('common.cancel') }}</button>
        <button class="btn btn-primary" :disabled="!canSave" @click="submit">{{ t('common.save') }}</button>
      </div>
    </div>
  </div>
</template>

<style scoped>
/* 盖在分类管理弹窗之上 */
.cat-edit-overlay {
  z-index: 1100;
}

.cat-edit-dialog {
  width: 520px;
  max-height: 86vh;
}

.cat-edit-fields {
  margin-top: 14px;
  padding-top: 12px;
  border-top: 1px solid var(--color-border-light);
}

.check-line {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 6px 0;
  font-size: 12px;
  color: var(--color-text-secondary);
  cursor: pointer;
  user-select: none;
}

.check-line input[type='checkbox'] {
  accent-color: var(--color-primary);
  cursor: pointer;
}
</style>
