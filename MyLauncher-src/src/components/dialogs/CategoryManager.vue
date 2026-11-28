<script setup lang="ts">
import AppIcon from '@/components/AppIcon.vue'
// ════════════════════════════════════════════
// 分类管理
//
// 布局：一级分类 = 卡片（可拖动排序 / 可拖进别的卡片），
//       卡片内是二级分类卡片网格（同样可拖动），二级卡片内才是 ul/li 树。
//       所有卡片默认折叠，头部 ▸ 展开。
// 编辑：统一走弹窗（CategoryEditDialog），不再在行内展开表单。
// 交互：点击卡片或子项多选（Shift 连选 / Ctrl+A 全选），点名称打开编辑。
//
// 拖拽编排在 useCategoryDrag，卡片与子树的渲染分别在
// CategoryCard / CategoryTree，三者通过 CATEGORY_UI 上下文通信。
// 弹窗尺寸可拖拽调整，并记忆到 localStorage（useResizableDialog）。
// ════════════════════════════════════════════

import { computed, onBeforeUnmount, onMounted, provide, ref } from 'vue'
import {
  state, getTopCategories, getSubCategories, getCategoryById,
  addCategory, updateCategory, deleteCategory, setCategoryIcon,
  moveCategories, batchUpdateCategories, applyViewModeToDescendants,
  collectCategoryAndDescendants, resolveCategoryIcon,
} from '@/store'
import * as api from '@/api'
import type { Category, ViewMode } from '@/types'
import CategoryCard from '@/components/category/CategoryCard.vue'
import CategoryEditDialog from '@/components/category/CategoryEditDialog.vue'
import { CATEGORY_UI, type CategoryFormPayload } from '@/components/category/categoryUi'
import { useCategoryDrag, DROP_END, type DropTarget } from '@/composables/useCategoryDrag'
import { useResizableDialog } from '@/composables/useResizableDialog'
import DeleteCategoryDialog from './DeleteCategoryDialog.vue'
import { useI18n } from '@/composables/useI18n'

const props = defineProps<{
  initialEditId?: string
  initialNewParentId?: string | null
}>()

defineEmits<{ (e: 'close'): void }>()

const { t } = useI18n()

// ─── 基础数据 ───

const topCategories = computed(() => getTopCategories())
const bodyRef = ref<HTMLElement | null>(null)

// ─── 折叠状态：默认全折叠，只在本次弹窗内记忆 ───

const expandedIds = ref<Set<string>>(new Set())

function isExpanded(id: string): boolean {
  return expandedIds.value.has(id)
}

function toggleExpanded(id: string) {
  const next = new Set(expandedIds.value)
  if (next.has(id)) next.delete(id)
  else next.add(id)
  expandedIds.value = next
}

/** 一键展开/折叠：有任意展开项时先全收起，否则全部展开 */
const anyExpanded = computed(() => expandedIds.value.size > 0)

function toggleExpandAll() {
  expandedIds.value = anyExpanded.value ? new Set() : new Set(flatTree.value.map(c => c.id))
}

/**
 * 展开某分类的祖先链，让它在新位置可见。
 * 折叠卡片里新建/拖入东西后不展开，用户会以为"操作没生效"。
 */
function revealCategory(id: string, includeSelf = false) {
  const next = new Set(expandedIds.value)
  let cur = getCategoryById(id)
  if (cur && includeSelf) next.add(cur.id)
  while (cur?.parent_id) {
    next.add(cur.parent_id)
    cur = getCategoryById(cur.parent_id)
  }
  expandedIds.value = next
}

// ─── 弹窗尺寸（可拖拽调整 + 记忆） ───

const {
  style: dialogStyle, compact: dialogCompact, resizing: dialogResizing,
  startResize, resetSize,
} = useResizableDialog({
  storageKey: 'mylauncher.catManager.size',
  defaultWidth: 1180,
  defaultHeight: Math.min(880, Math.round(window.innerHeight * 0.84)),
  minWidth: 720,
  minHeight: 420,
})

