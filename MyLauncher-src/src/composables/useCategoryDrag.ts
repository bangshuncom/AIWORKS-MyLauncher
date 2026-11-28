// ════════════════════════════════════════════
// 分类拖拽（指针事件实现，卡片与树行共用）
//
// 为什么不用 HTML5 DnD：WebView2 里 draggable 会被行内图标、文本选择干扰，
// dragstart/dragover 的时序也不可靠。这里继续用 mousedown/mousemove/mouseup：
//   ① 移动超过 5px 才算拖拽，避免单击抖动
//   ② 幽灵卡片跟随光标，多选时显示数量
//   ③ 落点语义由 DOM 上的 data-* 决定，与具体布局解耦：
//        [data-cat-id]    三级及更深的树行 —— 上/下 25% 排序，中部成为子分类
//        [data-card-head] 卡片头 —— 左半插到前面，右半插到后面
//        [data-card-body] 卡片内容区 —— 追加为该卡片的子分类
//        [data-drop-end]  列表末尾投放区 —— 移回一级分类末尾
//      卡片头必须排在卡片体之前判断：二级卡片整体嵌在一级卡片的体里，
//      否则点在二级卡片头上会被误判成"丢进一级卡片"。
//   ④ 目标为自身或拖动项的子孙时标红，不给"能放下"的错觉
//   ⑤ 贴近滚动容器边缘自动滚动
// ════════════════════════════════════════════

import { computed, ref, type Ref } from 'vue'
import { collectCategoryAndDescendants } from '@/store'

export type DropMode = 'child' | 'before' | 'after'

export interface DropTarget {
  id: string
  mode: DropMode
}

/** 虚拟落点：一级分类列表末尾 */
export const DROP_END = '__end__'

/** 拖拽幽灵卡片的内容描述 */
export interface DragGhost {
  multi: boolean
  count: number
  name: string
  emoji?: string
  img?: string
}

interface DragOptions {
  /** 滚动容器（自动滚动用） */
  bodyRef: Ref<HTMLElement | null>
  /** 拖拽集合：多选时整组拖动，否则只拖当前项 */
  resolveSet: (catId: string) => Set<string>
  /** 幽灵卡片内容 */
  describe: (id: string) => { name: string; emoji?: string; img?: string } | null
  /** 松手且落点有效时执行 */
  onDrop: (ids: string[], target: DropTarget) => Promise<void> | void
}

/** 拖动阈值：低于此位移视为点击 */
const MOVE_THRESHOLD = 5
/** 自动滚动触发边距 */
const SCROLL_EDGE = 44

