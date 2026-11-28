<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import { state, saveSettings, resolveAssetUrl, setAccentColor, setSidebarToggleStyle, normalizeSidebarToggleStyle, setUiSkin, normalizeUiSkin } from '@/store'
import { ACCENT_PRESETS, normalizeAccent } from '@/data/accents'
import { set_autorun, get_autorun } from '@/api'
import { useI18n } from '@/composables/useI18n'
import { setLocale } from '@/i18n'
import { list_languages, open_lang_dir } from '@/api'
import type { LangInfo, SettingsTabId } from '@/types'
import IconPicker from '@/components/IconPicker.vue'
import PluginV2Panel from '@/components/settings/PluginV2Panel.vue'
import AppIcon from '@/components/AppIcon.vue'

const props = defineProps<{ initialTab?: SettingsTabId }>()
const emit = defineEmits<{
  (e: 'close'): void
}>()

// ─── Tab 切换（初始 Tab 由打开方指定，如抽屉的「管理插件」定位到 plugins）───
type TabId = SettingsTabId
const activeTab = ref<TabId>(props.initialTab || 'appearance')
const tabs: { id: TabId; labelKey: string; icon: string }[] = [
  { id: 'appearance', labelKey: 'settings.tab.appearance', icon: 'Palette' },
  { id: 'advanced', labelKey: 'settings.tab.advanced', icon: 'Settings2' },
  { id: 'plugins', labelKey: 'settings.tab.plugins', icon: 'Puzzle' },
]

// 表单（从当前配置初始化）
const form = ref({
  logo_icon: state.config.logo_icon || 'Flower2',
  logo_icon_type: (state.config.logo_icon_type === 'custom' ? 'custom' : 'lucide') as 'lucide' | 'custom',
  logo_text: state.config.logo_text || 'MyLauncher',
  logo_image: state.config.logo_image || '',
  logo_image_enabled: state.config.logo_image_enabled || false,
  close_action: (state.config.close_action === 'close' ? 'close' : 'tray') as 'tray' | 'close',
  // Favicon 获取源（多行文本，textarea 用字符串编辑，保存时按行拆分）
  favicon_api_sources_text: (state.config.favicon_api_sources || []).join('\n'),
  // 开机自启（保存时写入注册表）
  autorun: false,
  autorun_silent: false,
  // 竖向卡片封面宽高比例
  card_cover_ratio: state.config.card_cover_ratio || '16:9',
  // 瀑布流封面最大高度（px）
  masonry_max_height: typeof state.config.masonry_max_height === 'number' && state.config.masonry_max_height > 0 ? state.config.masonry_max_height : 480,
  // 主题色（点击即生效并持久化）
  accent_color: normalizeAccent(state.config.accent_color),
  // 侧栏折叠按钮样式（点击即生效并持久化）
  sidebar_toggle_style: normalizeSidebarToggleStyle(state.config.sidebar_toggle_style),
  // 界面风格（整套换肤，点击即生效并持久化）
  ui_skin: normalizeUiSkin(state.config.ui_skin),
})

/** 切换主题色：立即生效（预览）+ 落盘 */
async function pickAccent(id: string) {
  form.value.accent_color = id
  try {
    await setAccentColor(id)
  } catch (e) {
    console.error('保存主题色失败', e)
  }
}

// 侧栏折叠按钮样式候选（预览用同一套外观语义）
const TOGGLE_STYLES: { id: string; labelKey: string }[] = [
  { id: 'circle', labelKey: 'settings.toggleStyle.circle' },
  { id: 'ghost', labelKey: 'settings.toggleStyle.ghost' },
  { id: 'tab', labelKey: 'settings.toggleStyle.tab' },
  { id: 'pill', labelKey: 'settings.toggleStyle.pill' },
]

/** 切换侧栏按钮样式：立即生效（后台主界面同步变化）+ 落盘 */
async function pickToggleStyle(id: string) {
  form.value.sidebar_toggle_style = normalizeSidebarToggleStyle(id)
  try {
    await setSidebarToggleStyle(id)
  } catch (e) {
    console.error('保存侧栏按钮样式失败', e)
  }
}

