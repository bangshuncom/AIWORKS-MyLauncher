<script setup lang="ts">
// ════════════════════════════════════════════
// 右侧插件抽屉
//
// 贴在主内容区右边缘、垂直居中的把手，点击后从右向左滑出，
// 列出所有已启用插件（含没上底栏的）。点一项执行并自动收起。
// 数据来自 useQuickLaunch 单例，与底栏按钮同源、同步刷新。
// ════════════════════════════════════════════
import { ref } from 'vue'
import { useI18n } from '@/composables/useI18n'
import { useToast } from '@/composables/useToast'
import { useQuickLaunch } from '@/composables/useQuickLaunch'
import type { DrawerItem } from '@/types'
import AppIcon from '@/components/AppIcon.vue'
import '@/components/nav/plugin-drawer.css'

const emit = defineEmits<{ (e: 'open-settings'): void }>()
const { t } = useI18n()
const { showToast } = useToast()
const { drawer, busyKey, run } = useQuickLaunch()

const open = ref(false)

function toggle() { open.value = !open.value }
function close() { open.value = false }

async function activate(item: DrawerItem) {
  // 有快捷按钮执行按钮；没有但有窗口的开窗；都没有则进设置
  if (item.action_id) {
    await run(item.plugin_id, item.action_id, showToast)
  } else if (item.has_window) {
    await run(item.plugin_id, '__window', showToast)
  } else {
    emit('open-settings')
    return
  }
  close()
}

/** 点击遮罩收起；点抽屉面板内部不透传 */
function onMaskClick() { close() }
</script>

<template>
  <div class="pd-root">
    <!-- 点击外部收起：铺在内容区上方的透明遮罩，仅抽屉打开时出现 -->
    <div v-if="open" class="pd-mask" @click="onMaskClick"></div>

    <!-- 抽屉面板：从右向左滑入 -->
    <aside class="pd-panel" :class="{ open }" @click.stop>
      <div class="pd-head">
        <span class="pd-title"><AppIcon name="Puzzle" :size="15" /> {{ t('nav.drawer.title') }}</span>
        <button class="pd-close" type="button" :title="t('common.close')" @click="close"><AppIcon name="X" :size="13" /></button>
      </div>
      <div class="pd-body">
        <button
          v-for="item in drawer"
          :key="item.plugin_id"
          class="pd-item"
          :class="{ busy: !!busyKey && busyKey.startsWith(item.plugin_id + ':') }"
          type="button"
          @click="activate(item)"
        >
          <AppIcon :name="item.icon" :size="18" class="pd-item-icon" />
          <span class="pd-item-text">
            <span class="pd-item-name">{{ item.name }}</span>
            <span class="pd-item-sub">{{ item.action_id ? item.action_label : (item.has_window ? t('nav.drawer.openWindow') : t('nav.drawer.noAction')) }}</span>
          </span>
          <span v-if="!item.in_bar" class="pd-item-tag">{{ t('nav.drawer.inDrawerOnly') }}</span>
        </button>
        <div v-if="drawer.length === 0" class="pd-empty">{{ t('nav.drawer.empty') }}</div>
      </div>
      <div class="pd-foot">
        <button class="pd-settings" type="button" @click="emit('open-settings'); close()">{{ t('nav.drawer.settings') }}</button>
      </div>
    </aside>

    <!-- 右边缘居中的把手：常驻淡显，hover 变清晰 -->
    <button
      class="pd-handle"
      :class="{ open }"
      type="button"
      :title="open ? t('nav.drawer.collapse') : t('nav.drawer.expand')"
      @click.stop="toggle"
    >
      <span class="pd-handle-icon">{{ open ? '›' : '‹' }}</span>
    </button>
  </div>
</template>
