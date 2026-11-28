<script setup lang="ts">
import AppIcon from '@/components/AppIcon.vue'
import { useEntryView, type EntryViewProps, type EntryViewEmits } from '@/composables/useEntryView'
import EntryCheckbox from '@/components/entry/EntryCheckbox.vue'
import EntryAdminBadge from '@/components/entry/EntryAdminBadge.vue'
import EntryIcon from '@/components/entry/EntryIcon.vue'

const props = defineProps<EntryViewProps>()
const emit = defineEmits<EntryViewEmits>()
const { onHoverCheck, onContextMenu, pathExists, onDoubleClick, hoverTip } = useEntryView(props, emit)
</script>

<template>
  <div class="icon-grid">
    <div
      v-for="entry in entries"
      :key="entry.id"
      class="icon-cell entry-cell"
      :class="{
        'path-invalid': !pathExists(entry),
        'selected': batchMode && selectedIds.has(entry.id),
      }"
      :title="hoverTip(entry)"
      @dblclick="onDoubleClick(entry)"
      @contextmenu="onContextMenu(entry, $event)"
    >
      <!-- hover 勾选框（始终显示在右上角，非多选时 hover 可见） -->
      <EntryCheckbox
        :checked="batchMode && selectedIds.has(entry.id)"
        :hover-only="!batchMode"
        :offset="4"
        :size="16"
        @click="onHoverCheck($event, entry)"
      />

      <!-- 管理员标识 -->
      <EntryAdminBadge v-if="entry.run_as_admin" :top="4" :right="24" :size="12" />

      <!-- 图标（柔光底板） -->
      <div class="icon-wrapper">
        <EntryIcon :entry="entry" :size="52" :plate-radius="14" plate show-initial />
      </div>

      <!-- 名称 -->
      <span class="icon-name">{{ entry.name }}</span>
      <AppIcon v-if="!pathExists(entry)" name="TriangleAlert" :size="12" class="icon-status" />
    </div>
  </div>
</template>

<style scoped>
.icon-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(104px, 1fr));
  gap: 10px;
  padding: 4px 0 20px;
}

.icon-cell {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  padding: 14px 8px 12px;
  border-radius: var(--radius-lg);
  border: 1px solid transparent;
  cursor: pointer;
  transition: transform var(--transition), box-shadow var(--transition), border-color var(--transition),
    background var(--transition);
  position: relative;
  text-align: center;
}

.icon-cell:hover {
  background: var(--color-bg-card);
  border-color: var(--color-border-light);
  box-shadow: var(--shadow-2);
  transform: translateY(-2px);
}

.icon-cell:active {
  transform: translateY(0) scale(0.99);
}

.icon-cell.path-invalid {
  background: var(--color-danger-bg);
  border-color: var(--color-danger);
}

.icon-cell.path-invalid .icon-wrapper {
  filter: grayscale(0.6) opacity(0.7);
}

.icon-cell.selected {
  background: var(--color-primary-bg);
  border-color: var(--color-primary);
  box-shadow: 0 0 0 2px var(--color-primary);
}

.icon-wrapper {
  width: 52px;
  height: 52px;
  display: flex;
  align-items: center;
  justify-content: center;
}

.icon-name {
  font-size: 12px;
  color: var(--color-text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  max-width: 100%;
}

.icon-status {
  font-size: 10px;
  color: var(--color-danger);
}
</style>
