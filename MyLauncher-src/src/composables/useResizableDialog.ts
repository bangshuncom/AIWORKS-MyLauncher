// ════════════════════════════════════════════
// 可调整大小的弹窗
//
// 弹窗在遮罩里居中，所以拖拽只改变宽高、不改变位置（左右/上下同时外扩），
// 这样不用自己维护 left/top，也不会在拖动时和遮罩的 flex 布局打架。
// 尺寸按 storageKey 记忆到 localStorage；双击手柄恢复默认。
// ════════════════════════════════════════════

import { computed, onBeforeUnmount, ref } from 'vue'

type Axis = 'x' | 'y' | 'both'

interface ResizeOptions {
  /** localStorage 键名 */
  storageKey: string
  defaultWidth: number
  defaultHeight: number
  minWidth: number
  minHeight: number
  /** 相对视口的上限（默认 0.94 / 0.92） */
  maxWidthRatio?: number
  maxHeightRatio?: number
}

/** 视口上限：留出遮罩边距，避免弹窗贴边无法再缩 */
function viewportMax(opts: ResizeOptions) {
  return {
    w: Math.floor(window.innerWidth * (opts.maxWidthRatio ?? 0.94)),
    h: Math.floor(window.innerHeight * (opts.maxHeightRatio ?? 0.92)),
  }
}

export function useResizableDialog(opts: ResizeOptions) {
  const width = ref(opts.defaultWidth)
  const height = ref(opts.defaultHeight)
  const resizing = ref(false)

  function clamp() {
    const max = viewportMax(opts)
    width.value = Math.round(Math.min(Math.max(width.value, opts.minWidth), Math.max(opts.minWidth, max.w)))
    height.value = Math.round(Math.min(Math.max(height.value, opts.minHeight), Math.max(opts.minHeight, max.h)))
  }

  /** 读记忆尺寸；坏数据或越界一律回落到默认值 */
  function load() {
    try {
      const raw = localStorage.getItem(opts.storageKey)
      if (!raw) return
      const saved = JSON.parse(raw) as { w?: number; h?: number }
      if (typeof saved.w === 'number' && saved.w > 0) width.value = saved.w
      if (typeof saved.h === 'number' && saved.h > 0) height.value = saved.h
    } catch {
      /* 忽略损坏的记忆值 */
    }
    clamp()
  }

  function save() {
    try {
      localStorage.setItem(opts.storageKey, JSON.stringify({ w: width.value, h: height.value }))
    } catch {
      /* 隐私模式下写不进去，不影响使用 */
    }
  }

  function resetSize() {
    const max = viewportMax(opts)
    width.value = Math.min(opts.defaultWidth, max.w)
    height.value = Math.min(opts.defaultHeight, max.h)
    save()
  }

  let startX = 0
  let startY = 0
  let baseW = 0
  let baseH = 0
  let axis: Axis = 'both'

  function onMove(e: MouseEvent) {
    if (axis !== 'y') width.value = baseW + (e.clientX - startX)
    if (axis !== 'x') height.value = baseH + (e.clientY - startY)
    clamp()
  }

  function onUp() {
    detach()
    resizing.value = false
    save()
  }

  function detach() {
    document.removeEventListener('mousemove', onMove)
    document.removeEventListener('mouseup', onUp)
    document.body.classList.remove('cat-resizing')
  }

  /** 手柄按下：axis 决定只改宽、只改高还是同时改 */
  function startResize(e: MouseEvent, handleAxis: Axis = 'both') {
    if (e.button !== 0) return
    e.preventDefault()
    e.stopPropagation()
    axis = handleAxis
    startX = e.clientX
    startY = e.clientY
    baseW = width.value
    baseH = height.value
    resizing.value = true
    document.body.classList.add('cat-resizing')
    document.addEventListener('mousemove', onMove)
    document.addEventListener('mouseup', onUp)
  }

  const style = computed(() => ({ width: `${width.value}px`, height: `${height.value}px` }))
  /** 缩到很小时收起次要信息（文案、徽章），保证头部不换行 */
  const compact = computed(() => width.value < 860)

  load()
  onBeforeUnmount(detach)

  return { width, height, resizing, style, compact, startResize, resetSize, save }
}
