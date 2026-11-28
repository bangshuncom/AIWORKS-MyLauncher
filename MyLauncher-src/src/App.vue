<script setup lang="ts">
import { onMounted, ref, computed, watch, type Component } from 'vue'
import TopNav from '@/components/nav/TopNav.vue'
import SideNav from '@/components/nav/SideNav.vue'
import FooterNav from '@/components/nav/FooterNav.vue'
import PluginDrawer from '@/components/nav/PluginDrawer.vue'
import VerticalCardView from '@/components/views/VerticalCardView.vue'
import HorizontalCardView from '@/components/views/HorizontalCardView.vue'
import IconGridView from '@/components/views/IconGridView.vue'
import TableView from '@/components/views/TableView.vue'
import WaterfallView from '@/components/views/WaterfallView.vue'
import EntryEditor from '@/components/dialogs/EntryEditor.vue'
import EnvironmentManager from '@/components/dialogs/EnvironmentManager.vue'
import CategoryManager from '@/components/dialogs/CategoryManager.vue'
import ScanDialog from '@/components/dialogs/ScanDialog.vue'
import DeleteCategoryDialog from '@/components/dialogs/DeleteCategoryDialog.vue'
import SettingsDialog from '@/components/dialogs/SettingsDialog.vue'
import AboutDialog from '@/components/dialogs/AboutDialog.vue'
import BatchToolbar from '@/components/BatchToolbar.vue'
import ContextMenu from '@/components/ContextMenu.vue'
import AppIcon from '@/components/AppIcon.vue'
import {
  state, initStore, getCurrentEntries, getCurrentCategory, getCategoryById, getSubCategories,
  updateCategory, initTheme, saveSettings, unlockHiddenCategories, deleteEntries,
  normalizeSidebarToggleStyle,
} from '@/store'
import type { Entry } from '@/types'
import { useToast } from '@/composables/useToast'
import { useDialogs } from '@/composables/useDialogs'
import { usePathStatus } from '@/composables/usePathStatus'
import { useEntryLaunch } from '@/composables/useEntryLaunch'
import { useDragDrop } from '@/composables/useDragDrop'
import { useEntryContextMenu } from '@/composables/useEntryContextMenu'
import { useI18n } from '@/composables/useI18n'
import { initI18n } from '@/i18n'
import { set_window_title } from '@/api'
import * as api from '@/api'
import { toggleInSet } from '@/utils/toggleInSet'

// ─── 初始化 ───
const loading = ref(true)
const { toastMsg, toastVisible, showToast } = useToast()
const { t } = useI18n()

// ─── 对话框状态（集中在 useDialogs）───
const dialogs = useDialogs()
const {
  showEntryEditor, editingEntry, editingEntryType,
  showEnvManager, showCatManager, showScanDialog,
  showSettingsDialog, settingsTab, showAboutDialog,
  deleteCatId, catManagerEditId, catManagerNewParentId,
  showProviderChoiceDialog, providerChoiceEntry,
  openSettings,
} = dialogs

const currentEntries = computed(() => getCurrentEntries())
const currentCategory = computed(() => getCurrentCategory())

// ─── 路径状态检查 ───
const { pathStatusMap, refreshPathStatus } = usePathStatus(() => currentEntries.value)

// ─── 条目启动（含平台游戏双方式选择）───
const { handleLaunch, launchProviderEntry, openInExplorer, hasFilePath } = useEntryLaunch({
  showProviderChoiceDialog, providerChoiceEntry,
})

// 平台名（启动弹窗文案用）：从插件列表查显示名，查不到用 id
const providerName = ref('')
watch(providerChoiceEntry, async (entry) => {
  if (!entry?.provider) { providerName.value = ''; return }
  try {
    const plugins = await api.plugin_v2_list()
    providerName.value = plugins.find(p => p.id === entry.provider!.id)?.name || entry.provider.id
  } catch {
    providerName.value = entry.provider.id
  }
})

// ─── 拖拽收录 ───
const { dropOverlayVisible, setupDragDrop } = useDragDrop(() => refreshPathStatus())