/** 整棵树按显示顺序展平：Shift 连选、整组拖拽排序都靠它 */
const flatTree = computed<Category[]>(() => {
  const out: Category[] = []
  const visit = (cats: Category[]) => {
    cats.forEach(c => {
      out.push(c)
      visit(getSubCategories(c.id))
    })
  }
  visit(topCategories.value)
  return out
})

// ════════════════════════════════════════════
// 一、多选（对话框内本地选中集，与前台条目批量模式独立）
// ════════════════════════════════════════════

const selectedIds = ref<Set<string>>(new Set())
const lastClickedId = ref<string | null>(null)
const selectedCount = computed(() => selectedIds.value.size)

function toggleSelect(id: string) {
  const next = new Set(selectedIds.value)
  if (next.has(id)) next.delete(id)
  else next.add(id)
  selectedIds.value = next
  lastClickedId.value = id
}

/** Shift 连选：展平顺序上 lastClicked → 当前整段加入 */
function rangeSelect(id: string) {
  const ids = flatTree.value.map(c => c.id)
  const from = lastClickedId.value ? ids.indexOf(lastClickedId.value) : -1
  const to = ids.indexOf(id)
  if (from < 0 || to < 0) {
    toggleSelect(id)
    return
  }
  const [lo, hi] = from <= to ? [from, to] : [to, from]
  const next = new Set(selectedIds.value)
  ids.slice(lo, hi + 1).forEach(i => next.add(i))
  selectedIds.value = next
  lastClickedId.value = id
}

function selectAll() {
  selectedIds.value = new Set(flatTree.value.map(c => c.id))
}

function invertSelection() {
  const next = new Set<string>()
  flatTree.value.forEach(c => {
    if (!selectedIds.value.has(c.id)) next.add(c.id)
  })
  selectedIds.value = next
}

function clearSelection() {
  selectedIds.value = new Set()
  deleteConfirming.value = false
}

// ════════════════════════════════════════════
// 二、拖拽（排序 / 改变层级 / 多选整组）
// ════════════════════════════════════════════

const {
  dragIds, dropTarget, invalidTargetId, active: dragActive,
  ghostVisible, ghostRef, ghost: dragGhost, startDrag, cleanup: cleanupDrag, consumeJustDragged,
} = useCategoryDrag({
  bodyRef,
  resolveSet: (catId) => {
    if (selectedIds.value.has(catId) && selectedIds.value.size > 1) return new Set(selectedIds.value)
    return new Set([catId])
  },
  describe: (id) => {
    const cat = getCategoryById(id)
    if (!cat) return null
    const icon = resolveCategoryIcon(cat)
    return { name: cat.name, emoji: icon?.name, img: icon?.img }
  },
  onDrop: applyDrop,
})

/** 执行一次拖拽落点（单选与多选共用） */
async function applyDrop(ids: string[], target: DropTarget) {
  // 拖动项按当前展示顺序排列，保持组内相对顺序
  const ordered = ids
    .map(id => getCategoryById(id))
    .filter((c): c is Category => !!c)
    .sort((a, b) => flatTree.value.findIndex(n => n.id === a.id) - flatTree.value.findIndex(n => n.id === b.id))

  // 落到"末尾投放区"：全部上提为一级分类，排到最后
  if (target.id === DROP_END) {
    const dragged = new Set(ids)
    const siblings = topCategories.value.filter(c => !dragged.has(c.id))
    let order = siblings.reduce((max, c) => Math.max(max, c.sort_order), 0)
    await moveCategories(ordered.map(c => ({ id: c.id, parent_id: null, sort_order: ++order })))
    return
  }

  const targetCat = getCategoryById(target.id)
  if (!targetCat) return

  if (target.mode === 'child') {
    // 全部挂到目标分类下，按原相对顺序排在末尾
    const siblings = getSubCategories(target.id)
    let order = siblings.reduce((max, c) => Math.max(max, c.sort_order), 0)
    await moveCategories(ordered.map(c => ({ id: c.id, parent_id: target.id, sort_order: ++order })))
    revealCategory(target.id, true) // 目标卡片可能折叠着，展开才能看到刚丢进去的东西
    return
  }

  // 同级排序：插到目标前/后，重排该层全部 sort_order
  const draggedSet = new Set(ids)
  // 关键：跨层级插入时 parent_id 必须覆写为目标层级的父级，
  // 否则 moveCategories 只改 sort_order，视觉上"拖不动"
  const targetParentId = targetCat.parent_id ?? null
  const siblings = (targetParentId ? getSubCategories(targetParentId) : topCategories.value)
    .filter(c => !draggedSet.has(c.id))
    .sort((a, b) => a.sort_order - b.sort_order)
  const targetIdx = siblings.findIndex(c => c.id === target.id)
  if (targetIdx < 0) return

  const orderedInLayer = ordered.map(c => ({ ...c, parent_id: targetParentId }))
  siblings.splice(target.mode === 'before' ? targetIdx : targetIdx + 1, 0, ...orderedInLayer)
  await moveCategories(siblings.map((c, i) => ({ id: c.id, parent_id: c.parent_id, sort_order: i + 1 })))
  revealCategory(target.id)
}

