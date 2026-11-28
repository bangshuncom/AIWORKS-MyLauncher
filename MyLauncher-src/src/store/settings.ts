// ═══════════════════════════════════════════
// 设置保存与明暗主题
// ═══════════════════════════════════════════

import * as api from '@/api'
import type { AppConfig } from '@/types'
import { normalizeAccent, DEFAULT_ACCENT } from '@/data/accents'
import { state } from './state'

// ─── Actions: 设置 ───

/** 保存设置（合并到 state.config 并持久化） */
export async function saveSettings(updates: Partial<AppConfig>) {
  state.config = { ...state.config, ...updates }
  await api.save_config(state.config)
}

// ─── 主题（明/暗/随系统） ───

/** 系统暗色偏好媒体查询（惰性创建，模块级单例） */
let systemDarkQuery: MediaQueryList | null = null

/** 当前系统是否暗色 */
function systemPrefersDark(): boolean {
  if (!systemDarkQuery) {
    systemDarkQuery = window.matchMedia('(prefers-color-scheme: dark)')
  }
  return systemDarkQuery.matches
}

/** 按主题设置给 html 根元素挂/摘 dark 类 */
function applyThemeClass(theme: 'light' | 'dark' | 'system') {
  const dark = theme === 'dark' || (theme === 'system' && systemPrefersDark())
  document.documentElement.classList.toggle('dark', dark)
}

/**
 * 切换主题并持久化；system 模式注册系统偏好变化监听（变化时即时切换）。
 * 应用启动时也应调用一次以应用已保存的主题。
 */
export async function setTheme(theme: 'light' | 'dark' | 'system') {
  state.config.theme = theme
  applyThemeClass(theme)
  await api.save_config(state.config)
}

/** 应用启动时初始化主题（应用配置并监听系统明暗变化，仅 system 模式生效） */
export function initTheme() {
  applyThemeClass(state.config.theme)
  applyAccent(state.config.accent_color)
  applySkin(state.config.ui_skin)
  if (!systemDarkQuery) {
    systemDarkQuery = window.matchMedia('(prefers-color-scheme: dark)')
    systemDarkQuery.addEventListener('change', () => {
      // 仅随系统模式下响应（用户手动指定明/暗时不跟随）
      if (state.config.theme === 'system') {
        applyThemeClass('system')
      }
    })
  }
}

// ─── 主题色（accent）───

/**
 * 把主题色挂到 html[data-accent]，整套 --color-primary* 变量随之切换。
 * blue 为默认值，直接移除属性即可（避免多写一段与 :root 重复的覆盖）。
 */
export function applyAccent(accent?: string) {
  const id = normalizeAccent(accent)
  if (id === DEFAULT_ACCENT) {
    delete document.documentElement.dataset.accent
  } else {
    document.documentElement.dataset.accent = id
  }
}

/** 切换主题色并持久化（立即生效，无需重启） */
export async function setAccentColor(accent: string) {
  const id = normalizeAccent(accent)
  state.config.accent_color = id
  applyAccent(id)
  await api.save_config(state.config)
}

// ─── 侧栏折叠按钮样式 ───

/** 可选样式 id 与兜底值（配置里存的是非法值时回落到 circle） */
export const SIDEBAR_TOGGLE_STYLES = ['circle', 'ghost', 'tab', 'pill'] as const
export type SidebarToggleStyle = (typeof SIDEBAR_TOGGLE_STYLES)[number]

export function normalizeSidebarToggleStyle(style?: string): SidebarToggleStyle {
  return (SIDEBAR_TOGGLE_STYLES as readonly string[]).includes(style || '')
    ? (style as SidebarToggleStyle)
    : 'circle'
}

/** 切换侧栏折叠按钮样式并持久化（立即生效，无需重启） */
export async function setSidebarToggleStyle(style: string) {
  const id = normalizeSidebarToggleStyle(style)
  state.config.sidebar_toggle_style = id
  await api.save_config(state.config)
}

// ─── 界面风格（skin）───

/** 可选界面风格：soft 为默认（:root 里的原始变量，无需任何覆盖） */
export const UI_SKINS = ['soft', 'minimal', 'glass', 'fluent'] as const
export type UiSkin = (typeof UI_SKINS)[number]
export const DEFAULT_SKIN: UiSkin = 'soft'

export function normalizeUiSkin(skin?: string): UiSkin {
  return (UI_SKINS as readonly string[]).includes(skin || '') ? (skin as UiSkin) : DEFAULT_SKIN
}

/** 把界面风格挂到 html[data-skin]，整套 token 与组件样式随之切换 */
export function applySkin(skin?: string) {
  const id = normalizeUiSkin(skin)
  if (id === DEFAULT_SKIN) {
    delete document.documentElement.dataset.skin
  } else {
    document.documentElement.dataset.skin = id
  }
}

/**
 * 切换界面风格并持久化。
 * 明暗由「主题」单独控制，风格只决定形与色系，两者自由组合。
 */
export async function setUiSkin(skin: string) {
  const id = normalizeUiSkin(skin)
  state.config.ui_skin = id
  applySkin(id)
  await api.save_config(state.config)
}
