<script setup lang="ts">
// ════════════════════════════════════════════
// 统一图标渲染：按 Lucide 图标名渲染内联 SVG。
// 全项目唯一的图标渲染入口；图标名不存在时渲染 CircleHelp 兜底。
// 尺寸/颜色/线宽通过 props 传入，默认 1em / currentColor / 2。
// ════════════════════════════════════════════
import { computed } from 'vue'
import { ICON_REGISTRY } from '@/data/iconRegistry'
import { CircleHelp } from '@lucide/vue'

const props = withDefaults(
  defineProps<{
    name: string
    size?: number | string
    strokeWidth?: number
    title?: string
  }>(),
  { size: '1em', strokeWidth: 2, title: '' },
)

const iconComponent = computed(() => ICON_REGISTRY[props.name] || CircleHelp)
</script>

<template>
  <component
    :is="iconComponent"
    :size="size"
    :stroke-width="strokeWidth"
    :aria-label="title || undefined"
    class="app-icon"
  />
</template>

<style scoped>
.app-icon {
  display: inline-block;
  vertical-align: middle;
  flex-shrink: 0;
  line-height: 0;
}
</style>