/** 行/卡片点击：多选切换（Shift 连选）；刚拖完的那次点击直接吞掉 */
function onRowClick(e: MouseEvent, cat: Category) {
  if (consumeJustDragged(e)) return
  if (e.shiftKey) rangeSelect(cat.id)
  else toggleSelect(cat.id)
}

// ════════════════════════════════════════════
// 三、编辑弹窗（新建 / 编辑共用）
// ════════════════════════════════════════════

const editOpen = ref(false)
const editTarget = ref<Category | null>(null)
const editIsNew = ref(false)
const editParentId = ref<string | null>(null)
const saving = ref(false)

function openEdit(cat: Category) {
  editTarget.value = cat
  editIsNew.value = false
  editParentId.value = cat.parent_id ?? null
  editOpen.value = true
}

function openNew(parentId: string | null) {
  editTarget.value = null
  editIsNew.value = true
  editParentId.value = parentId
  editOpen.value = true
}

function closeEdit() {
  if (saving.value) return
  editOpen.value = false
}

async function handleSave(payload: CategoryFormPayload) {
  if (saving.value) return
  saving.value = true
  try {
    if (editIsNew.value) {
      const newId = await addCategory(payload.name, payload.parent_id)
      if (payload.icon) await setCategoryIcon(newId, payload.icon.type, payload.icon.source)
      // 新建后把父卡片摊开，否则"点了保存却没变化"
      if (payload.parent_id) revealCategory(newId)
    } else if (editTarget.value) {
      const cat = editTarget.value
      const parentChanged = payload.parent_id !== (cat.parent_id ?? null)
      const updates: Partial<Category> = {
        name: payload.name,
        parent_id: payload.parent_id,
        view_mode: payload.view_mode,
        is_top_level: payload.parent_id === null,
        hidden: payload.hidden,
      }
      if (parentChanged) {
        // 换父级后落到新层级末尾
        const siblings = (payload.parent_id ? getSubCategories(payload.parent_id) : topCategories.value)
          .filter(c => c.id !== cat.id)
        updates.sort_order = siblings.reduce((max, c) => Math.max(max, c.sort_order), 0) + 1
      }
      await updateCategory(cat.id, updates)
      if (payload.icon && (payload.icon.source !== cat.icon.source || payload.icon.type !== cat.icon.type)) {
        await setCategoryIcon(cat.id, payload.icon.type, payload.icon.source)
      }
      if (parentChanged) revealCategory(cat.id)
      if (payload.syncChildren) {
        const count = applyViewModeToDescendants(cat.id, payload.view_mode)
        if (count > 0) await api.save_categories(state.categories)
      }
    }
    editOpen.value = false
  } finally {
    saving.value = false
  }
}

