<script setup lang="ts">
import AppIcon from '@/components/AppIcon.vue'
/**
 * 插件页 · Python 环境卡片。
 *
 * 检测本机 Python（版本 / 路径 / PATH / pip 源 CDN 加速），
 * 并可指定插件使用的解释器路径（空 = 系统 python）。
 * 不做下载安装：只检测与切换已有的解释器。
 */
import { ref, onMounted } from 'vue'
import {
  plugin_v2_pyenv_info, plugin_v2_pyenv_set_path, pick_file,
} from '@/api'
import { useI18n } from '@/composables/useI18n'
import type { PyEnvInfo } from '@/types'
import '@/components/settings/pyenv.css'

const { t } = useI18n()

const info = ref<PyEnvInfo | null>(null)
const draftPath = ref('')
const busy = ref(false)
const error = ref('')

async function load() {
  try {
    info.value = await plugin_v2_pyenv_info()
    draftPath.value = info.value.custom_path
  } catch (e) {
    error.value = String(e)
  }
}

/** 选一个 python.exe（Windows 下过滤 exe，其它平台不过滤） */
async function choosePath() {
  const filters = navigator.userAgent.includes('Windows')
    ? [{ name: t('settings.pyenvExeFilter'), extensions: ['exe'] }]
    : undefined
  const picked = await pick_file(filters).catch(() => null)
  if (picked) draftPath.value = picked
}

/** 保存路径：空 = 恢复系统 python */
async function savePath() {
  busy.value = true
  error.value = ''
  try {
    info.value = await plugin_v2_pyenv_set_path(draftPath.value.trim())
    draftPath.value = info.value.custom_path
  } catch (e) {
    error.value = String(e)
  } finally {
    busy.value = false
  }
}

/** 一键恢复系统 python */
async function useSystem() {
  draftPath.value = ''
  await savePath()
}

function sourceLabel(src: string): string {
  if (src === 'env') return t('settings.pyenvSourceEnv')
  if (src === 'pip.ini') return t('settings.pyenvSourceIni')
  return t('settings.pyenvSourceNone')
}

onMounted(load)
</script>

<template>
  <div class="pyenv">
    <div class="pyenv-head">
      <span
        class="pyenv-dot"
        :class="info?.found ? 'ok' : 'bad'"
        :title="info?.found ? t('settings.pyenvFound') : t('settings.pyenvNotFound')"
      ></span>
      <span class="pyenv-title"><AppIcon name="Braces" :size="15" /> {{ t('settings.pyenvTitle') }}</span>
      <div class="pyenv-head-actions">
        <button class="v2-btn" type="button" :disabled="busy" @click="load"><AppIcon name="RefreshCw" :size="13" /> {{ t('settings.v2Refresh') }}</button>
      </div>
    </div>

    <div v-if="info" class="pyenv-grid">
      <div class="pyenv-item">
        <span class="pyenv-key">{{ t('settings.pyenvStatus') }}:</span>
        <span class="pyenv-val" :class="info.found ? 'good' : 'warn'">
          {{ info.found ? t('settings.pyenvFound') : t('settings.pyenvNotFound') }}
        </span>
      </div>
      <div class="pyenv-item">
        <span class="pyenv-key">{{ t('settings.pyenvVersion') }}:</span>
        <span class="pyenv-val">{{ info.version || '—' }}</span>
      </div>
      <div class="pyenv-item">
        <span class="pyenv-key">{{ t('settings.pyenvPath') }}:</span>
        <span class="pyenv-val pyenv-path">{{ info.exe_path || '—' }}</span>
      </div>
      <div class="pyenv-item">
        <span class="pyenv-key">{{ t('settings.pyenvFrom') }}:</span>
        <span class="pyenv-val">
          {{ info.in_path ? t('settings.pyenvFromSystem') : (info.custom_path ? t('settings.pyenvFromCustom') : '—') }}
        </span>
      </div>
      <div class="pyenv-item">
        <span class="pyenv-key">{{ t('settings.pyenvPipSource') }}:</span>
        <span class="pyenv-val" :class="info.pip_accelerated ? 'good' : ''">
          {{ info.pip_index_url || t('settings.pyenvPipDefault') }}
          <template v-if="info.pip_accelerated"> · {{ t('settings.pyenvAccelerated') }}</template>
        </span>
      </div>
      <div class="pyenv-item">
        <span class="pyenv-key">{{ t('settings.pyenvSource') }}:</span>
        <span class="pyenv-val">{{ sourceLabel(info.pip_source) }}</span>
      </div>
    </div>

    <div v-if="info?.warning" class="pyenv-warning"><AppIcon name="TriangleAlert" :size="13" /> {{ info.warning }}</div>
    <div v-if="error" class="pyenv-warning"><AppIcon name="X" :size="13" /> {{ error }}</div>

    <div class="pyenv-edit">
      <div class="pyenv-label">{{ t('settings.pyenvCustomPath') }}</div>
      <div class="pyenv-edit-row">
        <input
          type="text"
          v-model="draftPath"
          :placeholder="t('settings.pyenvCustomPlaceholder')"
          spellcheck="false"
          @keyup.enter="savePath"
        />
        <button class="v2-btn" type="button" :disabled="busy" @click="choosePath">{{ t('common.pickFile') }}</button>
        <button class="v2-btn primary" type="button" :disabled="busy" @click="savePath">{{ t('common.save') }}</button>
        <button
          v-if="info?.custom_path"
          class="v2-btn"
          type="button"
          :disabled="busy"
          @click="useSystem"
        >{{ t('settings.pyenvUseSystem') }}</button>
      </div>
      <div class="pyenv-hint">{{ t('settings.pyenvHint') }}</div>
    </div>
  </div>
</template>
