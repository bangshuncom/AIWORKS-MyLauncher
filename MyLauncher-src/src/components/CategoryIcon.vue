<script setup lang="ts">
// ════════════════════════════════════════════
// 分类图标渲染组件（Lucide / 图片）
// ════════════════════════════════════════════

import { computed } from 'vue'
import type { Category } from '@/types'
import { resolveCategoryIcon } from '@/store'
import { onImgError, onImgLoad } from '@/composables/useImageFallback'
import AppIcon from '@/components/AppIcon.vue'

const props = defineProps<{
  category?: Category | null
  size?: number | string
}>()

const icon = computed(() => resolveCategoryIcon(props.category ?? undefined))
</script>

<template>
  <AppIcon v-if="icon?.name" :name="icon.name" :size="size || '1em'" />
  <img
    v-else-if="icon?.img"
    :src="icon.img"
    class="cat-icon-img"
    alt=""
    draggable="false"
    @error="onImgError"
    @load="onImgLoad"
  />
</template>

<style scoped>
.cat-icon-img {
  width: 100%;
  height: 100%;
  object-fit: contain;
}
</style>