// ════════════════════════════════════════════
// 四、删除（单条走独立对话框，批量走内联确认）
// ════════════════════════════════════════════

const deleteTargetId = ref<string | null>(null)

function remove(id: string) {
  deleteTargetId.value = id
}

function handleDeleted() {
  deleteTargetId.value = null
}

// ════════════════════════════════════════════
// 五、批量操作（移动 / 显示模式 / 删除）
// ════════════════════════════════════════════

const batchMoveTarget = ref('') // '' 表示一级分类（parent = null）
const batchViewMode = ref<ViewMode>('icon_grid')
const deleteConfirming = ref(false)

const viewModes: ViewMode[] = ['vertical_card', 'horizontal_card', 'icon_grid', 'table', 'waterfall']

// 批量删除会影响的条目数（选中分类 + 全部子孙分类下的条目）
const batchDeleteEntryCount = computed(() => {
  const ids = new Set<string>()
  selectedIds.value.forEach(id => collectCategoryAndDescendants(id).forEach(d => ids.add(d)))
  return state.entries.filter(e => ids.has(e.category_id)).length
})

// 可选移动目标：排除选中项及其子孙（防循环），含"无（一级分类）"
const moveTargetOptions = computed(() => {
  const excluded = new Set<string>()
  selectedIds.value.forEach(id => collectCategoryAndDescendants(id).forEach(d => excluded.add(d)))
  const result: { id: string; name: string; depth: number }[] = []
  const visit = (parentId: string | null, depth: number) => {
    state.categories
      .filter(c => (c.parent_id ?? null) === parentId && !excluded.has(c.id))
      .sort((a, b) => a.sort_order - b.sort_order)
      .forEach(c => {
        result.push({ id: c.id, name: c.name, depth })
        visit(c.id, depth + 1)
      })
  }
  visit(null, 0)
  return result
})

/** 批量移动：保持选择时的相对顺序，挂到目标父级末尾 */
async function applyBatchMove() {
  const treeIds = flatTree.value.map(c => c.id)
  const ids = Array.from(selectedIds.value).sort((a, b) => treeIds.indexOf(a) - treeIds.indexOf(b))
  const parentId = batchMoveTarget.value || null
  const siblings = parentId ? getSubCategories(parentId) : topCategories.value
  let order = siblings.reduce((max, c) => Math.max(max, c.sort_order), 0)
  await moveCategories(ids.map(id => ({ id, parent_id: parentId, sort_order: ++order })))
  clearSelection()
}

async function applyBatchViewMode() {
  await batchUpdateCategories(Array.from(selectedIds.value), { view_mode: batchViewMode.value })
}

/** 批量删除：逐个删（父级先删会连带子孙，后续项自动跳过）；strategy 决定条目去向 */
async function applyBatchDelete(strategy: 'delete' | 'orphan') {
  for (const id of Array.from(selectedIds.value)) {
    if (getCategoryById(id)) await deleteCategory(id, strategy)
  }
  clearSelection()
}

// ════════════════════════════════════════════
// 六、快捷键：Esc 清选择；Ctrl/Cmd+A 全选
// ════════════════════════════════════════════

function onKeydown(e: KeyboardEvent) {
  const el = e.target as HTMLElement | null
  if (el?.closest?.('input, textarea, select, [contenteditable]')) return
  if (editOpen.value) return // 弹窗自己处理 Esc
  if (e.key === 'Escape') {
    clearSelection()
    return
  }
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'a') {
    e.preventDefault()
    selectAll()
  }
}

// ════════════════════════════════════════════
// 七、对外交互上下文（卡片 / 子树 inject 使用）
// ════════════════════════════════════════════

provide(CATEGORY_UI, {
  selectedIds,
  dragIds,
  dropTarget,
  invalidTargetId,
  dragActive,
  isExpanded,
  toggleExpanded,
  startDrag,
  select: onRowClick,
  toggleSelect,
  edit: openEdit,
  addSub: (id) => openNew(id),
  remove,
})

// ════════════════════════════════════════════
// 八、生命周期
// ════════════════════════════════════════════

