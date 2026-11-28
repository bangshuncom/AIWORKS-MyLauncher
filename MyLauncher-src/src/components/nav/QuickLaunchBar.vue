<script setup lang="ts">
// 底栏快速启动区：只负责渲染按钮与触发，数据与刷新逻辑在 useQuickLaunch。
// 数量 ≤6 显示「图标+名称」，>6 只显示图标且最多保留 10 个。
import { useI18n } from '@/composables/useI18n'
import { useToast } from '@/composables/useToast'
import { useQuickLaunch } from '@/composables/useQuickLaunch'
import '@/components/nav/quick-launch.css'
import AppIcon from '@/components/AppIcon.vue'

const emit = defineEmits<{ (e: 'open-settings'): void }>()
const { t } = useI18n()
const { showToast } = useToast()
const { barActions, compact, busyKey, keyOf, loaded, run } = useQuickLaunch()
</script>

<template>
  <div class="quick-launch">
    <button
      v-for="a in barActions"
      :key="keyOf(a.plugin_id, a.id)"
      class="quick-btn"
      :class="{ busy: busyKey === keyOf(a.plugin_id, a.id), 'icon-only': compact }"
      :title="`${a.label} · ${a.plugin_name}`"
      @click="run(a.plugin_id, a.id, showToast)"
    >
      <AppIcon :name="a.icon" :size="15" class="quick-icon" />
      <span v-if="!compact" class="quick-label">{{ a.label }}</span>
    </button>

    <!-- 空态：没有插件注册按钮时给一条极淡的引导，点击进设置 -->
    <button
      v-if="loaded && barActions.length === 0"
      class="quick-empty"
      :title="t('nav.footer.quickEmptyTip')"
      @click="emit('open-settings')"
    >
      <AppIcon name="Plus" :size="14" class="quick-empty-icon" />
      <span class="quick-label">{{ t('nav.footer.quickEmpty') }}</span>
    </button>
  </div>
</template>
