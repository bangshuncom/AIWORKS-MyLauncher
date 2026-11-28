// ═══════════════════════════════════════════
// 主题色预设
// id 对应 global.css 里的 html[data-accent="xxx"] 变量组
// swatch 仅用于设置页色板展示（与变量值保持一致）
// ═══════════════════════════════════════════

export interface AccentPreset {
  id: string
  /** i18n key：settings.accent.<id> */
  labelKey: string
  /** 浅色主题下的主色（色板展示用） */
  swatch: string
  /** 暗色主题下的主色（色板展示用） */
  swatchDark: string
}

export const DEFAULT_ACCENT = 'blue'

export const ACCENT_PRESETS: AccentPreset[] = [
  { id: 'blue', labelKey: 'settings.accent.blue', swatch: '#0078d4', swatchDark: '#4cc2ff' },
  { id: 'teal', labelKey: 'settings.accent.teal', swatch: '#0e8f76', swatchDark: '#4ed9b8' },
  { id: 'purple', labelKey: 'settings.accent.purple', swatch: '#6e56cf', swatchDark: '#a48bff' },
  { id: 'coral', labelKey: 'settings.accent.coral', swatch: '#d95e36', swatchDark: '#ff9b76' },
  { id: 'pink', labelKey: 'settings.accent.pink', swatch: '#c8467e', swatchDark: '#ff8fbc' },
  { id: 'green', labelKey: 'settings.accent.green', swatch: '#4c8c2b', swatchDark: '#9bd96a' },
  { id: 'amber', labelKey: 'settings.accent.amber', swatch: '#b8770a', swatchDark: '#ffc061' },
]

/** 校验并归一化主题色 id（未知值回落默认） */
export function normalizeAccent(id?: string): string {
  if (!id) return DEFAULT_ACCENT
  return ACCENT_PRESETS.some(a => a.id === id) ? id : DEFAULT_ACCENT
}