// ─── 右键菜单 ───
async function handleDeleteEntry(entry: Entry) {
  try {
    await deleteEntries([entry.id])
    showToast(t('main.entryDeleted', { name: entry.name }))
    refreshPathStatus()
  } catch {
    showToast(t('main.deleteFailed'))
  }
}

const { contextMenu, openEntryContextMenu, closeContextMenu } = useEntryContextMenu({
  onLaunch: handleLaunch,
  onEdit: (entry) => dialogs.openEntryEditor(entry),
  onDelete: handleDeleteEntry,
  hasFilePath,
  onOpenInExplorer: openInExplorer,
})

// ─── 侧导航折叠 ───

/** 当前一级分类是否有子分类（无子分类时隐藏侧导航） */
const hasSubCategories = computed(() => {
  let cat = state.currentCategoryId ? getCategoryById(state.currentCategoryId) : undefined
  while (cat && cat.parent_id) {
    cat = getCategoryById(cat.parent_id)
  }
  if (!cat) return false
  return getSubCategories(cat.id).length > 0
})

/** 侧导航当前是否折叠（隐藏），来自已持久化配置 */
const sidebarCollapsed = computed(() => state.config.sidebar_collapsed)

/** 折叠/展开侧导航：点击立即持久化 */
async function toggleSidebar() {
  const next = !sidebarCollapsed.value
  state.config.sidebar_collapsed = next
  try {
    await saveSettings({ sidebar_collapsed: next })
  } catch (e) {
    console.error('保存侧导航折叠状态失败', e)
  }
}

/** 侧导航是否应显示（有子分类且未折叠） */
const showSidebar = computed(() => hasSubCategories.value && !sidebarCollapsed.value)

/** 侧栏折叠按钮的外观样式（设置页可切换：circle/ghost/tab/pill） */
const sidebarToggleStyle = computed(() => normalizeSidebarToggleStyle(state.config.sidebar_toggle_style))

// ─── 系统窗口标题跟随自定义标题（logo_text，空则恢复默认）───

/** 把设置里的自定义标题同步到操作系统窗口标题栏 */
function syncWindowTitle() {
  set_window_title(state.config.logo_text || '').catch((e) => {
    console.error('同步窗口标题失败', e)
  })
}

// 启动后同步一次；用户在设置里改名后即时生效
watch(() => state.config.logo_text, syncWindowTitle)

// ─── 视图分发 ───

const currentViewMode = computed(() => {
  return currentCategory.value?.view_mode || 'icon_grid'
})

const viewComponent = computed<Component>(() => {
  switch (currentViewMode.value) {
    case 'vertical_card': return VerticalCardView
    case 'horizontal_card': return HorizontalCardView
    case 'icon_grid': return IconGridView
    case 'waterfall': return WaterfallView
    default: return TableView
  }
})

const viewBindings = computed(() => ({
  entries: currentEntries.value,
  pathStatus: pathStatusMap.value,
  batchMode: state.batchMode,
  selectedIds: state.selectedIds,
}))

// 切换视图模式（底部右侧）
function switchViewMode(mode: string) {
  if (currentCategory.value) {
    updateCategory(currentCategory.value.id, { view_mode: mode as any })
  }
}

// ─── 其余回调 ───

function onEntrySaved() {
  showEntryEditor.value = false
  refreshPathStatus()
}

function handleSearch(q: string) {
  state.searchQuery = q
}

/** 插件直接改了 entries/categories，主窗口需要重新载入才能看到（两个 WebView 不共享内存）。 */
let reloadTimer: number | undefined
function reloadFromHost() {
  // 插件分批写入（每批 200 条）会连续触发多次事件，合并成一次重载
  if (reloadTimer) window.clearTimeout(reloadTimer)
  reloadTimer = window.setTimeout(async () => {
    try {
      const data = await api.load_all_data()
      // 分类必须先于条目更新：新书签常挂在新分类下，缺分类会让条目无处可显示
      state.categories = data.categories
      state.entries = data.entries
      // 当前选中分类若已不存在（插件重建过分类），退回「全部」避免空列表
      if (state.currentCategoryId && !data.categories.some(c => c.id === state.currentCategoryId)) {
        state.currentCategoryId = null
      }
      refreshPathStatus()
    } catch (e) {
      console.error('重新载入数据失败', e)
    }
  }, 150)
}

