<script setup lang="ts">
import AppIcon from '@/components/AppIcon.vue'
/**
 * 插件面板：启停开关、权限授予、配置、自检、日志、打开插件窗口。
 *
 * 插件不常驻：宿主启动时不拉起，打开插件窗口才起、关窗即停，
 * 所以这里没有「启动/停止」按钮 —— 运行状态只用于展示。
 */
import { ref, onMounted } from 'vue'
import {
  plugin_v2_list, plugin_v2_logs,
  plugin_v2_get_config, plugin_v2_set_config, plugin_v2_open_window,
  plugin_v2_set_grants, plugin_v2_set_enabled, plugin_v2_selfcheck,
  plugin_v2_gateway_url, open_plugins_dir, plugin_v2_set_quick_visible,
} from '@/api'
import { useI18n } from '@/composables/useI18n'
import PyEnvPanel from '@/components/settings/PyEnvPanel.vue'
import type { PluginV2Status, SelfCheckStep } from '@/types'

const { t } = useI18n()

const plugins = ref<PluginV2Status[]>([])
const gateway = ref('')
const busy = ref<Record<string, boolean>>({})
const logs = ref<Record<string, string[]>>({})
const logOpen = ref<Record<string, boolean>>({})
const configs = ref<Record<string, Record<string, unknown>>>({})
const checks = ref<Record<string, SelfCheckStep[]>>({})
const errors = ref<Record<string, string>>({})

function isBusy(id: string) { return !!busy.value[id] }
function setBusy(id: string, v: boolean) { busy.value = { ...busy.value, [id]: v } }
function setError(id: string, msg: string) { errors.value = { ...errors.value, [id]: msg } }

async function load() {
  try {
    plugins.value = await plugin_v2_list()
    gateway.value = await plugin_v2_gateway_url()
    for (const p of plugins.value) {
      if (!(p.id in configs.value)) {
        configs.value[p.id] = await plugin_v2_get_config(p.id).catch(() => ({}))
      }
    }
  } catch (e) {
    console.error('读取 v2 插件失败', e)
  }
}

function openPluginsDir() {
  open_plugins_dir().catch(() => {})
}

async function toggleEnabled(p: PluginV2Status) {
  setBusy(p.id, true)
  try {
    await plugin_v2_set_enabled(p.id, !p.enabled)
    await load()
  } catch (e) {
    setError(p.id, String(e))
  } finally {
    setBusy(p.id, false)
  }
}

async function openWindow(p: PluginV2Status) {
  setBusy(p.id, true)
  setError(p.id, '')
  try {
    // 插件进程由宿主在开窗时拉起，这里不再手动 start
    await plugin_v2_open_window(p.id)
    await load()
  } catch (e) {
    setError(p.id, String(e))
  } finally {
    setBusy(p.id, false)
  }
}

async function refreshLogs(p: PluginV2Status) {
  logOpen.value = { ...logOpen.value, [p.id]: !logOpen.value[p.id] }
  if (logOpen.value[p.id]) {
    logs.value = { ...logs.value, [p.id]: await plugin_v2_logs(p.id).catch(() => []) }
  }
}

async function runSelfcheck(p: PluginV2Status) {
  setBusy(p.id, true)
  try {
    checks.value = { ...checks.value, [p.id]: await plugin_v2_selfcheck(p.id) }
    await load()
  } catch (e) {
    setError(p.id, String(e))
  } finally {
    setBusy(p.id, false)
  }
}

/** 敏感权限勾选即保存；已运行的插件会被宿主重启以重建 token */
async function toggleGrant(p: PluginV2Status, permId: string) {
  const next = new Set(p.granted)
  if (next.has(permId)) next.delete(permId)
  else next.add(permId)
  setBusy(p.id, true)
  try {
    await plugin_v2_set_grants(p.id, [...next])
    await load()
  } catch (e) {
    setError(p.id, String(e))
  } finally {
    setBusy(p.id, false)
  }
}