export function useCategoryDrag(opts: DragOptions) {
  /** 本次拖拽的分类集合 */
  const dragIds = ref<Set<string>>(new Set())
  const dropTarget = ref<DropTarget | null>(null)
  const invalidTargetId = ref<string | null>(null)
  /** 已越过拖动阈值（用于显示"移到末尾"投放区） */
  const active = ref(false)
  const ghostVisible = ref(false)
  const ghostRef = ref<HTMLElement | null>(null)

  let startX = 0
  let startY = 0
  let lastX = 0
  let lastY = 0
  let moved = false
  /** 刚拖完的一次 click 要吞掉，避免拖动后被当成点击选中/编辑 */
  let justDragged = false

  const ghost = computed<DragGhost>(() => {
    const ids = Array.from(dragIds.value)
    if (ids.length === 1) {
      const info = opts.describe(ids[0])
      return { multi: false, count: 1, name: info?.name ?? '', emoji: info?.emoji, img: info?.img }
    }
    return { multi: true, count: ids.length, name: '' }
  })

  function startDrag(e: MouseEvent, catId: string) {
    if (e.button !== 0) return
    const el = e.target as HTMLElement
    // 按钮/输入控件上按下不启动拖拽，避免和点击操作打架
    if (el.closest('button, input, select, textarea, a')) return

    moved = false
    justDragged = false
    startX = e.clientX
    startY = e.clientY
    dragIds.value = opts.resolveSet(catId)
    document.addEventListener('mousemove', onMove)
    document.addEventListener('mouseup', onEnd)
  }

  /** 无效落点：自身或任一拖动项的子孙 */
  function isInvalidTarget(targetId: string): boolean {
    for (const id of dragIds.value) {
      if (id === targetId) return true
      if (collectCategoryAndDescendants(id).has(targetId)) return true
    }
    return false
  }

  function autoScroll(clientY: number) {
    const el = opts.bodyRef.value
    if (!el) return
    const rect = el.getBoundingClientRect()
    if (clientY < rect.top + SCROLL_EDGE) {
      el.scrollTop -= Math.max(3, (rect.top + SCROLL_EDGE - clientY) / 4)
    } else if (clientY > rect.bottom - SCROLL_EDGE) {
      el.scrollTop += Math.max(3, (clientY - (rect.bottom - SCROLL_EDGE)) / 4)
    }
  }

  /** 单点命中：从具体元素反推落点与模式 */
  function probe(clientX: number, clientY: number): DropTarget | null {
    const el = document.elementFromPoint(clientX, clientY) as HTMLElement | null
    if (!el) return null

    // 1) 三级及更深的树行：按纵向位置排序或成为子分类
    const row = el.closest('[data-cat-id]') as HTMLElement | null
    if (row?.dataset.catId) {
      const rect = row.getBoundingClientRect()
      const ratio = (clientY - rect.top) / Math.max(1, rect.height)
      const mode: DropMode = ratio < 0.25 ? 'before' : ratio > 0.75 ? 'after' : 'child'
      return { id: row.dataset.catId, mode }
    }

    // 2) 卡片头：左半插前面，右半插后面（一级、二级卡片同一套语义）
    const head = el.closest('[data-card-head]') as HTMLElement | null
    if (head?.dataset.cardHead) {
      const rect = head.getBoundingClientRect()
      return { id: head.dataset.cardHead, mode: clientX < rect.left + rect.width / 2 ? 'before' : 'after' }
    }

    // 3) 卡片内容区：追加为该卡片的子分类（取最近的一层，即最内层卡片）
    const body = el.closest('[data-card-body]') as HTMLElement | null
    if (body?.dataset.cardBody) {
      return { id: body.dataset.cardBody, mode: 'child' }
    }

    // 4) 末尾投放区：移回一级分类末尾
    if (el.closest('[data-drop-end]')) {
      return { id: DROP_END, mode: 'after' }
    }
    return null
  }

  function onMove(e: MouseEvent) {
    if (!dragIds.value.size) return
    const dx = e.clientX - startX
    const dy = e.clientY - startY
    lastX = e.clientX
    lastY = e.clientY
    if (!moved && Math.abs(dx) + Math.abs(dy) < MOVE_THRESHOLD) return

    if (!moved) {
      moved = true
      active.value = true
      ghostVisible.value = true
      document.body.classList.add('cat-dragging')
    }

    // 直接写 transform，避免每帧触发响应式更新
    if (ghostRef.value) {
      ghostRef.value.style.transform = `translate(${e.clientX + 12}px, ${e.clientY + 8}px)`
    }

    autoScroll(e.clientY)

    // 行间缝隙命中不到元素时，向上微移 6px 再测，归入上一行的 after
    const target = probe(e.clientX, e.clientY) ?? probe(e.clientX, e.clientY - 6)
    if (!target) {
      dropTarget.value = null
      invalidTargetId.value = null
      return
    }
    if (target.id !== DROP_END && isInvalidTarget(target.id)) {
      dropTarget.value = null
      invalidTargetId.value = target.id
      return
    }
    invalidTargetId.value = null
    dropTarget.value = target
  }

  async function onEnd() {
    detach()
    ghostVisible.value = false
    active.value = false

    const ids = Array.from(dragIds.value)
    const target = dropTarget.value
    const didMove = moved

    dragIds.value = new Set()
    dropTarget.value = null
    invalidTargetId.value = null

    if (!didMove || !target || !ids.length) return
    justDragged = true
    await opts.onDrop(ids, target)
  }

  function detach() {
    document.removeEventListener('mousemove', onMove)
    document.removeEventListener('mouseup', onEnd)
    document.body.classList.remove('cat-dragging')
  }

  /** 组件卸载时清理全局监听 */
  function cleanup() {
    detach()
    active.value = false
    ghostVisible.value = false
    dragIds.value = new Set()
  }

  /**
   * 判断这一次 click 是否为「拖拽结束后的余波」。
   * 只吞掉落在松手位置附近（8px 内）的那一次，避免误吞之后真正的点击。
   */
  function consumeJustDragged(e?: MouseEvent): boolean {
    if (!justDragged) return false
    justDragged = false
    if (!e) return true
    return Math.abs(e.clientX - lastX) + Math.abs(e.clientY - lastY) <= 8
  }

  return {
    dragIds,
    dropTarget,
    invalidTargetId,
    active,
    ghostVisible,
    ghostRef,
    ghost,
    startDrag,
    cleanup,
    consumeJustDragged,
  }
}
