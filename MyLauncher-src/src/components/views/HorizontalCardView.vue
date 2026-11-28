<script setup lang="ts">
import AppIcon from '@/components/AppIcon.vue'
import { useEntryView, type EntryViewProps, type EntryViewEmits } from '@/composables/useEntryView'
import { onImgError, onImgLoad } from '@/composables/useImageFallback'
import EntryCheckbox from '@/components/entry/EntryCheckbox.vue'
import EntryAdminBadge from '@/components/entry/EntryAdminBadge.vue'
import EntryIcon from '@/components/entry/EntryIcon.vue'

const props = defineProps<EntryViewProps>()
const emit = defineEmits<EntryViewEmits>()
const { getCoverPath, onHoverCheck, onContextMenu, pathExists, onDoubleClick } = useEntryView(props, emit)
</script>

<template>
  <div class="h-card-list">
    <div
      v-for="entry in entries"
      :key="entry.id"
      class="h-card entry-cell"
      :class="{
        'path-invalid': !pathExists(entry),
        'selected': batchMode && selectedIds.has(entry.id),
      }"
      @dblclick="onDoubleClick(entry)"
      @contextmenu="onContextMenu(entry, $event)"
    >
      <!-- hover 勾选框 -->
      <EntryCheckbox
        :checked="batchMode && selectedIds.has(entry.id)"
        :hover-only="!batchMode"
        @click="onHoverCheck($event, entry)"
      />

      <!-- 管理员标识 -->
      <EntryAdminBadge v-if="entry.run_as_admin" :top="4" :right="32" :size="14" />

      <!-- 封面 / 柔光底板图标 -->
      <div class="h-card-cover">
        <img v-if="getCoverPath(entry)" :src="getCoverPath(entry)" alt="cover" @error="onImgError" @load="onImgLoad" />
        <EntryIcon v-else :entry="entry" :size="66" :plate-radius="16" plate show-initial />
      </div>

      <!-- 右侧信息 -->
      <div class="h-card-info">
        <span class="h-card-name">{{ entry.name }}</span>
        <!-- 网址类型：标题下显示 URL -->
        <span v-if="entry.type === 'url' && entry.url" class="h-card-url">{{ entry.url }}</span>
        <div class="h-card-meta">
          <span v-if="entry.tags.length" class="h-card-tags">
            <span v-for="tag in entry.tags.slice(0, 3)" :key="tag" class="tag">{{ tag }}</span>
          </span>
          <span v-if="entry.notes" class="h-card-notes">{{ entry.notes }}</span>
          <span v-if="!pathExists(entry)" class="status-invalid"><AppIcon name="TriangleAlert" :size="12" /> 路径失效</span>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.h-card-list {
  display: grid;
  /* 每列至少 320px，最多撑满容器；列数随容器宽度自适应，列宽始终一致 */
  grid-template-columns: repeat(auto-fill, minmax(320px, 1fr));
  gap: 12px;
  padding-bottom: 20px;
}

.h-card {
  display: flex;
  align-items: center;
  gap: 12px;
  background: var(--color-bg-card);
  border: 1px solid var(--color-border-light);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-1);
  padding: 10px;
  cursor: pointer;
  transition: transform var(--transition), box-shadow var(--transition), border-color var(--transition),
    background var(--transition);
  position: relative;
  height: 90px;
  min-width: 0; /* 允许内容收缩，防止溢出 */
}

.h-card:hover {
  transform: translateY(-2px);
  box-shadow: var(--shadow-2);
  border-color: var(--color-border);
}

.h-card:active {
  transform: translateY(0) scale(0.995);
}

.h-card.path-invalid {
  border-color: var(--color-danger);
  background: var(--color-danger-bg);
}

.h-card.path-invalid .h-card-cover {
  filter: grayscale(0.55) opacity(0.75);
}

.h-card.selected {
  border-color: var(--color-primary);
  background: var(--color-primary-bg);
  box-shadow: 0 0 0 2px var(--color-primary), var(--shadow-2);
}

.h-card-cover {
  width: 66px;
  height: 66px;
  border-radius: 16px;
  overflow: hidden;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  background: transparent;
}

.h-card-cover img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  border-radius: 16px;
}

.h-card-info {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  justify-content: center;
  gap: 4px;
  padding-right: 6px;
  overflow: hidden;
}

.h-card-name {
  font-size: 13.5px;
  font-weight: 500;
  color: var(--color-text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.h-card-url {
  font-size: 11px;
  color: var(--color-text-tertiary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.h-card-meta {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  min-height: 16px;
}

.h-card-tags {
  display: flex;
  gap: 4px;
  overflow: hidden;
}

.h-card-notes {
  font-size: 11px;
  color: var(--color-text-tertiary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.status-invalid {
  font-size: 11px;
  color: var(--color-danger);
  font-weight: 500;
}
</style>