function handleCategoryDeleted() {
  showToast(t('main.categoryDeleted'))
  refreshPathStatus()
}

onMounted(async () => {
  try {
    await initStore()
    // i18n 初始化：应用已保存的语言（老配置无该字段时跟随系统语言）
    await initI18n(state.config.language)
    // 窗口标题栏跟随设置里的自定义标题
    syncWindowTitle()
    loading.value = false
    initTheme() // 应用已保存的明暗主题（system 模式监听系统切换）
    refreshPathStatus()
    setupDragDrop()
    // 插件窗口写入条目后通知主窗口刷新（两个 WebView 不共享内存）
    const { listen } = await import('@tauri-apps/api/event')
    await listen('entries:changed', reloadFromHost)
  } catch (e) {
    console.error('初始化失败', e)
    loading.value = false
  }
})
</script>

<template>
  <div class="app-layout" v-if="!loading" @contextmenu.prevent>
    <!-- 顶部导航栏 -->
    <header class="app-header">
      <TopNav
        @search="handleSearch"
        @open-settings="dialogs.openAboutAndUnlock(unlockHiddenCategories)"
      />
    </header>

    <!-- 主体区域 -->
    <div class="app-body">
      <!-- 侧导航（一级分类无子分类或已折叠时隐藏） -->
      <aside class="app-sidebar" v-if="showSidebar">
        <SideNav
          @edit-category="dialogs.openCatManager($event)"
          @add-sub-category="dialogs.openCatManager(undefined, $event)"
          @delete-category="deleteCatId = $event"
        />
      </aside>

      <!-- 侧导航折叠/展开按钮（外观样式可在 设置→外观 切换） -->
      <button
        v-if="hasSubCategories"
        class="sidebar-toggle"
        :class="['style-' + sidebarToggleStyle, { 'sidebar-collapsed': !showSidebar }]"
        :title="showSidebar ? t('nav.side.hide') : t('nav.side.show')"
        @click="toggleSidebar"
      >
        <svg class="sidebar-toggle-icon" viewBox="0 0 16 16" aria-hidden="true">
          <path d="M9.8 3.6 5.4 8l4.4 4.4" />
        </svg>
      </button>

      <!-- 内容区 -->
      <main class="app-content">
        <!-- 批量工具栏 -->
        <BatchToolbar v-if="state.batchMode" />

        <!-- 空状态 -->
        <div class="empty-state" v-if="currentEntries.length === 0 && !state.searchQuery">
          <AppIcon name="FolderOpen" :size="40" class="empty-icon" />
          <div class="empty-text">{{ t('main.emptyCategory') }}</div>
          <div style="margin-top: 12px;">
            <button class="btn btn-primary" @click="dialogs.openEntryEditor(null)">+ {{ t('main.addItem') }}</button>
          </div>
        </div>

        <!-- 搜索空结果 -->
        <div class="empty-state" v-else-if="currentEntries.length === 0 && state.searchQuery">
          <AppIcon name="Search" :size="40" class="empty-icon" />
          <div class="empty-text">{{ t('main.emptySearch', { query: state.searchQuery }) }}</div>
        </div>

        <!-- 动态视图组件（切换视图/分类时柔和淡入） -->
        <template v-else>
          <Transition name="view-fade" mode="out-in">
            <component :is="viewComponent"
              :key="currentViewMode + ':' + (state.currentCategoryId || '') + ':' + state.searchQuery"
              v-bind="viewBindings"
              @launch="handleLaunch"
              @edit="dialogs.openEntryEditor($event)"
              @contextmenu="openEntryContextMenu"
              @toggle-select="(id: string) => toggleInSet(state.selectedIds, id)"
            />
          </Transition>
        </template>
      </main>

      <!-- 右侧插件抽屉：贴 app-body 右缘，从右向左拉出，列出所有插件 -->
      <PluginDrawer @open-settings="openSettings('plugins')" />
    </div>

    <!-- 底部菜单栏（常驻，不受侧导航显隐影响） -->
    <footer class="app-footer">
      <FooterNav
        :view-mode="currentViewMode"
        :has-category="!!currentCategory"
        :batch-mode="state.batchMode"
        @switch-view="switchViewMode"
        @add-entry="dialogs.openEntryEditor(null)"
        @manage-categories="dialogs.openCatManager()"
        @manage-environments="showEnvManager = true"
        @scan-directory="showScanDialog = true"
        @open-settings="openSettings()"
      />
    </footer>

    <!-- 右键菜单 -->
    <ContextMenu
      v-if="contextMenu"
      :x="contextMenu.x"
      :y="contextMenu.y"
      :items="contextMenu.items"
      @close="closeContextMenu"
    />

    <!-- 对话框 -->
    <EntryEditor
      v-if="showEntryEditor"
      :entry="editingEntry"
      :entry-type="editingEntryType"
      :current-category-id="state.currentCategoryId || ''"
      @close="showEntryEditor = false"
      @saved="onEntrySaved"
    />
    <EnvironmentManager
      v-if="showEnvManager"
      @close="showEnvManager = false"
    />
    <CategoryManager
      v-if="showCatManager"
      :initial-edit-id="catManagerEditId"
      :initial-new-parent-id="catManagerNewParentId"
      @close="dialogs.closeCatManager()"
    />
    <ScanDialog
      v-if="showScanDialog"
      @close="showScanDialog = false"
      @scanned="refreshPathStatus"
    />
    <!-- 平台游戏启动方式选择弹窗 -->
    <div class="dialog-overlay" v-if="showProviderChoiceDialog" @click.self="showProviderChoiceDialog = false">
      <div class="dialog provider-choice-dialog">
        <div class="dialog-header">
          <span>{{ t('main.providerChoice.title') }}</span>
          <button class="btn btn-icon" @click="showProviderChoiceDialog = false"><AppIcon name="X" :size="14" /></button>
        </div>
        <div class="dialog-body">
          <p class="provider-choice-title">{{ providerChoiceEntry?.name }}</p>
          <p class="provider-choice-tip">{{ t('main.providerChoice.tip') }}</p>
          <div class="provider-choice-buttons">
            <button class="btn provider-choice-btn" @click="launchProviderEntry('provider')">
              <span class="provider-choice-btn-title">{{ t('main.providerChoice.viaProvider', { name: providerName }) }}</span>
              <span class="provider-choice-btn-desc">{{ t('main.providerChoice.viaProviderDesc', { name: providerName }) }}</span>
            </button>
            <button class="btn provider-choice-btn" @click="launchProviderEntry('exe')">
              <span class="provider-choice-btn-title">{{ t('main.providerChoice.viaExe') }}</span>
              <span class="provider-choice-btn-desc">{{ t('main.providerChoice.viaExeDesc') }}</span>
            </button>
          </div>
        </div>
      </div>
    </div>
    <DeleteCategoryDialog
      v-if="deleteCatId"
      :category-id="deleteCatId"
      @close="deleteCatId = null"
      @deleted="handleCategoryDeleted"
    />
    <SettingsDialog
      v-if="showSettingsDialog"
      :initial-tab="settingsTab"
      @close="showSettingsDialog = false"
    />
    <AboutDialog
      v-if="showAboutDialog"
      @close="showAboutDialog = false"
    />

    <!-- 拖拽添加遮罩 -->
    <div class="drop-overlay" v-if="dropOverlayVisible">
      <div class="drop-overlay-box">
        <AppIcon name="Download" :size="44" class="drop-overlay-icon" />
        <div class="drop-overlay-text">{{ t('main.dropHint') }}</div>
      </div>
    </div>

    <!-- Toast -->
    <div class="toast" v-if="toastVisible">{{ toastMsg }}</div>
  </div>

  <!-- 加载中 -->
  <div class="loading-screen" v-else>
    <div class="loading-spinner"></div>
    <div class="loading-text">{{ t('app.loading') }}</div>
  </div>