// 界面风格候选（整套 token 换肤；明暗由「主题」单独控制）
const SKINS: { id: string; labelKey: string }[] = [
  { id: 'soft', labelKey: 'settings.skin.soft' },
  { id: 'minimal', labelKey: 'settings.skin.minimal' },
  { id: 'glass', labelKey: 'settings.skin.glass' },
  { id: 'fluent', labelKey: 'settings.skin.fluent' },
]

/** 切换界面风格：立即生效（后台主界面同步变化）+ 落盘 */
async function pickSkin(id: string) {
  form.value.ui_skin = normalizeUiSkin(id)
  try {
    // 注意：「深色沉浸」会在后端把主题一并切到暗色
    await setUiSkin(id)
  } catch (e) {
    console.error('保存界面风格失败', e)
  }
}

// 竖向卡片封面比例档位
const coverRatioOptions = ['16:9', '4:3', '1:1', '3:4', '9:16']

// 加载时从注册表读实际自启状态（非前端内存）
onMounted(async () => {
  try {
    const st = await get_autorun()
    form.value.autorun = st.enabled
    form.value.autorun_silent = st.silent
  } catch {
    // 读取失败保持默认关闭
  }
  // 拉取已安装语言列表（实时扫描 lang/ 目录）
  await loadLanguages()
})

// Favicon 获取源默认模板（与 Rust default_favicon_api_sources 保持一致）
const DEFAULT_FAVICON_API_SOURCES = [
  'https://a.favicon.im/{url}?larger=true',
  'https://faviconsnap.com/api/favicon?url={url}',
  '{scheme}://{domain}/favicon.ico',
]

// 恢复默认获取源
function resetFaviconApiSources() {
  form.value.favicon_api_sources_text = DEFAULT_FAVICON_API_SOURCES.join('\n')
}

const saving = ref(false)
const error = ref('')

// 选择 Lucide 图标
function selectIcon(name: string) {
  form.value.logo_icon_type = 'lucide'
  form.value.logo_icon = name
}

// 上传图标图片
function onIconUploaded(relPath: string) {
  form.value.logo_icon_type = 'custom'
  form.value.logo_icon = relPath
}

// LOGO 图片预览 URL
const logoImagePreview = computed(() => {
  if (!form.value.logo_image) return ''
  return resolveAssetUrl(form.value.logo_image)
})

// 选择 LOGO 图片（复制到 assets/logo/）
async function pickLogoImage() {
  error.value = ''
  try {
    const { pickAndCopyImage } = await import('@/composables/useAssetImagePicker')
    const rel = await pickAndCopyImage('logo')
    if (!rel) return
    form.value.logo_image = rel
    if (!form.value.logo_image_enabled) form.value.logo_image_enabled = true
  } catch (e) {
    error.value = t('settings.logoImportFailed', { error: String(e) })
  }
}

// 移除 LOGO 图片
async function removeLogoImage() {
  form.value.logo_image = ''
  form.value.logo_image_enabled = false
}

// 保存
async function save() {
  error.value = ''
  // 启用图片但没有图片时，自动回退为不启用
  if (form.value.logo_image_enabled && !form.value.logo_image) {
    form.value.logo_image_enabled = false
  }
  // LOGO 文字为空时回退默认
  if (!form.value.logo_text.trim()) {
    form.value.logo_text = 'MyLauncher'
  }
  // LOGO 图标为空时回退默认
  if (!form.value.logo_icon.trim()) {
    form.value.logo_icon = 'Flower2'
    form.value.logo_icon_type = 'lucide'
  }
  // Favicon 获取源：按行拆分、去空白；全空时回落默认
  let favicon_sources = form.value.favicon_api_sources_text
    .split('\n')
    .map((line) => line.trim())
    .filter((line) => line.length > 0)
  if (favicon_sources.length === 0) {
    favicon_sources = [...DEFAULT_FAVICON_API_SOURCES]
    form.value.favicon_api_sources_text = favicon_sources.join('\n')
  }

  saving.value = true
  try {
    // 先写自启注册表（失败则中断，避免配置显示已开但实际未生效）
    try {
      await set_autorun(form.value.autorun, form.value.autorun_silent)
    } catch (e) {
      error.value = t('settings.autorunFailed', { error: String(e) })
      saving.value = false
      return
    }
    await saveSettings({
      logo_icon: form.value.logo_icon.trim(),
      logo_icon_type: form.value.logo_icon_type,
      logo_text: form.value.logo_text.trim(),
      logo_image: form.value.logo_image,
      logo_image_enabled: form.value.logo_image_enabled,
      close_action: form.value.close_action,
      favicon_api_sources: favicon_sources,
      card_cover_ratio: form.value.card_cover_ratio,
      masonry_max_height: form.value.masonry_max_height,
      accent_color: form.value.accent_color,
      sidebar_toggle_style: form.value.sidebar_toggle_style,
      ui_skin: form.value.ui_skin,
    })
    emit('close')
  } catch (e) {
    error.value = t('settings.saveFailed', { error: String(e) })
  } finally {
    saving.value = false
  }
}

