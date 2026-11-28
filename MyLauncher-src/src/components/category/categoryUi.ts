// ════════════════════════════════════════════
// 分类卡片 / 子分类树的共享交互上下文
//
// 卡片里嵌子树，子树自己再递归；用 provide/inject 传一份交互接口，
// 比逐层 emit 更省代码，也避免递归组件把 props 传得满屏都是。
// ════════════════════════════════════════════

import type { InjectionKey, Ref } from 'vue'
import type { Category, ViewMode } from '@/types'
import type { DropTarget } from '@/composables/useCategoryDrag'

/** 分类编辑弹窗保存时提交的表单数据 */
export interface CategoryFormPayload {
  name: string
  parent_id: string | null
  view_mode: ViewMode
  hidden: boolean
  icon: { type: 'lucide' | 'custom' | 'builtin'; source: string } | null
  /** 把显示模式同步给所有子孙分类（仅编辑已有分类时有效） */
  syncChildren: boolean
}

export interface CategoryUi {
  selectedIds: Ref<Set<string>>
  dragIds: Ref<Set<string>>
  dropTarget: Ref<DropTarget | null>
  invalidTargetId: Ref<string | null>
  /** 已越过拖拽阈值（折叠卡片据此显示投放入口） */
  dragActive: Ref<boolean>
  /** 卡片是否展开（默认全部折叠，展开状态只存在于本次弹窗内） */
  isExpanded: (id: string) => boolean
  toggleExpanded: (id: string) => void
  /** 开始拖拽（按下不移动就是普通点击） */
  startDrag: (e: MouseEvent, id: string) => void
  /** 行/卡片点击：多选切换，Shift 连选 */
  select: (e: MouseEvent, cat: Category) => void
  toggleSelect: (id: string) => void
  /** 打开编辑弹窗 */
  edit: (cat: Category) => void
  addSub: (id: string) => void
  remove: (id: string) => void
}

export const CATEGORY_UI: InjectionKey<CategoryUi> = Symbol('category-ui')
