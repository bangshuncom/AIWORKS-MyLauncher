/**
 * 版本号读取。
 *
 * MyLauncher 用日期版本（26.11.28），由 MyLauncher-src/scripts/set-version.mjs
 * 在每次 tauri 构建时自动写入 tauri.conf.json。发版脚本不自己改版本，
 * 只读取它生成的值作为 tag —— 保证 tag 和 exe 里的版本一致。
 */
import fs from 'node:fs'
import path from 'node:path'

const CONF = 'MyLauncher-src/src-tauri/tauri.conf.json'

export function readVersion(root) {
  const conf = JSON.parse(fs.readFileSync(path.join(root, CONF), 'utf8'))
  return String(conf.version || '').replace(/^v/i, '')
}

/**
 * @param {string} arg 命令行传入的版本（可空，空则读 tauri.conf.json）
 * @returns {{tag:string, plain:string, builtVersion:string}}
 */
export function resolveVersion(arg, root, log = console.log) {
  const builtVersion = readVersion(root)
  const raw = (arg || builtVersion || '').trim().replace(/^v/i, '')
  if (!/^\d+\.\d+\.\d+$/.test(raw)) {
    throw new Error(`版本号不合法：「${arg}」，要形如 26.11.28（不带 v）`)
  }
  if (raw !== builtVersion) {
    log(`  [!] 指定版本 ${raw} 与 exe 内版本 ${builtVersion} 不一致，请确认 exe 已重新构建`)
  }
  return { tag: 'v' + raw, plain: raw, builtVersion }
}