onMounted(() => {
  // 从侧栏右键菜单进来时，直接打开对应分类的编辑弹窗
  if (props.initialEditId) {
    const cat = getCategoryById(props.initialEditId)
    if (cat) openEdit(cat)
  } else if (props.initialNewParentId !== undefined) {
    openNew(props.initialNewParentId)
  }
  window.addEventListener('keydown', onKeydown)
})

onBeforeUnmount(() => {
  cleanupDrag()
  window.removeEventListener('keydown', onKeydown)
})
</script>

<template>
  <div class="dialog-overlay" @click.self="$emit('close')" @contextmenu.prevent>
    <div
      class="dialog cat-manager-dialog"
      :class="{ 'is-compact': dialogCompact, 'is-resizing': dialogResizing }"
      :style="dialogStyle"
    >
      <div class="dialog-header">
        <span>{{ t('cat.manager.title') }}</span>
        <button class="btn btn-icon" @click="$emit('close')"><AppIcon name="X" :size="14" /></button>
      </div>

      <div ref="bodyRef" class="dialog-body">
        <!-- 顶部：操作提示 + 新建 -->
        <div class="cat-toolbar">
          <span class="cat-hint">{{ t('cat.manager.hint') }}</span>
          <button class="btn cat-expand-all" @click="toggleExpandAll">
            {{ t(anyExpanded ? 'cat.manager.collapseAll' : 'cat.manager.expandAll') }}
          </button>
          <button class="btn btn-primary" @click="openNew(null)">＋ {{ t('cat.manager.newTop') }}</button>
        </div>

        <!-- 批量操作栏：有选中时出现 -->
        <div v-if="selectedCount > 0 && !deleteConfirming" class="cat-batch-bar">
          <span class="batch-count">{{ t('cat.manager.selectedCount', { count: selectedCount }) }}</span>
          <button class="btn" @click="selectAll">{{ t('common.all') }}</button>
          <button class="btn" @click="invertSelection">{{ t('common.invert') }}</button>
          <button class="btn" @click="clearSelection">{{ t('common.clearSelection') }}</button>
          <span class="batch-sep"></span>
          <select v-model="batchMoveTarget" class="select" :title="t('cat.manager.moveTo')" @change="applyBatchMove">
            <option value="">{{ t('cat.manager.moveToTop') }}</option>
            <option v-for="opt in moveTargetOptions" :key="opt.id" :value="opt.id">
              {{ '  '.repeat(opt.depth) }}{{ opt.name }}
            </option>
          </select>
          <select v-model="batchViewMode" class="select" :title="t('cat.manager.setViewMode')" @change="applyBatchViewMode">
            <option v-for="m in viewModes" :key="m" :value="m">{{ t('cat.manager.viewMode.' + m) }}</option>
          </select>
          <button class="btn btn-danger" @click="deleteConfirming = true">{{ t('common.delete') }}</button>
        </div>

        <!-- 批量删除二次确认（内联，不弹窗） -->
        <div v-if="deleteConfirming" class="cat-batch-bar cat-delete-confirm">
          <span class="batch-count">{{ t('cat.manager.deleteConfirm', { count: selectedCount }) }}</span>
          <span v-if="batchDeleteEntryCount > 0" class="delete-warn">
            {{ t('cat.manager.deleteWithEntries', { count: batchDeleteEntryCount }) }}
          </span>
          <button class="btn btn-danger" @click="applyBatchDelete('delete')">{{ t('cat.manager.deleteWithEntriesBtn') }}</button>
          <button class="btn" @click="applyBatchDelete('orphan')">{{ t('cat.manager.keepEntries') }}</button>
          <button class="btn" @click="deleteConfirming = false">{{ t('common.cancel') }}</button>
        </div>

        <!-- 一级分类卡片区 -->
        <div class="cat-cards">
          <CategoryCard v-for="cat in topCategories" :key="cat.id" :cat="cat" />
          <button class="cat-add-card" @click="openNew(null)">
            <span class="add-plus">＋</span>
            <span>{{ t('cat.manager.newTop') }}</span>
          </button>
        </div>

        <!-- 拖到此处 = 移回一级分类末尾（想把子分类提上来时用） -->
        <div class="cat-drop-end" :class="{ dragging: dragActive, over: dropTarget?.id === DROP_END }" data-drop-end>
          {{ t('cat.manager.dropToEnd') }}
        </div>
      </div>

      <!-- 调整大小手柄：右下角拖拽，双击恢复默认尺寸（不覆盖右侧滚动条） -->
      <div
        class="cat-resize-corner"
        :title="t('cat.manager.resizeHint')"
        @mousedown.prevent="startResize($event, 'both')"
        @dblclick="resetSize"
      ></div>
    </div>

    <CategoryEditDialog
      v-if="editOpen"
      :category="editTarget"
      :is-new="editIsNew"
      :default-parent-id="editParentId"
      :saving="saving"
      @save="handleSave"
      @close="closeEdit"
    />

    <DeleteCategoryDialog
      v-if="deleteTargetId"
      :category-id="deleteTargetId"
      @close="deleteTargetId = null"
      @deleted="handleDeleted"
    />

    <!-- 拖拽幽灵卡片：跟随光标，多选时显示数量 -->
    <Teleport to="body">
      <div v-show="ghostVisible" ref="ghostRef" class="cat-drag-ghost">
        <template v-if="!dragGhost.multi">
          <span class="ghost-icon">
            <img v-if="dragGhost.img" :src="dragGhost.img" alt="" />
            <template v-else><AppIcon :name="dragGhost.emoji ?? 'Folder'" :size="14" /></template>
          </span>
          <span class="ghost-name">{{ dragGhost.name }}</span>
        </template>
        <template v-else>
          <AppIcon name="Newspaper" :size="14" class="ghost-icon" />
          <span class="ghost-name">{{ t('cat.manager.dragMulti', { count: dragGhost.count }) }}</span>
        </template>
      </div>
    </Teleport>
  </div>
