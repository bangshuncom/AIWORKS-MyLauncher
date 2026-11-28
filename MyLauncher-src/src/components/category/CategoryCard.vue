<script setup lang="ts">
import AppIcon from '@/components/AppIcon.vue'
// ════════════════════════════════════════════
// 分类卡片（一级 / 二级通用）
//
// depth=1：卡片体 = 二级分类卡片网格（可自适应列数）
// depth=2：卡片体 = 三级及更深的 ul/li 树（CategoryTree）
// 两种层级都默认折叠，头部左侧的 ▸/▾ 切换展开；折叠时卡片只占一行，
// 拖动过程中折叠卡片会临时长出一条投放条，仍可把分类丢进去当子分类。
// ════════════════════════════════════════════

import { computed, inject } from 'vue'
import type { Category } from '@/types'
import CategoryIcon from '@/components/CategoryIcon.vue'
import CategoryTree from './CategoryTree.vue'
import { CATEGORY_UI } from './categoryUi'
import { getSubCategories } from '@/store'
import { useI18n } from '@/composables/useI18n'

const props = withDefaults(defineProps<{ cat: Category; depth?: number }>(), { depth: 1 })

const { t } = useI18n()
const ui = inject(CATEGORY_UI)!

const children = computed(() => getSubCategories(props.cat.id))
const expanded = computed(() => ui.isExpanded(props.cat.id))
/** 二级卡片内部不再套卡片，改用树 */
const isTreeLevel = computed(() => props.depth >= 2)

const cardClass = computed(() => {
  const target = ui.dropTarget.value
  return {
    nested: props.depth > 1,
    selected: ui.selectedIds.value.has(props.cat.id),
    dragging: ui.dragIds.value.has(props.cat.id),
    collapsed: !expanded.value,
    'drop-child': target?.id === props.cat.id && target.mode === 'child',
    'drop-before': target?.id === props.cat.id && target.mode === 'before',
    'drop-after': target?.id === props.cat.id && target.mode === 'after',
    'drop-invalid': ui.invalidTargetId.value === props.cat.id,
  }
})
</script>

<template>
  <div class="cat-card" :class="cardClass" :data-card-id="cat.id">
    <!-- 卡片头：分类本身（可拖动排序 / 可拖进别的卡片） -->
    <header
      class="card-head"
      :data-card-head="cat.id"
      @mousedown.stop="ui.startDrag($event, cat.id)"
      @click.stop="ui.select($event, cat)"
    >
      <button
        type="button"
        class="card-toggle"
        :class="{ open: expanded, empty: !children.length }"
        :title="t(expanded ? 'cat.manager.collapse' : 'cat.manager.expand')"
        @mousedown.stop
        @click.stop="ui.toggleExpanded(cat.id)"
      >▸</button>

      <input
        type="checkbox"
        class="cat-check"
        :checked="ui.selectedIds.value.has(cat.id)"
        :title="t('cat.manager.checkbox')"
        @click.stop="ui.toggleSelect(cat.id)"
      />
      <span class="drag-dot" :title="t('cat.manager.hint')">⠿</span>
      <CategoryIcon :category="cat" class="card-icon" />
      <span
        class="card-name"
        :class="{ 'is-hidden': cat.hidden }"
        :title="cat.hidden ? `${cat.name} · ${t('cat.manager.hiddenBadgeTitle')}` : cat.name"
        @click.stop="ui.edit(cat)"
      >{{ cat.name }}</span>

      <span class="card-actions">
        <button class="btn btn-icon" :title="t('cat.manager.addSub')" @click.stop="ui.addSub(cat.id)">＋</button>
        <button class="btn btn-icon" :title="t('cat.edit.edit')" @click.stop="ui.edit(cat)"><AppIcon name="Pencil" :size="13" /></button>
        <button class="btn btn-icon btn-danger" :title="t('common.delete')" @click.stop="ui.remove(cat.id)"><AppIcon name="Trash2" :size="13" /></button>
      </span>
    </header>

    <!-- 卡片体：一级 = 二级卡片网格；二级 = 三级以上的树 -->
    <div v-show="expanded" class="card-body" :data-card-body="cat.id">
      <template v-if="children.length">
        <div v-if="isTreeLevel" class="tree-wrap">
          <CategoryTree :nodes="children" />
        </div>
        <div v-else class="sub-cards">
          <CategoryCard v-for="child in children" :key="child.id" :cat="child" :depth="depth + 1" />
          <button class="sub-add" :title="t('cat.manager.addSub')" @click.stop="ui.addSub(cat.id)">
            <span class="sub-add-plus">＋</span>
            <span class="sub-add-text">{{ t('cat.manager.newSub') }}</span>
          </button>
        </div>
      </template>
      <div v-else class="card-empty">{{ t('cat.manager.emptySub') }}</div>
    </div>

    <!-- 折叠时拖动中的投放条：折叠不等于不能往里放东西 -->
    <div v-if="!expanded && ui.dragActive.value" class="card-fold-drop" :data-card-body="cat.id">
      {{ t('cat.manager.foldDrop', { name: cat.name }) }}
    </div>
  </div>
</template>

<style scoped>
.cat-card {
  display: flex;
  flex-direction: column;
  min-width: 0;
  background: var(--color-bg-card);
  border: 1px solid var(--color-border);
  border-radius: var(--radius-lg);
  transition: border-color var(--transition), box-shadow var(--transition), opacity var(--transition);
}

