<script setup lang="ts">
import { computed } from 'vue'
import { ref } from 'vue'
import { useDismissable } from '@/composables/useDismissable'
import { useI18n } from '@/composables/useI18n'
import { state, setTheme } from '@/store'
import QuickLaunchBar from '@/components/nav/QuickLaunchBar.vue'
import AppIcon from '@/components/AppIcon.vue'
import type { AppConfig } from '@/types'

const props = defineProps<{
  viewMode: string
  hasCategory: boolean
  batchMode: boolean
}>()

const emit = defineEmits<{
  (e: 'switch-view', mode: string): void
  (e: 'add-entry'): void
  (e: 'manage-categories'): void
  (e: 'manage-environments'): void
  (e: 'scan-directory'): void
  (e: 'open-settings'): void
}>()

const { t } = useI18n()

// ─── 主题切换（明/暗/随系统三态循环） ───
const themeOrder: AppConfig['theme'][] = ['light', 'dark', 'system']
const themeMeta: Record<AppConfig['theme'], { icon: string; labelKey: string; nextKey: string }> = {
  light: { icon: 'Sun', labelKey: 'nav.footer.theme.light', nextKey: 'nav.footer.theme.nextToDark' },
  dark: { icon: 'Moon', labelKey: 'nav.footer.theme.dark', nextKey: 'nav.footer.theme.nextToSystem' },
  system: { icon: 'SunMoon', labelKey: 'nav.footer.theme.system', nextKey: 'nav.footer.theme.nextToLight' },
}
const currentTheme = computed(() => {
  const t = state.config.theme
  return t === 'light' || t === 'dark' ? t : 'system'
})
const themeMetaInfo = computed(() => themeMeta[currentTheme.value])

function cycleTheme() {
  const idx = themeOrder.indexOf(currentTheme.value)
  const next = themeOrder[(idx + 1) % themeOrder.length]
  setTheme(next)
}

// 视图模式选项
const viewModes = [
  { id: 'vertical_card', icon: 'LayoutGrid', labelKey: 'nav.footer.viewMode.verticalCard' },
  { id: 'horizontal_card', icon: 'PanelTop', labelKey: 'nav.footer.viewMode.horizontalCard' },
  { id: 'icon_grid', icon: 'Grid2x2', labelKey: 'nav.footer.viewMode.iconGrid' },
  { id: 'table', icon: 'Table2', labelKey: 'nav.footer.viewMode.table' },
  { id: 'waterfall', icon: 'Columns3', labelKey: 'nav.footer.viewMode.waterfall' },
]

// 菜单展开状态
const moreMenuRef = ref<HTMLElement | null>(null)
const { isOpen: moreMenuOpen, toggle: toggleMoreMenu, close: closeMoreMenu } = useDismissable(moreMenuRef)

function runMore(item: { labelKey: string; icon: string; action: () => void }) {
  closeMoreMenu()
  item.action()
}

// 菜单项定义（设置固定在最后一项）
const moreItems = [
  { labelKey: 'nav.footer.addEntry', icon: 'Plus', action: () => emit('add-entry') },
  { labelKey: 'nav.footer.scanFolder', icon: 'FolderOpen', action: () => emit('scan-directory') },
  { labelKey: 'nav.footer.manageEnvironments', icon: 'MonitorCog', action: () => emit('manage-environments') },
  { labelKey: 'nav.footer.manageCategories', icon: 'FolderTree', action: () => emit('manage-categories') },
  { labelKey: 'nav.footer.settings', icon: 'Settings', action: () => emit('open-settings') },
]
</script>