</template>

<style scoped>
/* 尺寸由 useResizableDialog 内联给出：宽度可拖到 96vw，高度上限 92vh */
.cat-manager-dialog {
  position: relative;
  max-width: 96vw;
  max-height: 92vh;
}

/* 右下角拖拽手柄：视觉是一条斜纹，热区放大到 20px */
.cat-resize-corner {
  position: absolute;
  right: 0;
  bottom: 0;
  width: 20px;
  height: 20px;
  cursor: nwse-resize;
  z-index: 3;
}

.cat-resize-corner::after {
  content: '';
  position: absolute;
  right: 5px;
  bottom: 5px;
  width: 8px;
  height: 8px;
  border-right: 2px solid var(--color-border);
  border-bottom: 2px solid var(--color-border);
  border-bottom-right-radius: 3px;
  opacity: 0.55;
  transition: opacity var(--transition), border-color var(--transition);
}

.cat-resize-corner:hover::after {
  opacity: 1;
  border-color: var(--color-primary);
}

/* 拖动中禁掉 iframe/图片的指针事件干扰（WebView 里选区跟着跑会很难受） */
.cat-manager-dialog.is-resizing {
  user-select: none;
}

.cat-manager-dialog.is-resizing .cat-resize-corner::after {
  opacity: 1;
  border-color: var(--color-primary);
}

/* 顶部工具条 */
.cat-toolbar {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 10px;
}

/* 窄窗口：提示文案让位给按钮 */
.cat-manager-dialog.is-compact .cat-hint {
  display: none;
}

/* 展开/折叠全部：比主按钮矮一档，别抢"新建"的视觉重量 */
.cat-expand-all {
  padding: 5px 10px;
  font-size: 12px;
  flex-shrink: 0;
}

.cat-hint {
  flex: 1;
  min-width: 0;
  font-size: 11.5px;
  line-height: 1.5;
  color: var(--color-text-tertiary);
  padding: 5px 9px;
  background: var(--color-bg-sidebar);
  border-radius: var(--radius-sm);
}