// ─── 界面语言 ───
const { t } = useI18n()
const languages = ref<LangInfo[]>([])
const currentLangCode = ref(state.config.language || 'zh-CN')
const switchingLang = ref(false)

/** 拉取已安装语言列表（每次打开设置页/点击刷新时实时扫描） */
async function loadLanguages() {
  try {
    languages.value = await list_languages()
  } catch {
    languages.value = []
  }
}

/** 切换语言：加载新消息表 → 整体替换 → 持久化到 config.json */
async function changeLanguage(code: string) {
  if (!code || code === currentLangCode.value) return
  switchingLang.value = true
  try {
    const ok = await setLocale(code)
    if (ok) {
      await saveSettings({ language: code })
      currentLangCode.value = code
    } else {
      error.value = t('settings.language.switchFailed', { error: code })
    }
  } catch (e) {
    error.value = t('settings.language.switchFailed', { error: String(e) })
  } finally {
    switchingLang.value = false
  }
}

</script>

<template>
  <div class="dialog-overlay settings-overlay" @click.self="!saving && $emit('close')">
    <div class="dialog settings-dialog">
      <div class="dialog-header">
        <span>{{ t('settings.title') }}</span>
        <button class="btn btn-icon" @click="$emit('close')"><AppIcon name="X" :size="14" /></button>
      </div>

      <!-- Tab 导航 -->
      <div class="settings-tabs">
        <button
          v-for="tab in tabs"
          :key="tab.id"
          class="settings-tab"
          :class="{ active: activeTab === tab.id }"
          @click="activeTab = tab.id"
        >
          <AppIcon :name="tab.icon" :size="14" class="tab-icon" />
          <span class="tab-label">{{ t(tab.labelKey) }}</span>
        </button>
      </div>

      <div class="dialog-body">
        <!-- ══════════ 外观 ══════════ -->
        <template v-if="activeTab === 'appearance'">
          <!-- 界面语言 -->
          <div class="section-title">{{ t('settings.language') }}</div>
          <div class="setting-group">
            <div class="form-row">
              <label class="form-label">{{ t('settings.language') }}</label>
              <div class="form-control lang-row">
                <select
                  class="select"
                  :value="currentLangCode"
                  :disabled="switchingLang"
                  @change="changeLanguage(($event.target as HTMLSelectElement).value)"
                >
                  <option v-for="lang in languages" :key="lang.code" :value="lang.code" :disabled="!lang.valid">
                    {{ lang.name }}{{ lang.is_default ? `（${t('settings.language.default')}）` : '' }}{{ lang.valid ? ` · ${t('settings.language.completeness', { percent: lang.completeness })}` : t('settings.language.corrupted') }}
                  </option>
                </select>
                <button class="btn" :disabled="switchingLang" @click="loadLanguages">{{ t('settings.language.refresh') }}</button>
                <button class="btn" @click="open_lang_dir()">{{ t('settings.language.openFolder') }}</button>
              </div>
            </div>
            <div class="form-hint">{{ t('settings.language.hint') }}</div>
          </div>

          <!-- 界面风格（整套换肤） -->
          <div class="section-title">{{ t('settings.skin') }}</div>
          <div class="setting-group">
            <div class="form-row">
              <label class="form-label">{{ t('settings.skin') }}</label>
              <div class="form-control">
                <div class="skin-row">
                  <button
                    v-for="s in SKINS"
                    :key="s.id"
                    class="skin-card"
                    :class="{ active: form.ui_skin === s.id }"
                    :title="t(s.labelKey)"
                    @click="pickSkin(s.id)"
                  >
                    <span class="skin-preview" :class="'sk-' + s.id">
                      <span class="sk-side"></span>
                      <span class="sk-body">
                        <span class="sk-card">
                          <span class="sk-dot"></span>
                          <span class="sk-lines">
                            <span class="sk-line"></span>
                            <span class="sk-line short"></span>
                          </span>
                        </span>
                      </span>
                    </span>
                    <span class="skin-name">{{ t(s.labelKey) }}</span>
                  </button>
                </div>
                <div class="form-hint">{{ t('settings.skinHint') }}</div>
              </div>
            </div>
          </div>

          <!-- 主题色 -->
          <div class="section-title">{{ t('settings.accent') }}</div>
          <div class="setting-group">
            <div class="form-row">
              <label class="form-label">{{ t('settings.accent') }}</label>
              <div class="form-control">
                <div class="accent-row">
                  <button
                    v-for="a in ACCENT_PRESETS"
                    :key="a.id"
                    class="accent-swatch"
                    :class="{ active: form.accent_color === a.id }"
                    :title="t(a.labelKey)"
                    :aria-label="t(a.labelKey)"
                    :style="{ background: `var(--swatch-${a.id})` }"
                    @click="pickAccent(a.id)"
                  >
                    <AppIcon v-if="form.accent_color === a.id" name="Check" :size="13" class="accent-check" />
                  </button>
                </div>
                <div class="form-hint">{{ t('settings.accentHint') }}</div>
              </div>
            </div>
          </div>

          <!-- 侧栏折叠按钮样式 -->
          <div class="section-title">{{ t('settings.toggleStyle') }}</div>
          <div class="setting-group">
            <div class="form-row">
              <label class="form-label">{{ t('settings.toggleStyle') }}</label>
              <div class="form-control">
                <div class="toggle-style-row">
                  <button
                    v-for="s in TOGGLE_STYLES"
                    :key="s.id"
                    class="toggle-style-card"
                    :class="{ active: form.sidebar_toggle_style === s.id }"
                    :title="t(s.labelKey)"
                    @click="pickToggleStyle(s.id)"
                  >
                    <span class="toggle-style-preview" :class="'pv-' + s.id">
                      <span class="pv-sidebar"></span>
                      <span class="pv-content"></span>
                      <span class="pv-btn">
                        <svg viewBox="0 0 16 16" aria-hidden="true">
                          <path d="M9.8 3.6 5.4 8l4.4 4.4" />
                        </svg>
                      </span>
                    </span>
                    <span class="toggle-style-name">{{ t(s.labelKey) }}</span>
                  </button>
                </div>
                <div class="form-hint">{{ t('settings.toggleStyleHint') }}</div>
              </div>
            </div>
          </div>

          <!-- LOGO 设置 -->
          <div class="section-title">{{ t('settings.logo') }}</div>
          <div class="setting-group">
            <div class="form-row">
              <label class="form-label">{{ t('settings.logoIcon') }}</label>
              <div class="form-control">
                <IconPicker
                  :current-type="form.logo_icon_type"
                  :current-source="form.logo_icon"
                  upload-dir="icons/custom"
                  @select-icon="selectIcon"
                  @upload="onIconUploaded"
                />
              </div>
            </div>
            <div class="form-row">
              <label class="form-label">{{ t('settings.logoText') }}</label>
              <div class="form-control">
                <input v-model="form.logo_text" class="input" placeholder="MyLauncher" maxlength="20" />
                <div class="form-hint">{{ t('settings.logoTextHint') }}</div>
              </div>
            </div>
            <div class="form-row">
              <label class="form-label">{{ t('settings.logoImage') }}</label>
              <div class="form-control">
                <div class="logo-image-row">
                  <button class="btn" @click="pickLogoImage">{{ t('settings.pickImage') }}</button>
                  <button v-if="form.logo_image" class="btn btn-danger" @click="removeLogoImage">{{ t('common.remove') }}</button>
                  <label class="checkbox-label">
                    <input v-model="form.logo_image_enabled" type="checkbox" :disabled="!form.logo_image" />
                    {{ t('settings.logoImageEnabled') }}
                  </label>
                </div>
                <div class="form-hint">{{ t('settings.logoImageHint') }}</div>
                <!-- 预览（单图铺满，模拟 LOGO 区域实际效果） -->
                <div v-if="form.logo_image" class="logo-preview" :class="{ disabled: !form.logo_image_enabled }">
                  <div class="logo-preview-box">
                    <img v-if="logoImagePreview" :src="logoImagePreview" class="logo-preview-img" alt="LOGO 预览" />
                  </div>
                  <div class="logo-preview-filename">{{ form.logo_image }}</div>
                </div>
              </div>
            </div>
          </div>

          <!-- 列表展示 -->
          <div class="section-title">{{ t('settings.listDisplay') }}</div>
          <div class="setting-group">
            <div class="form-row">
              <label class="form-label">{{ t('settings.coverRatio') }}</label>
              <select v-model="form.card_cover_ratio" class="select">
                <option v-for="r in coverRatioOptions" :key="r" :value="r">{{ r }}</option>
              </select>
            </div>
            <div class="form-row">
              <label class="form-label">{{ t('settings.masonryMaxHeight') }}</label>
              <input v-model.number="form.masonry_max_height" type="number" min="120" max="960" step="10" class="input" />
            </div>
            <div class="form-hint">{{ t('settings.listDisplayHint') }}</div>
          </div>
        </template>

        <!-- ══════════ 高级 ══════════ -->
        <template v-if="activeTab === 'advanced'">
          <!-- 关闭按钮行为 -->
          <div class="section-title">{{ t('settings.closeAction') }}</div>
          <div class="setting-group">
            <div class="radio-group">
              <label class="radio-option" :class="{ active: form.close_action === 'tray' }">
                <input v-model="form.close_action" type="radio" value="tray" />
                <span class="radio-text">
                  <span class="radio-title">{{ t('settings.closeToTray') }}</span>
                  <span class="radio-desc">{{ t('settings.closeToTrayDesc') }}</span>
                </span>
              </label>
              <label class="radio-option" :class="{ active: form.close_action === 'close' }">
                <input v-model="form.close_action" type="radio" value="close" />
                <span class="radio-text">
                  <span class="radio-title">{{ t('settings.closeDirectly') }}</span>
                  <span class="radio-desc">{{ t('settings.closeDirectlyDesc') }}</span>
                </span>
              </label>
            </div>
          </div>

          <!-- 开机自启 -->
          <div class="section-title">{{ t('settings.autorun') }}</div>
          <div class="setting-group">
            <label class="checkbox-label">
              <input v-model="form.autorun" type="checkbox" />
              {{ t('settings.autorunItem') }}
            </label>
            <label class="checkbox-label autorun-sub" :class="{ disabled: !form.autorun }">
              <input v-model="form.autorun_silent" type="checkbox" :disabled="!form.autorun" />
              {{ t('settings.autorunSilent') }}
            </label>
            <div class="form-hint">{{ t('settings.autorunHint') }}</div>
          </div>

          <!-- Favicon 获取源 -->
          <div class="section-title">{{ t('settings.favicon') }}</div>
          <div class="setting-group">
            <div class="form-hint favicon-hint">
              {{ t('settings.faviconHint') }}
            </div>
            <textarea
              v-model="form.favicon_api_sources_text"
              class="textarea favicon-textarea"
              rows="4"
              spellcheck="false"
              placeholder="https://a.favicon.im/{url}?larger=true"
            ></textarea>
            <div class="favicon-actions">
              <button class="btn" @click="resetFaviconApiSources">{{ t('settings.faviconReset') }}</button>
            </div>
          </div>
        </template>

        <!-- ══════════ 插件 ══════════ -->
        <template v-if="activeTab === 'plugins'">
          <div class="section-title">{{ t('settings.plugins') }}</div>
          <PluginV2Panel />
        </template>
      </div>

      <div class="dialog-footer">
        <span v-if="error" class="error-text">{{ error }}</span>
        <button class="btn" :disabled="saving" @click="$emit('close')">{{ t('common.cancel') }}</button>
        <button class="btn btn-primary" :disabled="saving" @click="save">{{ saving ? t('common.saving') : t('common.save') }}</button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.settings-dialog {
  width: 800px;
  /* 窗口过窄时收回来，留出左右边距（不产生横向滚动） */
  max-width: calc(100vw - 56px);
}