<template>
  <div class="footer-nav">
    <!-- 左侧菜单区（与侧导航同宽对齐） -->
    <div ref="moreMenuRef" class="footer-menu-area">
      <!-- 上拉菜单 -->
      <div v-if="moreMenuOpen" class="more-menu">
        <button
          v-for="(item, i) in moreItems"
          :key="i"
          class="more-menu-item"
          @click="runMore(item)"
        >
          <AppIcon :name="item.icon" :size="14" class="menu-icon" />
          <span>{{ t(item.labelKey) }}</span>
        </button>
      </div>
      <!-- 菜单按钮 -->
      <button class="more-btn" :class="{ open: moreMenuOpen }" @click.stop="toggleMoreMenu">
        <AppIcon name="Menu" :size="16" class="more-btn-icon" />
        <span class="more-btn-label">{{ t('app.menu') }}</span>
      </button>
    </div>

    <!-- 中间：插件快速启动区（插件在 manifest.quickLaunch 里注册按钮） -->
    <QuickLaunchBar @open-settings="emit('open-settings')" />

    <!-- 右侧区域：视图模式切换 + 主题切换 -->
    <div class="footer-info-area">
      <div class="view-mode-switcher" v-if="props.hasCategory && !props.batchMode">
        <button
          v-for="mode in viewModes"
          :key="mode.id"
          class="view-mode-btn"
          :class="{ active: props.viewMode === mode.id }"
          :title="t(mode.labelKey)"
          @click="emit('switch-view', mode.id)"
        ><AppIcon :name="mode.icon" :size="15" /></button>
      </div>

      <!-- 主题切换（明/暗/随系统循环） -->
      <button
        class="view-mode-btn theme-btn"
        :title="`${t(themeMetaInfo.labelKey)}（${t(themeMetaInfo.nextKey)}）`"
        @click="cycleTheme"
      ><AppIcon :name="themeMetaInfo.icon" :size="15" /></button>
    </div>
  </div>
</template>

<style scoped>
.footer-nav {
  display: flex;
  align-items: center;
  height: 44px;
  background: var(--color-bg-card);
  border-top: 1px solid var(--color-border-light);
  flex-shrink: 0;
}

/* 菜单区：与侧导航同宽对齐 */
.footer-menu-area {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 180px;
  height: 100%;
  padding: 0 8px;
  box-sizing: border-box;
  flex-shrink: 0;
}

.more-btn {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 7px 12px;
  border: none;
  background: transparent;
  color: var(--color-text-secondary);
  font-size: 13px;
  cursor: pointer;
  border-radius: var(--radius-md);
  transition: background var(--transition), color var(--transition);
  user-select: none;
}

.more-btn:hover,
.more-btn.open {
  background: var(--color-bg-hover);
  color: var(--color-text);
}

.more-btn-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 18px;
  font-size: 14px;
  line-height: 1;
  flex-shrink: 0;
}

.more-menu {
  position: absolute;
  bottom: calc(100% + 8px);
  left: 50%;
  transform: translateX(-50%);
  z-index: 10000;
  min-width: 176px;
  background: var(--color-bg-card);
  border: 1px solid var(--color-border-light);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-3);
  padding: 6px;
  user-select: none;
  max-height: calc(100vh - 120px);
  overflow-y: auto;
  animation: moreMenuUp 0.15s var(--ease-out);
}

@keyframes moreMenuUp {
  from {
    opacity: 0;
    transform: translateX(-50%) translateY(4px);
  }
  to {
    opacity: 1;
    transform: translateX(-50%) translateY(0);
  }
}

.more-menu-item {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  padding: 8px 12px;
  border: none;
  background: transparent;
  font-size: 13px;
  color: var(--color-text);
  cursor: pointer;
  border-radius: var(--radius-sm);
  text-align: left;
  transition: background var(--transition), color var(--transition);
}

.more-menu-item:hover {
  background: var(--color-primary-bg);
  color: var(--color-primary-dark);
}

.menu-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 18px;
  font-size: 13px;
  flex-shrink: 0;
}

/* 右侧区域（宽度由内容决定，剩余空间归中间的快捷启动区） */
.footer-info-area {
  flex-shrink: 0;
  display: flex;
  align-items: center;
  justify-content: flex-end;
  padding: 0 20px;
  min-width: 0;
}

/* 视图模式切换 */
.view-mode-switcher {
  display: flex;
  gap: 4px;
}

.view-mode-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 30px;
  height: 26px;
  border: 1px solid transparent;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--color-text-tertiary);
  font-size: 14px;
  cursor: pointer;
  transition: background var(--transition), color var(--transition), border-color var(--transition);
}

.view-mode-btn:hover {
  background: var(--color-bg-hover);
  color: var(--color-text);
}

.view-mode-btn.active {
  background: var(--color-primary-bg);
  border-color: var(--color-primary);
  color: var(--color-primary-dark);
}

/* ─── 主题切换按钮 ─── */
.theme-btn {
  margin-left: 10px;
  border: 1px solid transparent;
}

.theme-btn:hover {
  background: var(--color-bg-hover);
}
</style>