/** 快速启动开关：切换即写插件私有配置，底栏/抽屉由 plugins:changed 自行刷新 */
async function toggleQuickVisible(p: PluginV2Status) {
  setBusy(p.id, true)
  try {
    await plugin_v2_set_quick_visible(p.id, !p.quick_visible)
    await load()
  } catch (e) {
    setError(p.id, String(e))
  } finally {
    setBusy(p.id, false)
  }
}

function fieldValue(p: PluginV2Status, key: string, fallback: unknown) {
  const cfg = configs.value[p.id] || {}
  return cfg[key] !== undefined ? cfg[key] : fallback
}

function setField(p: PluginV2Status, key: string, value: unknown) {
  configs.value = { ...configs.value, [p.id]: { ...(configs.value[p.id] || {}), [key]: value } }
}

async function saveConfig(p: PluginV2Status) {
  setBusy(p.id, true)
  setError(p.id, '')
  try {
    await plugin_v2_set_config(p.id, configs.value[p.id] || {})
  } catch (e) {
    setError(p.id, String(e))
  } finally {
    setBusy(p.id, false)
  }
}

onMounted(load)
</script>

<template>
  <div class="v2-panel">
    <div class="v2-head">
      <div class="v2-head-text">
        <div class="v2-title">{{ t('settings.v2Plugins') }}</div>
        <div class="v2-hint">{{ t('settings.v2PluginsHint') }}</div>
      </div>
      <div class="v2-head-actions">
        <button class="v2-btn" type="button" @click="openPluginsDir"><AppIcon name="FolderOpen" :size="13" /> {{ t('settings.pluginsOpenDir') }}</button>
        <button class="v2-btn" type="button" @click="load"><AppIcon name="RefreshCw" :size="13" /> {{ t('settings.v2Refresh') }}</button>
      </div>
    </div>

    <!-- Python 环境：检测 + 解释器路径（插件都靠本地 Python 跑） -->
    <PyEnvPanel />

    <div v-if="plugins.length === 0" class="v2-empty">{{ t('settings.v2PluginsEmpty') }}</div>

    <div v-for="p in plugins" :key="p.id" class="v2-card" :class="{ 'is-off': !p.enabled, 'is-error': p.status === 'error' }">
      <div class="v2-row">
        <span class="v2-name">{{ p.name }}</span>
        <span v-if="p.version" class="v2-ver">v{{ p.version }}</span>
        <span class="v2-badge" :class="p.status">{{ p.status === 'ok' ? t('settings.pluginOk') : t('settings.pluginError') }}</span>
        <span v-if="p.status === 'ok'" class="v2-badge" :class="p.running ? 'running' : 'stopped'">
          {{ p.running ? t('settings.v2Running') : t('settings.v2Stopped') }}
        </span>
        <span v-if="p.running" class="v2-port">:{{ p.port }}</span>
        <span class="v2-grow"></span>
        <button
          class="v2-switch" :class="{ on: p.enabled }" type="button" role="switch"
          :aria-checked="p.enabled" :disabled="isBusy(p.id)" @click="toggleEnabled(p)"
        >
          <span class="v2-switch-knob"></span>
        </button>
      </div>

      <div v-if="p.description" class="v2-desc">{{ p.description }}</div>
      <div v-if="p.status === 'error'" class="v2-error">{{ p.message }}</div>
      <div v-if="errors[p.id]" class="v2-error">{{ errors[p.id] }}</div>

      <div class="v2-actions">
        <button v-if="p.has_window" class="v2-btn primary" type="button" :disabled="isBusy(p.id) || !p.enabled" @click="openWindow(p)">
          {{ t('settings.v2Window') }}
        </button>
        <span v-else class="v2-hint">{{ t('settings.v2NoWindow') }}</span>
        <button class="v2-btn" type="button" :disabled="isBusy(p.id)" @click="runSelfcheck(p)">{{ t('settings.v2Selfcheck') }}</button>
        <button class="v2-btn" type="button" @click="refreshLogs(p)">{{ t('settings.v2Logs') }}</button>
      </div>

      <!-- 权限 -->
      <div v-if="p.permissions.some(x => x.declared)" class="v2-section">
        <div class="v2-label">{{ t('settings.v2Permissions') }}</div>
        <div class="v2-chips">
          <label
            v-for="perm in p.permissions.filter(x => x.declared)"
            :key="perm.id"
            class="v2-chip"
            :class="{ granted: perm.granted, sensitive: perm.sensitive }"
          >
            <input
              type="checkbox" :checked="perm.granted" :disabled="!perm.sensitive || isBusy(p.id)"
              @change="perm.sensitive && toggleGrant(p, perm.id)"
            />
            <span>{{ perm.id }}</span>
            <span v-if="perm.sensitive" class="v2-chip-tag">{{ t('settings.v2Sensitive') }}</span>
          </label>
        </div>
        <div v-if="p.permissions.some(x => x.declared && x.sensitive)" class="v2-hint">{{ t('settings.v2GrantHint') }}</div>
      </div>

      <!-- 配置：插件自身设置 + 快速启动开关（属于插件自己的设置项） -->
      <div v-if="p.settings.length || p.has_quick" class="v2-section">
        <div class="v2-label">{{ t('settings.v2Settings') }}</div>
        <div v-if="p.has_quick" class="v2-field v2-field-switch">
          <span class="v2-field-label">{{ t('settings.v2QuickVisible') }}</span>
          <input
            type="checkbox" :checked="p.quick_visible" :disabled="isBusy(p.id)"
            @change="toggleQuickVisible(p)"
          />
          <span class="v2-field-hint">{{ t('settings.v2QuickVisibleHint') }}</span>
        </div>
        <div v-for="field in p.settings" :key="field.key" class="v2-field">
          <span class="v2-field-label">{{ field.label || field.key }}</span>
          <select
            v-if="field.type === 'select'"
            :value="fieldValue(p, field.key, field.default)"
            @change="setField(p, field.key, ($event.target as HTMLSelectElement).value)"
          >
            <option v-for="opt in (field.options || [])" :key="opt" :value="opt">{{ opt }}</option>
          </select>
          <input
            v-else-if="field.type === 'number'"
            type="number" :value="fieldValue(p, field.key, field.default)"
            @input="setField(p, field.key, Number(($event.target as HTMLInputElement).value))"
          />
          <input
            v-else-if="field.type === 'switch'"
            type="checkbox" :checked="!!fieldValue(p, field.key, field.default)"
            @change="setField(p, field.key, ($event.target as HTMLInputElement).checked)"
          />
          <input
            v-else type="text" :value="fieldValue(p, field.key, field.default)"
            @input="setField(p, field.key, ($event.target as HTMLInputElement).value)"
          />
        </div>
        <button v-if="p.settings.length" class="v2-btn" type="button" :disabled="isBusy(p.id)" @click="saveConfig(p)">{{ t('settings.v2SaveConfig') }}</button>
      </div>

      <!-- 日志 -->
      <div v-if="logOpen[p.id]" class="v2-section">
        <div class="v2-label">{{ t('settings.v2Logs') }}</div>
        <pre v-if="(logs[p.id] || []).length" class="v2-logs">{{ (logs[p.id] || []).join('\n') }}</pre>
        <div v-else class="v2-hint">{{ t('settings.v2NoLogs') }}</div>
      </div>

      <!-- 自检 -->
      <div v-if="checks[p.id]" class="v2-section">
        <div class="v2-label">{{ t('settings.v2SelfcheckTitle') }}</div>
        <div v-for="step in checks[p.id]" :key="step.name" class="v2-check" :class="{ ok: step.ok }">
          <span class="v2-check-dot"><AppIcon :name="step.ok ? 'Check' : 'X'" :size="11" /></span>
          <span class="v2-check-name">{{ step.name }}</span>
          <span class="v2-check-detail">{{ step.detail }}</span>
        </div>
      </div>
    </div>

    <div v-if="gateway" class="v2-gateway">{{ t('settings.v2Gateway') }}: {{ gateway }}</div>
  </div>
