// ═══════════════════════════════════════════
// 图标柔光底板取色
//
// 按「所属分类」做稳定哈希，映射到 global.css 里的 9 组柔光色板
// （.plate-0 ~ .plate-8）。同一分类下的条目共用一种底色，形成视觉分组，
// 同时把来源五花八门的 favicon 统一收进同一视觉单元里。
//
// 选择分类而非图标主色：canvas 逐图标取色在 1600+ 条目下开销过大，
// 且 favicon 主色不稳定，反而更乱。
// ═══════════════════════════════════════════

/** 参与哈希的最小子集（避免依赖完整 Entry 类型） */
export interface PlateKey {
  category_id?: string
  type?: string
  id?: string
}

/** 返回 0..8 的色板下标（0 为中性灰，留给无分类兜底） */
export function plateIndexOf(entry: PlateKey): number {
  const key = entry.category_id || entry.type || entry.id || ''
  if (!key) return 0
  let h = 5381
  for (let i = 0; i < key.length; i++) {
    // djb2 变体：乘 33 再异或，短 key 也能分散均匀
    h = ((h << 5) + h) ^ key.charCodeAt(i)
    h = h >>> 0
  }
  // 跳过 0：只有完全无 key 时才用中性灰
  return (h % 8) + 1
}

/** 色板类名，直接用于 :class */
export function plateClass(entry: PlateKey): string {
  return `plate-${plateIndexOf(entry)}`
}