/* 设置对话框顶部对齐，避免切换 Tab 时高度变化导致垂直跳动 */
.settings-overlay {
  align-items: flex-start;
  padding-top: 40px;
}

/* ─── Tab 导航 ─── */
.settings-tabs {
  display: flex;
  border-bottom: 1px solid var(--color-border);
  padding: 0 4px;
}

.settings-tab {
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  padding: 10px 4px;
  border: none;
  background: none;
  cursor: pointer;
  font-size: 13px;
  color: var(--color-text-secondary);
  border-bottom: 2px solid transparent;
  transition: all var(--transition);
  border-radius: 0;
}

.settings-tab:hover {
  color: var(--color-text);
  background: var(--color-bg-hover);
}

.settings-tab.active {
  color: var(--color-primary);
  border-bottom-color: var(--color-primary);
  font-weight: 600;
}

.tab-icon {
  font-size: 14px;
  line-height: 1;
}

.tab-label {
  font-size: 13px;
}

.setting-group {
  margin-bottom: 20px;
}

/* ─── 界面语言行 ─── */
.lang-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.lang-row .select {
  flex: 1;
  min-width: 160px;
}

.form-control {
  flex: 1;
  min-width: 0;
}

/* ─── LOGO 图片行 ─── */
.logo-image-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.checkbox-label {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
  cursor: pointer;
  color: var(--color-text);
}