</template>

<style scoped>
.v2-panel { display: flex; flex-direction: column; gap: 10px; }
.v2-head { display: flex; align-items: flex-start; gap: 12px; }
.v2-head-text { flex: 1; min-width: 0; } /* 提示文字可收缩换行，避免挤压右侧按钮 */
.v2-head-actions { display: flex; gap: 6px; margin-left: auto; flex-shrink: 0; white-space: nowrap; }
.v2-title { font-size: 13px; font-weight: 600; color: var(--color-text); }
.v2-hint { font-size: 12px; color: var(--color-text-secondary); line-height: 1.6; }
.v2-grow { flex: 1; }
.v2-empty { font-size: 12px; color: var(--color-text-secondary); padding: 8px 0; }

.v2-card {
  border: 1px solid var(--color-border);
  border-radius: var(--radius-lg, 12px);
  padding: 12px;
  background: var(--color-bg-elevated, var(--color-bg));
  display: flex;
  flex-direction: column;
  gap: 8px;
}
/* 停用只压暗内容，开关本身保持满对比度 —— 否则最需要看清的地方反而最淡 */
.v2-card.is-off .v2-name,
.v2-card.is-off .v2-ver,
.v2-card.is-off .v2-desc,
.v2-card.is-off .v2-actions,
.v2-card.is-off .v2-section { opacity: 0.62; }
.v2-card.is-error { border-color: var(--color-danger, #d9534f); }

.v2-row { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.v2-name { font-size: 13px; font-weight: 600; color: var(--color-text); }
.v2-ver, .v2-port { font-size: 11px; color: var(--color-text-secondary); }
.v2-desc { font-size: 12px; color: var(--color-text-secondary); }
.v2-error { font-size: 12px; color: var(--color-danger, #d9534f); word-break: break-all; }

.v2-badge {
  font-size: 11px;
  padding: 1px 7px;
  border-radius: 999px;
  border: 1px solid var(--color-border);
  color: var(--color-text-secondary);
}
.v2-badge.running { color: var(--color-accent); border-color: var(--color-accent); }
.v2-badge.error { color: var(--color-danger, #d9534f); border-color: currentColor; }

.v2-actions { display: flex; gap: 8px; flex-wrap: wrap; }
.v2-btn {
  font-size: 12px;
  padding: 5px 12px;
  border-radius: 9px;
  border: 1px solid var(--color-border);
  background: transparent;
  color: var(--color-text);
  cursor: pointer;
  white-space: nowrap;
  transition: background var(--transition, 0.15s);
}
.v2-btn:hover:not(:disabled) { background: var(--color-bg-hover); }
.v2-btn:disabled { opacity: 0.45; cursor: not-allowed; }
.v2-btn.primary { border-color: var(--color-accent); color: var(--color-accent); }

.v2-section { display: flex; flex-direction: column; gap: 6px; border-top: 1px dashed var(--color-border); padding-top: 8px; }
.v2-label { font-size: 12px; font-weight: 600; color: var(--color-text-secondary); }

.v2-chips { display: flex; flex-wrap: wrap; gap: 6px; }
.v2-chip {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 11px;
  padding: 3px 8px;
  border-radius: 999px;
  border: 1px solid var(--color-border);
  color: var(--color-text-secondary);
}
.v2-chip.granted { color: var(--color-text); border-color: var(--color-accent); }
.v2-chip.sensitive { border-style: dashed; }
.v2-chip-tag { font-size: 10px; opacity: 0.75; }

.v2-field { display: flex; align-items: center; gap: 8px; font-size: 12px; }
.v2-field-label { min-width: 120px; color: var(--color-text-secondary); }
.v2-field-switch { flex-wrap: wrap; }
.v2-field-switch input[type="checkbox"] { accent-color: var(--color-primary); }
.v2-field-hint { flex-basis: 100%; padding-left: 128px; font-size: 11px; color: var(--color-text-tertiary); }
.v2-field input[type="text"], .v2-field input[type="number"], .v2-field select {
  flex: 1;
  font-size: 12px;
  padding: 5px 8px;
  border-radius: 8px;
  border: 1px solid var(--color-border);
  background: transparent;
  color: var(--color-text);
}

.v2-logs {
  max-height: 180px;
  overflow: auto;
  font-size: 11px;
  line-height: 1.6;
  background: var(--color-bg-hover);
  border-radius: 8px;
  padding: 8px;
  margin: 0;
  white-space: pre-wrap;
  word-break: break-all;
  color: var(--color-text-secondary);
}

.v2-check { display: flex; gap: 8px; font-size: 12px; align-items: baseline; }
.v2-check-dot { color: var(--color-danger, #d9534f); }
.v2-check.ok .v2-check-dot { color: var(--color-success, #3f9b52); }
.v2-check-name { min-width: 84px; color: var(--color-text); }
.v2-check-detail { color: var(--color-text-secondary); word-break: break-all; }

.v2-gateway { font-size: 11px; color: var(--color-text-secondary); }

/* 开关：关闭态也要有明确轮廓，所以用三级文字色做描边并填一层中灰轨道，
   白钮才立得住；color-mix 不支持时回落到上面那行实色。 */
.v2-switch {
  width: 40px; height: 22px; border-radius: 999px; position: relative;
  flex-shrink: 0;
  padding: 0;
  cursor: pointer;
  border: 1px solid var(--color-text-tertiary);
  background: var(--color-bg-hover);
  border: 1px solid color-mix(in srgb, var(--color-text-tertiary) 45%, transparent);
  background: color-mix(in srgb, var(--color-text-tertiary) 24%, var(--color-bg-card));
  box-shadow: inset 0 1px 2px rgba(35, 33, 30, 0.04);
  transition: background var(--transition, 0.15s), border-color var(--transition, 0.15s);
}
.v2-switch:hover:not(:disabled) {
  border-color: color-mix(in srgb, var(--color-text-tertiary) 62%, transparent);
  background: color-mix(in srgb, var(--color-text-tertiary) 34%, var(--color-bg-card));
}
.v2-switch:focus-visible { outline: 2px solid var(--color-accent); outline-offset: 2px; }
.v2-switch:disabled { opacity: 0.5; cursor: not-allowed; }

/* 开启态也降一档：主题色混入卡片底色，保留主色识别但不再抢眼；
   描边去掉原来那层加深的黑，内阴影也放轻，和淡一档的关闭态分量一致。 */
.v2-switch.on {
  background: var(--color-accent);
  background: color-mix(in srgb, var(--color-accent) 78%, var(--color-bg-card));
  border-color: color-mix(in srgb, var(--color-accent) 55%, transparent);
  box-shadow: inset 0 1px 2px rgba(0, 0, 0, 0.06);
}
.v2-switch.on:hover:not(:disabled) {
  background: color-mix(in srgb, var(--color-accent) 88%, var(--color-bg-card));
}

.v2-switch-knob {
  box-sizing: border-box;
  position: absolute; top: 2px; left: 2px; width: 16px; height: 16px;
  border-radius: 50%; background: #fff;
  /* 轨道调淡后，给钮一圈极浅的边，保证在任何底色上都能看出边界 */
  border: 1px solid rgba(35, 33, 30, 0.12);
  box-shadow: 0 1px 3px rgba(35, 33, 30, 0.32), 0 0 0 0.5px rgba(35, 33, 30, 0.08);
  transition: transform var(--transition, 0.15s);
}
.v2-switch.on .v2-switch-knob { transform: translateX(18px); }
</style>
