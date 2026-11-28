<script setup lang="ts">
import AppIcon from '@/components/AppIcon.vue'
// ════════════════════════════════════════════
// 子分类树（递归 ul/li）
//
// 只负责「显示 + 把交互交回管理器」：
// 拖拽、选中、编辑弹窗都在 CategoryManager 里编排，通过 inject 拿上下文。
// ════════════════════════════════════════════

import { inject } from 'vue'
import type { Category } from '@/types'
import CategoryIcon from '@/components/CategoryIcon.vue'
import { CATEGORY_UI } from './categoryUi'
import { getSubCategories } from '@/store'
import { useI18n } from '@/composables/useI18n'

defineOptions({ name: 'CategoryTree' })

defineProps<{
  /** 当前层级的分类（已按 sort_order 排好） */
  nodes: Category[]
}>()

const { t } = useI18n()
const ui = inject(CATEGORY_UI)!

/** 递归子节点：按 sort_order 排序 */
function childrenOf(id: string): Category[] {
  return getSubCategories(id)
}

function rowClass(cat: Category) {
  const target = ui.dropTarget.value
  return {
    selected: ui.selectedIds.value.has(cat.id),
    dragging: ui.dragIds.value.has(cat.id),
    'drop-child': target?.id === cat.id && target.mode === 'child',
    'drop-before': target?.id === cat.id && target.mode === 'before',
    'drop-after': target?.id === cat.id && target.mode === 'after',
    'drop-invalid': ui.invalidTargetId.value === cat.id,
  }
}

/** 有子分类时，行首显示可展开标记（默认全展开，仅作层级提示） */
function hasChildren(cat: Category): boolean {
  return childrenOf(cat.id).length > 0
}
</script>

<template>
  <ul class="cat-tree">
    <li
      v-for="cat in nodes"
      :key="cat.id"
      class="cat-tree-item"
      :class="rowClass(cat)"
      :data-cat-id="cat.id"
      @mousedown.stop="ui.startDrag($event, cat.id)"
      @click.stop="ui.select($event, cat)"
    >
      <div class="tree-row">
        <input
          type="checkbox"
          class="cat-check"
          :checked="ui.selectedIds.value.has(cat.id)"
          :title="t('cat.manager.checkbox')"
          @click.stop="ui.toggleSelect(cat.id)"
        />
        <span class="drag-dot" :title="t('cat.manager.hint')">⠿</span>
        <span class="tree-branch">{{ hasChildren(cat) ? '▾' : '·' }}</span>
        <CategoryIcon :category="cat" class="cat-icon" />
        <span
          class="cat-name"
          :class="{ 'is-hidden': cat.hidden }"
          :title="cat.hidden ? `${cat.name} · ${t('cat.manager.hiddenBadgeTitle')}` : cat.name"
          @click.stop="ui.edit(cat)"
        >{{ cat.name }}</span>
        <span class="row-actions">
          <button class="btn btn-icon" :title="t('cat.manager.addSub')" @click.stop="ui.addSub(cat.id)">＋</button>
          <button class="btn btn-icon" :title="t('cat.edit.edit')" @click.stop="ui.edit(cat)"><AppIcon name="Pencil" :size="13" /></button>
          <button class="btn btn-icon btn-danger" :title="t('common.delete')" @click.stop="ui.remove(cat.id)"><AppIcon name="Trash2" :size="13" /></button>
        </span>
      </div>

      <!-- 递归渲染下一层 -->
      <CategoryTree v-if="childrenOf(cat.id).length" :nodes="childrenOf(cat.id)" />
    </li>
  </ul>
</template>

<style scoped>
.cat-tree {
  list-style: none;
  margin: 0;
  padding: 0;
}

/* 嵌套层：缩进 + 左侧引导线，层级一眼可见 */
.cat-tree .cat-tree {
  padding-left: 18px;
  margin-left: 9px;
  border-left: 1px dashed var(--color-border-light);
}

.cat-tree-item {
  position: relative;
  border-radius: var(--radius-sm);
  transition: background var(--transition), box-shadow var(--transition);
}

.tree-row {
  display: flex;
  align-items: center;
  gap: 5px;
  padding: 5px 6px;
  border-radius: var(--radius-sm);
  cursor: pointer;
  user-select: none;
  -webkit-user-select: none;
}

.cat-tree-item:hover > .tree-row {
  background: var(--color-bg-hover);
}

.cat-tree-item.selected > .tree-row {
  background: var(--color-primary-bg);
  box-shadow: inset 0 0 0 1px var(--color-primary);
}

.cat-tree-item.dragging > .tree-row {
  opacity: 0.35;
}

/* 落点反馈：成为子分类 / 插到前 / 插到后 / 无效 */
.cat-tree-item.drop-child > .tree-row {
  background: var(--color-primary-bg);
  box-shadow: inset 0 0 0 1.5px var(--color-primary);
}

.cat-tree-item.drop-before > .tree-row::before,
.cat-tree-item.drop-after > .tree-row::after {
  content: '';
  position: absolute;
  left: 4px;
  right: 4px;
  height: 2px;
  border-radius: 1px;
  background: var(--color-primary);
}

.cat-tree-item.drop-before > .tree-row::before {
  top: -1px;
}

.cat-tree-item.drop-after > .tree-row::after {
  bottom: -1px;
}

.cat-tree-item.drop-invalid > .tree-row {
  background: var(--color-danger-bg);
  box-shadow: inset 0 0 0 1.5px var(--color-danger);
}

/* 勾选框：悬停或选中时出现，平时让位给内容 */
.cat-check {
  width: 13px;
  height: 13px;
  flex-shrink: 0;
  margin: 0;
  accent-color: var(--color-primary);
  cursor: pointer;
  opacity: 0;
  transition: opacity var(--transition);
}

.cat-tree-item:hover > .tree-row .cat-check,
.cat-tree-item.selected > .tree-row .cat-check {
  opacity: 1;
}

.drag-dot {
  flex-shrink: 0;
  width: 10px;
  color: var(--color-text-tertiary);
  font-size: 11px;
  line-height: 1;
  cursor: grab;
  opacity: 0;
  transition: opacity var(--transition);
}

.cat-tree-item:hover > .tree-row .drag-dot {
  opacity: 1;
}

.tree-branch {
  flex-shrink: 0;
  width: 10px;
  font-size: 10px;
  color: var(--color-text-tertiary);
  text-align: center;
}

.cat-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 16px;
  height: 16px;
  flex-shrink: 0;
  font-size: 14px;
}

.cat-name {
  flex: 1;
  min-width: 0;
  font-size: 12.5px;
  color: var(--color-text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.cat-name:hover {
  color: var(--color-primary);
  text-decoration: underline;
}

/* 前台隐藏：名称变色 */
.cat-name.is-hidden {
  color: var(--color-warning);
}

.row-actions {
  display: flex;
  gap: 1px;
  flex-shrink: 0;
  opacity: 0;
  transition: opacity var(--transition);
}

.cat-tree-item:hover > .tree-row .row-actions,
.cat-tree-item.selected > .tree-row .row-actions {
  opacity: 1;
}

.row-actions .btn-icon {
  width: 22px;
  height: 22px;
  font-size: 12px;
  padding: 0;
}
</style>