.checkbox-label input[type='checkbox'] {
  cursor: pointer;
  accent-color: var(--color-primary);
}

.checkbox-label input[type='checkbox']:disabled {
  cursor: not-allowed;
}

/* ─── LOGO 预览 ─── */
.logo-preview {
  margin-top: 10px;
  display: flex;
  align-items: center;
  gap: 12px;
}

.logo-preview.disabled {
  opacity: 0.5;
}

.logo-preview-box {
  width: 180px;
  height: 48px;
  border: 1px solid var(--color-border-light);
  border-radius: var(--radius-sm);
  background: var(--color-bg-card);
  display: flex;
  align-items: center;
  flex-shrink: 0;
  position: relative;
  overflow: hidden;
}

.logo-preview-img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}

.logo-preview-filename {
  font-size: 11.5px;
  color: var(--color-text-tertiary);
  word-break: break-all;
}

/* ─── 开机自启 ─── */
.autorun-sub {
  margin-top: 8px;
  margin-left: 22px;
}

.autorun-sub.disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

/* ─── 单选组 ─── */
.radio-group {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.radio-option {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 10px 14px;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-md);
  cursor: pointer;
  transition: all var(--transition);
}

.radio-option:hover {
  background: var(--color-bg-hover);
}

.radio-option.active {
  border-color: var(--color-primary);
  background: var(--color-primary-bg);
}