</template>

<style scoped>
.app-layout {
  height: 100vh;
  display: flex;
  flex-direction: column;
}

.app-header {
  flex-shrink: 0;
}

.app-body {
  flex: 1;
  display: flex;
  overflow: hidden;
  position: relative;
}

.app-sidebar {
  width: 180px;
  flex-shrink: 0;
  background: var(--color-bg-sidebar);
  overflow-y: auto;
}

/* ════════════════════════════════════════════
   侧导航折叠/展开按钮（4 种外观，设置页可切换）
   基类只管定位/居中/过渡，具体外形交给 .style-xxx
   ════════════════════════════════════════════ */
.sidebar-toggle {
  position: absolute;
  top: 50%;
  left: 180px;
  transform: translate(-50%, -50%);
  z-index: 30;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--color-text-tertiary);
  cursor: pointer;
  line-height: 0;
  transition: opacity 0.18s ease, color 0.18s ease, background 0.18s ease,
    border-color 0.18s ease, box-shadow 0.18s ease, width 0.18s ease,
    transform 0.18s cubic-bezier(0.2, 0, 0, 1);
}

.sidebar-toggle-icon {
  width: 13px;
  height: 13px;
  fill: none;
  stroke: currentColor;
  stroke-width: 1.7;
  stroke-linecap: round;
  stroke-linejoin: round;
  transition: transform 0.22s cubic-bezier(0.2, 0, 0, 1);
}

