// ════════════════════════════════════════════
// 插件快速启动 · 共享数据源（单例）
//
// 底栏按钮（QuickLaunchBar）与右侧抽屉（PluginDrawer）共用同一份数据：
//   actions —— 底栏要显示的按钮（已按插件开关过滤）
//   drawer  —— 抽屉里的全部已启用插件（含没有快捷按钮的）
//
// 两个组件同时挂载，所以数据/监听做成模块级单例 + 引用计数：
//   第一个使用者挂载时拉取并监听，最后一个卸载时释放。
// ════════════════════════════════════════════

import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { listen, type UnlistenFn } from '@tauri-apps/api/event'
import * as api from '@/api'
import type { PluginQuickAction, DrawerItem } from '@/types'

/** 底栏最多保留的按钮数，超出的只在抽屉里出现 */
export const QUICK_BAR_MAX = 10
/** 超过这个数量就只显示图标、隐藏名称 */
export const QUICK_LABEL_MAX = 6

// ─── 模块级共享状态 ───
const actions = ref<PluginQuickAction[]>([])
const drawer = ref<DrawerItem[]>([])
const busyKey = ref('')
const loaded = ref(false)

/** 底栏实际渲染的按钮（最多 10 个） */
const barActions = computed(() => actions.value.slice(0, QUICK_BAR_MAX))
/** 数量超过阈值时只显示图标 */
const compact = computed(() => actions.value.length > QUICK_LABEL_MAX)

let unlisteners: UnlistenFn[] = []
let refreshing = false
let users = 0

function keyOf(pluginId: string, actionId: string) {
  return `${pluginId}:${actionId}`
}

async function refresh() {
  if (refreshing) return
  refreshing = true
  try {
    const [a, d] = await Promise.all([
      api.plugin_v2_quick_actions(),
      api.plugin_v2_drawer_items(),
    ])
    actions.value = a
    drawer.value = d
  } catch (e) {
    console.error('读取插件快捷入口失败', e)
    actions.value = []
    drawer.value = []
  } finally {
    refreshing = false
    loaded.value = true
  }
}

/** 执行底栏按钮；抽屉里没快捷按钮的插件走 openWindow */
async function run(pluginId: string, actionId: string, onError: (msg: string) => void) {
  const key = keyOf(pluginId, actionId)
  if (busyKey.value) return
  busyKey.value = key
  try {
    if (actionId && !actionId.startsWith('__')) {
      await api.plugin_v2_run_quick_action(pluginId, actionId)
    } else {
      await api.plugin_v2_open_window(pluginId)
    }
  } catch (e) {
    onError(String(e))
  } finally {
    busyKey.value = ''
  }
}

/** 第一个使用者接管监听，最后一个释放 */
async function acquire() {
  users += 1
  if (users > 1) return
  await refresh()
  unlisteners.push(await listen('plugins:changed', refresh))
  window.addEventListener('focus', refresh)
}

function release() {
  users = Math.max(0, users - 1)
  if (users > 0) return
  unlisteners.forEach((off) => off())
  unlisteners = []
  window.removeEventListener('focus', refresh)
}

export function useQuickLaunch() {
  onMounted(acquire)
  onBeforeUnmount(release)

  return {
    actions, drawer, busyKey, loaded,
    barActions, compact,
    keyOf, refresh, run,
  }
}