.radio-option input[type='radio'] {
  margin-top: 3px;
  cursor: pointer;
  accent-color: var(--color-primary);
}

.radio-text {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.radio-title {
  font-size: 13px;
  font-weight: 500;
  color: var(--color-text);
}

.radio-desc {
  font-size: 11.5px;
  color: var(--color-text-tertiary);
}

.error-text {
  margin-right: auto;
  font-size: 12px;
  color: var(--color-danger);
}

/* ─── Favicon 获取源 ─── */
.favicon-hint {
  margin-bottom: 8px;
  line-height: 1.6;
}

.favicon-textarea {
  width: 100%;
  font-size: 12.5px;
  font-family: 'Cascadia Code', 'Consolas', monospace;
  line-height: 1.7;
  resize: vertical;
  min-height: 92px;
}

.favicon-actions {
  margin-top: 8px;
  display: flex;
  align-items: center;
  gap: 8px;
}

/* ─── 主题色色板 ─── */
.accent-row {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  padding: 2px 0 4px;
}

.accent-swatch {
  width: 26px;
  height: 26px;
  border-radius: 50%;
  border: none;
  cursor: pointer;
  display: flex;
  align-items: center;
  justify-content: center;
  color: #fff;
  font-size: 12px;
  font-weight: 700;
  box-shadow: inset 0 0 0 1px rgba(0, 0, 0, 0.08);
  transition: transform var(--transition), box-shadow var(--transition);
}

.accent-swatch:hover {
  transform: scale(1.1);
}

.accent-swatch.active {
  transform: scale(1.05);
  box-shadow: 0 0 0 2px var(--color-bg-card), 0 0 0 4px var(--color-primary);
}

html.dark .accent-swatch {
  color: #1b1b1a;
}

html.dark .accent-swatch.active {
  box-shadow: 0 0 0 2px var(--color-bg-card), 0 0 0 4px var(--color-primary);
}

/* ─── 侧栏折叠按钮样式选择 ─── */
.toggle-style-row {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
}

.toggle-style-card {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 6px;
  padding: 8px 8px 6px;
  border: 1px solid var(--color-border-light);
  border-radius: var(--radius-md);
  background: var(--color-bg-card);
  cursor: pointer;
  transition: border-color 0.15s ease, box-shadow 0.15s ease, transform 0.15s ease;
}

.toggle-style-card:hover {
  border-color: var(--color-border);
  box-shadow: var(--shadow-1);
  transform: translateY(-1px);
}

.toggle-style-card.active {
  border-color: var(--color-primary);
  box-shadow: 0 0 0 1px var(--color-primary);
}

.toggle-style-name {
  font-size: 12px;
  color: var(--color-text-secondary);
  white-space: nowrap;
}

.toggle-style-card.active .toggle-style-name {
  color: var(--color-primary);
  font-weight: 600;
}

/* 缩略预览：左窄条=侧栏，右侧=内容区，中间放按钮本体 */
.toggle-style-preview {
  position: relative;
  display: flex;
  width: 86px;
  height: 46px;
  border-radius: 7px;
  overflow: hidden;
  background: var(--color-bg);
  border: 1px solid var(--color-border-light);
}

.pv-sidebar {
  width: 26px;
  height: 100%;
  background: var(--color-bg-sidebar);
}

.pv-content {
  flex: 1;
  height: 100%;
  background: var(--color-bg-card);
}

.pv-btn {
  position: absolute;
  top: 50%;
  left: 26px;
  display: flex;
  align-items: center;
  justify-content: center;
  color: var(--color-text-tertiary);
  background: var(--color-bg-card);
}

.pv-btn svg {
  width: 8px;
  height: 8px;
  fill: none;
  stroke: currentColor;
  stroke-width: 2;
  stroke-linecap: round;
  stroke-linejoin: round;
}

/* ① 圆钮 */
.pv-circle .pv-btn {
  width: 13px;
  height: 13px;
  border: 1px solid var(--color-border-light);
  border-radius: 50%;
  box-shadow: var(--shadow-1);
  transform: translate(-50%, -50%);
  opacity: 0.75;
}

/* ② 极简箭头（无容器） */
.pv-ghost .pv-btn {
  width: 13px;
  height: 15px;
  background: transparent;
  border: none;
  transform: translate(-50%, -50%);
  opacity: 0.55;
}

.pv-ghost .pv-btn svg {
  width: 9px;
  height: 9px;
}

/* ③ 贴边凸耳 */
.pv-tab .pv-btn {
  width: 9px;
  height: 20px;
  border: 1px solid var(--color-border-light);
  border-left: none;
  border-radius: 0 5px 5px 0;
  box-shadow: var(--shadow-1);
  transform: translateY(-50%);
  opacity: 0.85;
}

.pv-tab .pv-btn svg {
  width: 6px;
  height: 6px;
}

/* ④ 悬浮胶囊 */
.pv-pill .pv-btn {
  width: 8px;
  height: 17px;
  border: 1px solid var(--color-border-light);
  border-radius: 999px;
  box-shadow: var(--shadow-1);
  transform: translate(-50%, -50%);
  opacity: 0.7;
}

.pv-pill .pv-btn svg {
  width: 6px;
  height: 6px;
}

/* ─── 界面风格选择（预览用固定配色，不受当前皮肤影响）─── */
.skin-row {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
}

.skin-card {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 6px;
  padding: 8px 8px 6px;
  border: 1px solid var(--color-border-light);
  border-radius: var(--radius-md);
  background: var(--color-bg-card);
  cursor: pointer;
  transition: border-color 0.15s ease, box-shadow 0.15s ease, transform 0.15s ease;
}

.skin-card:hover {
  border-color: var(--color-border);
  box-shadow: var(--shadow-1);
  transform: translateY(-1px);
}

.skin-card.active {
  border-color: var(--color-primary);
  box-shadow: 0 0 0 1px var(--color-primary);
}

.skin-name {
  font-size: 12px;
  color: var(--color-text-secondary);
  white-space: nowrap;
}

.skin-card.active .skin-name {
  color: var(--color-primary);
  font-weight: 600;
}

.skin-preview {
  display: flex;
  width: 92px;
  height: 50px;
  border-radius: 7px;
  overflow: hidden;
}

.sk-side {
  width: 26px;
  height: 100%;
}

.sk-body {
  flex: 1;
  display: flex;
  padding: 6px;
}

.sk-card {
  flex: 1;
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 5px;
}

.sk-dot {
  width: 13px;
  height: 13px;
  border-radius: 4px;
  flex-shrink: 0;
}

.sk-lines {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 3px;
}

.sk-line {
  height: 3px;
  border-radius: 2px;
}

.sk-line.short {
  width: 62%;
}

/* soft 柔和卡片 */
.sk-soft .sk-side { background: #f2f1ec; }
.sk-soft .sk-body { background: #f7f6f3; }
.sk-soft .sk-card { background: #fff; border-radius: 9px; box-shadow: 0 3px 8px rgba(35, 33, 30, 0.1); }
.sk-soft .sk-dot { background: #e9f2fb; border-radius: 5px; }
.sk-soft .sk-line { background: #ddd9d1; }

/* minimal 极简扁平 */
.sk-minimal .sk-side { background: #f5f5f6; }
.sk-minimal .sk-body { background: #fafafa; }
.sk-minimal .sk-card { background: #fff; border: 1px solid #e4e4e7; border-radius: 3px; }
.sk-minimal .sk-dot { background: #f4f4f5; border-radius: 2px; }
.sk-minimal .sk-line { background: #d4d4d8; border-radius: 1px; }

/* glass 玻璃拟态 */
.sk-glass .sk-side { background: rgba(255, 255, 255, 0.42); }
.sk-glass .sk-body {
  background: linear-gradient(135deg, #b9d2ff 0%, #d9c9ff 55%, #ffc9e2 100%);
}
.sk-glass .sk-card {
  background: rgba(255, 255, 255, 0.68);
  border: 1px solid rgba(255, 255, 255, 0.9);
  border-radius: 9px;
  box-shadow: 0 4px 10px rgba(70, 90, 140, 0.18);
}
.sk-glass .sk-dot { background: rgba(255, 255, 255, 0.85); border-radius: 5px; }
.sk-glass .sk-line { background: rgba(90, 110, 150, 0.35); }

/* fluent 经典 Win11 */
.sk-fluent .sk-side { background: #f3f3f3; }
.sk-fluent .sk-body { background: #f3f3f3; }
.sk-fluent .sk-card { background: #fdfdfd; border: 1px solid #e3e3e3; border-radius: 5px; }
.sk-fluent .sk-dot { background: #e8eff9; border-radius: 3px; }
.sk-fluent .sk-line { background: #dcdcdc; }

</style>