/* 折叠后箭头翻转指向右侧 */
.sidebar-toggle.sidebar-collapsed .sidebar-toggle-icon {
  transform: rotate(180deg);
}

/* ─── ① circle：悬浮圆钮（默认，平时隐形，进窗口半隐）─── */
.style-circle {
  width: 22px;
  height: 22px;
  border: 1px solid var(--color-border-light);
  border-radius: 50%;
  background: var(--color-bg-card);
  box-shadow: var(--shadow-1);
  opacity: 0;
}

.app-body:hover .style-circle {
  opacity: 0.5;
}

.style-circle:hover,
.app-body:hover .style-circle:hover {
  opacity: 1;
  color: var(--color-primary);
  border-color: var(--color-border);
  box-shadow: var(--shadow-2);
  transform: translate(-50%, -50%) scale(1.1);
}

.style-circle:active {
  transform: translate(-50%, -50%) scale(0.94);
}

.style-circle.sidebar-collapsed {
  left: 6px;
  transform: translate(0, -50%);
}

.style-circle.sidebar-collapsed:hover {
  transform: translate(0, -50%) scale(1.1);
}

.style-circle.sidebar-collapsed:active {
  transform: translate(0, -50%) scale(0.94);
}

/* ─── ② ghost：极简箭头（无底无边，常显淡箭头，悬停浮出柔和底板）─── */
.style-ghost {
  width: 24px;
  height: 32px;
  border-radius: 7px;
  opacity: 0.38;
}

.style-ghost .sidebar-toggle-icon {
  width: 15px;
  height: 15px;
  stroke-width: 1.6;
}

.style-ghost:hover {
  opacity: 1;
  color: var(--color-primary);
  background: var(--color-bg-card);
  box-shadow: var(--shadow-1);
}

.style-ghost:active {
  transform: translate(-50%, -50%) scale(0.94);
}

.style-ghost.sidebar-collapsed {
  left: 4px;
  transform: translate(0, -50%);
}

.style-ghost.sidebar-collapsed:active {
  transform: translate(0, -50%) scale(0.94);
}

/* ─── ③ tab：贴边凸耳（贴在侧栏右边线，只右侧圆角，常显）─── */
.style-tab {
  transform: translateY(-50%);
  width: 15px;
  height: 42px;
  border: 1px solid var(--color-border-light);
  border-left: none;
  border-radius: 0 9px 9px 0;
  background: var(--color-bg-card);
  box-shadow: var(--shadow-1);
  opacity: 0.75;
}

.style-tab .sidebar-toggle-icon {
  width: 10px;
  height: 10px;
  stroke-width: 1.9;
}

.style-tab:hover {
  opacity: 1;
  width: 18px;
  color: var(--color-primary);
  border-color: var(--color-border);
  box-shadow: var(--shadow-2);
}

.style-tab:active {
  transform: translateY(-50%) scaleY(0.94);
}