.cat-card:hover {
  border-color: var(--color-border-light);
  box-shadow: var(--shadow-1);
}

/* 二级卡片：淡一档底色 + 小一号圆角，和一级卡片拉开层次 */
.cat-card.nested {
  background: var(--color-bg-sidebar);
  border-color: var(--color-border-light);
  border-radius: var(--radius-md);
}

.cat-card.nested:hover {
  background: var(--color-bg-card);
  box-shadow: none;
}

.cat-card.selected {
  border-color: var(--color-primary);
  box-shadow: 0 0 0 1px var(--color-primary);
}

.cat-card.dragging {
  opacity: 0.4;
}

/* 落点：成为该卡片的子分类 */
.cat-card.drop-child {
  border-color: var(--color-primary);
  box-shadow: 0 0 0 2px var(--color-primary-light);
  background: var(--color-primary-bg);
}

/* 落点：插到前面 / 后面（卡片左右边缘竖线） */
.cat-card.drop-before,
.cat-card.drop-after {
  position: relative;
}

.cat-card.drop-before::before,
.cat-card.drop-after::after {
  content: '';
  position: absolute;
  top: 0;
  bottom: 0;
  width: 3px;
  border-radius: 2px;
  background: var(--color-primary);
  box-shadow: 0 0 6px var(--color-primary-light);
}

.cat-card.drop-before::before {
  left: -5px;
}

.cat-card.drop-after::after {
  right: -5px;
}

.cat-card.drop-invalid {
  border-color: var(--color-danger);
  background: var(--color-danger-bg);
}

/* ─── 卡片头 ─── */
.card-head {
  display: flex;
  align-items: center;
  gap: 6px;
  min-height: 36px;
  padding: 7px 10px;
  cursor: pointer;
  user-select: none;
  -webkit-user-select: none;
}

.cat-card.nested .card-head {
  min-height: 30px;
  gap: 5px;
  padding: 5px 8px;
}

.card-toggle {
  flex-shrink: 0;
  width: 16px;
  height: 16px;
  padding: 0;
  border: none;
  border-radius: 3px;
  background: transparent;
  color: var(--color-text-tertiary);
  font-size: 10px;
  line-height: 1;
  cursor: pointer;
  transition: transform var(--transition), background var(--transition), color var(--transition);
}

.card-toggle:hover {
  background: var(--color-bg-hover);
  color: var(--color-text);
}

.card-toggle.open {
  transform: rotate(90deg);
}

/* 空分类的箭头淡一档：不显示数量了，靠这点差别提示"里面有没有东西" */
.card-toggle.empty {
  opacity: 0.35;
}

.card-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 20px;
  height: 20px;
  flex-shrink: 0;
  font-size: 17px;
}

.cat-card.nested .card-icon {
  width: 16px;
  height: 16px;
  font-size: 14px;
}

.card-name {
  flex: 1;
  min-width: 0;
  font-size: 13.5px;
  font-weight: 600;
  color: var(--color-text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.cat-card.nested .card-name {
  font-size: 12.5px;
  font-weight: 500;
}

.card-name:hover {
  color: var(--color-primary);
  text-decoration: underline;
}

/* 前台隐藏的分类：名称用警示色标出，替代原来的「已隐藏」徽章 */
.card-name.is-hidden {
  color: var(--color-warning);
}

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

.cat-card:hover .cat-check,
.cat-card.selected .cat-check {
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

.cat-card:hover .drag-dot {
  opacity: 0.8;
}

.card-actions {
  display: flex;
  gap: 1px;
  flex-shrink: 0;
  opacity: 0;
  transition: opacity var(--transition);
}

.cat-card:hover .card-actions,
.cat-card.selected .card-actions {
  opacity: 1;
}

.card-actions .btn-icon {
  width: 22px;
  height: 22px;
  padding: 0;
  font-size: 12px;
}

/* ─── 卡片体 ─── */
.card-body {
  padding: 0 8px 9px;
}

.cat-card.nested .card-body {
  padding: 0 6px 6px;
}

/* 二级卡片网格：随卡片宽度自适应列数 */
.sub-cards {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(196px, 1fr));
  gap: 7px;
  align-items: start;
}

/* 新建二级分类：虚线小卡，和二级卡片同高 */
.sub-add {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 4px;
  min-height: 30px;
  padding: 5px 8px;
  border: 1px dashed var(--color-border);
  border-radius: var(--radius-md);
  background: transparent;
  color: var(--color-text-tertiary);
  font-size: 11.5px;
  cursor: pointer;
  transition: border-color var(--transition), color var(--transition), background var(--transition);
}

.sub-add:hover {
  border-color: var(--color-primary);
  color: var(--color-primary);
  background: var(--color-primary-bg);
}

.sub-add-plus {
  font-size: 13px;
  line-height: 1;
}

.tree-wrap {
  padding: 2px 2px 0;
}

.card-empty {
  padding: 10px 6px;
  color: var(--color-text-tertiary);
  font-size: 11.5px;
  text-align: center;
  border: 1px dashed var(--color-border-light);
  border-radius: var(--radius-sm);
}

/* 折叠卡片在拖动时临时长出的投放条 */
.card-fold-drop {
  margin: 0 8px 8px;
  padding: 4px;
  border: 1px dashed var(--color-primary);
  border-radius: var(--radius-sm);
  background: var(--color-primary-bg);
  color: var(--color-primary);
  font-size: 11px;
  text-align: center;
  opacity: 0.75;
}

.sub-add-text {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
</style>