/* ─── 批量操作栏 ─── */
.cat-batch-bar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  padding: 8px 10px;
  margin-bottom: 10px;
  background: var(--color-primary-bg);
  border: 1px solid var(--color-primary);
  border-radius: var(--radius-sm);
  font-size: 12px;
}

.cat-batch-bar .batch-count {
  font-weight: 600;
  color: var(--color-primary-dark);
  margin-right: 2px;
}

.cat-batch-bar .select {
  width: auto;
  min-width: 110px;
  padding: 4px 8px;
  font-size: 12px;
}

.cat-batch-bar .batch-sep {
  width: 1px;
  height: 16px;
  background: var(--color-border);
}

.cat-delete-confirm {
  background: var(--color-danger-bg);
  border-color: var(--color-danger);
}

.cat-delete-confirm .batch-count {
  color: var(--color-danger);
}

.cat-delete-confirm .delete-warn {
  color: var(--color-text-secondary);
  font-size: 11px;
}

/* ─── 卡片网格 ─── */
.cat-cards {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(380px, 1fr));
  gap: 12px;
  align-items: start;
}

/* 新建卡片：与已有卡片同尺寸的虚线占位 */
.cat-add-card {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 4px;
  min-height: 56px;
  padding: 12px;
  border: 1px dashed var(--color-border);
  border-radius: var(--radius-lg);
  background: transparent;
  color: var(--color-text-tertiary);
  font-size: 12.5px;
  cursor: pointer;
  transition: border-color var(--transition), color var(--transition), background var(--transition);
}

.cat-add-card:hover {
  border-color: var(--color-primary);
  color: var(--color-primary);
  background: var(--color-primary-bg);
}

.add-plus {
  font-size: 18px;
  line-height: 1;
}

/* ─── 末尾投放区 ─── */
.cat-drop-end {
  margin-top: 10px;
  padding: 8px;
  border: 1px dashed var(--color-border-light);
  border-radius: var(--radius-sm);
  text-align: center;
  font-size: 11.5px;
  color: var(--color-text-tertiary);
  opacity: 0.6;
  transition: opacity var(--transition), border-color var(--transition), color var(--transition), background var(--transition);
}

.cat-drop-end.over {
  opacity: 1;
  border-color: var(--color-primary);
  color: var(--color-primary-dark);
  background: var(--color-primary-bg);
}

/* 拖动中才显眼：平时只是一条淡淡的说明 */
.cat-drop-end.dragging {
  opacity: 0.95;
  border-color: var(--color-primary);
  color: var(--color-primary);
}
</style>

<style>
/* 拖拽中的全局状态：抓取光标 + 禁选（scoped 无法作用于 body，放全局） */
body.cat-dragging,
body.cat-dragging * {
  cursor: grabbing !important;
  user-select: none !important;
}

/* 调整弹窗大小时的全局光标 */
body.cat-resizing,
body.cat-resizing * {
  cursor: nwse-resize !important;
  user-select: none !important;
}

/* 拖拽幽灵卡片（Teleport 到 body，需非 scoped） */
.cat-drag-ghost {
  position: fixed;
  top: 0;
  left: 0;
  z-index: 1200;
  display: flex;
  align-items: center;
  gap: 8px;
  max-width: 220px;
  padding: 6px 12px;
  background: var(--color-bg-card);
  border: 1px solid var(--color-primary);
  border-radius: var(--radius-md);
  box-shadow: 0 8px 24px var(--color-shadow-strong);
  font-size: 12.5px;
  color: var(--color-text);
  pointer-events: none;
}

.cat-drag-ghost .ghost-name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.cat-drag-ghost .ghost-icon {
  font-size: 14px;
  flex-shrink: 0;
  display: inline-flex;
  align-items: center;
}

.cat-drag-ghost .ghost-icon img {
  width: 16px;
  height: 16px;
  object-fit: cover;
  border-radius: 3px;
}
</style>