.style-tab.sidebar-collapsed {
  left: 0;
  transform: translateY(-50%);
}

/* ─── ④ pill：悬浮胶囊（分割线上的细竖胶囊，常显，最轻）─── */
.style-pill {
  width: 14px;
  height: 34px;
  border: 1px solid var(--color-border-light);
  border-radius: 999px;
  background: var(--color-bg-card);
  box-shadow: var(--shadow-1);
  opacity: 0.55;
}

.style-pill .sidebar-toggle-icon {
  width: 9px;
  height: 9px;
  stroke-width: 2;
}

.style-pill:hover {
  opacity: 1;
  color: var(--color-primary);
  border-color: var(--color-border);
  box-shadow: var(--shadow-2);
  transform: translate(-50%, -50%) scale(1.06);
}

.style-pill:active {
  transform: translate(-50%, -50%) scale(0.94);
}

.style-pill.sidebar-collapsed {
  left: 8px;
  transform: translate(0, -50%);
}

.style-pill.sidebar-collapsed:hover {
  transform: translate(0, -50%) scale(1.06);
}

.style-pill.sidebar-collapsed:active {
  transform: translate(0, -50%) scale(0.94);
}

.sidebar-toggle.sidebar-collapsed:active {
  transform: translate(0, -50%) scale(0.94);
}

.sidebar-toggle.sidebar-collapsed .sidebar-toggle-icon {
  transform: rotate(180deg);
}

.app-footer {
  flex-shrink: 0;
}

.app-content {
  flex: 1;
  overflow-y: auto;
  padding: 18px 22px;
  display: flex;
  flex-direction: column;
  /* 容器查询：子级按内容区实际宽度响应（自动扣除侧导航宽度） */
  container-type: inline-size;
}

/* 切换视图/分类时的柔和淡入 */
.view-fade-enter-active {
  transition: opacity 0.16s ease-out, transform 0.16s var(--ease-out);
}
.view-fade-leave-active {
  transition: opacity 0.1s ease-in;
}
.view-fade-enter-from {
  opacity: 0;
  transform: translateY(6px);
}
.view-fade-leave-to {
  opacity: 0;
}

.loading-screen {
  height: 100vh;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 16px;
}

/* Steam 启动方式选择弹窗 */
.provider-choice-dialog {
  width: 420px;
}

.provider-choice-title {
  font-size: 15px;
  font-weight: 600;
  margin: 0 0 4px;
}

.provider-choice-tip {
  font-size: 12px;
  color: var(--color-text-tertiary);
  margin: 0 0 16px;
}

.provider-choice-buttons {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.provider-choice-btn {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 4px;
  padding: 12px 16px;
  text-align: left;
}

.provider-choice-btn:hover {
  border-color: var(--color-primary);
  background: var(--color-primary-bg);
}

.provider-choice-btn-title {
  font-size: 13px;
  font-weight: 600;
}

.provider-choice-btn-desc {
  font-size: 11px;
  color: var(--color-text-tertiary);
  font-weight: 400;
}

.loading-spinner {
  width: 40px;
  height: 40px;
  border: 3px solid var(--color-border);
  border-top-color: var(--color-primary);
  border-radius: 50%;
  animation: spin 0.8s linear infinite;
}

@keyframes spin {
  to { transform: rotate(360deg); }
}

.loading-text {
  color: var(--color-text-tertiary);
  font-size: 14px;
}

.drop-overlay {
  position: fixed;
  inset: 0;
  z-index: 9999;
  background: var(--color-primary-glow);
  border: 2px dashed var(--color-primary);
  display: flex;
  align-items: center;
  justify-content: center;
  pointer-events: none;
}

.drop-overlay-box {
  background: var(--color-bg-card);
  border: 1px solid var(--color-border-light);
  border-radius: var(--radius-xl);
  padding: 28px 48px;
  text-align: center;
  box-shadow: var(--shadow-3);
}

.drop-overlay-icon {
  font-size: 32px;
  color: var(--color-primary);
  margin-bottom: 8px;
}

.drop-overlay-text {
  font-size: 15px;
  color: var(--color-text);
  font-weight: 500;
}
</style>
