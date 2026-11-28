/**
 * 发布到 GitHub Releases（复用 CNB 那套打包产物，两端内容一致）。
 *
 * 用法：
 *   node scripts\release\github.mjs                 用当前版本和现成 exe
 *   node scripts\release\github.mjs 26.11.28        指定版本
 *   node scripts\release\github.mjs 26.11.28 --notes "更新说明"
 *
 * 流程：打包 → 创建 Release → 上传附件。不重新编译（要编译先走 dev.bat [B]）。
 */
import fs from 'node:fs'
import path from 'node:path'
import { Readable } from 'node:stream'
import { githubToken } from './git.mjs'
import { resolveVersion } from './version.mjs'
import { buildPackages } from './pack.mjs'

const ROOT = process.cwd()
const OWNER = 'bangshuncom'
const REPO = 'AIWORKS-MyLauncher' // 仓库已从 AIWOKRS 改名为 AIWORKS
const API = `https://api.github.com/repos/${OWNER}/${REPO}`

async function api(url, token, { method = 'GET', body, headers = {} } = {}) {
  const res = await fetch(url, {
    method,
    headers: {
      Authorization: `token ${token}`,
      Accept: 'application/vnd.github.v3+json',
      ...headers,
    },
    body,
  })
  let data
  try {
    data = await res.json()
  } catch {
    data = {}
  }
  if (!res.ok) {
    const err = new Error(`GitHub API ${res.status}：${data.message || JSON.stringify(data)}`)
    err.status = res.status
    err.codes = (data.errors || []).map((e) => e.code)
    throw err
  }
  return data
}

async function createRelease(token, v, notes) {
  const body = JSON.stringify({
    tag_name: v.tag,
    name: `MyLauncher ${v.plain}`,
    body: notes || '便携版见附件，校验值见 SHA256SUMS.txt。源码：https://cnb.cool/bangshun/MyLauncher',
    draft: false,
    prerelease: false,
  })
  try {
    const release = await api(`${API}/releases`, token, {
      method: 'POST',
      body,
      headers: { 'Content-Type': 'application/json' },
    })
    console.log('  [OK] Release 已创建：' + release.html_url)
    return release
  } catch (e) {
    // 已存在则复用，继续上传附件（用户可能重跑）
    if (!e.codes?.includes('already_exists')) throw e
    const existing = await api(`${API}/releases/tags/${v.tag}`, token)
    console.log('  [i] Release 已存在，复用：' + existing.html_url)
    return existing
  }
}

/** 重跑发布时先删掉同名附件，避免 GitHub 返回 422 already_exists。 */
async function dropOldAssets(token, release) {
  const old = await api(`${API}/releases/${release.id}/assets`, token)
  for (const a of old) {
    await api(`${API}/releases/assets/${a.id}`, token, { method: 'DELETE' })
    console.log('  [-] 已移除旧附件 ' + a.name)
  }
}

async function uploadAssets(token, release, files) {
  await dropOldAssets(token, release)
  const base = release.upload_url.replace(/\{.*$/, '')
  for (const file of files) {
    const name = path.basename(file)
    process.stdout.write(`  [↑] ${name} … `)
    const res = await fetch(`${base}?name=${encodeURIComponent(name)}`, {
      method: 'POST',
      headers: {
        Authorization: `token ${token}`,
        Accept: 'application/vnd.github.v3+json',
        'Content-Type': 'application/octet-stream',
        'Content-Length': String(fs.statSync(file).size),
      },
      body: Readable.toWeb(fs.createReadStream(file)),
      duplex: 'half',
    })
    if (!res.ok) throw new Error(`上传 ${name} 失败：HTTP ${res.status} ${await res.text()}`)
    console.log('完成')
  }
}

function parseArgs(argv) {
  let version = ''
  let notes = ''
  for (let i = 0; i < argv.length; i++) {
    if (argv[i] === '--notes') notes = argv[++i] || ''
    else if (!argv[i].startsWith('--')) version = argv[i]
  }
  return { version, notes }
}

async function main() {
  const { version: arg, notes } = parseArgs(process.argv.slice(2))
  const v = resolveVersion(arg, ROOT)
  console.log(`\n=== GitHub 发布 ${v.tag} ===`)
  console.log('仓库  ' + OWNER + '/' + REPO)

  console.log('\n[1/3] 打包 …')
  const packed = await buildPackages({
    root: ROOT,
    tag: v.tag,
    outDir: path.join(ROOT, 'Release', v.tag),
  })

  console.log('\n[2/3] 创建 Release …')
  const token = githubToken()
  const release = await createRelease(token, v, notes)

  console.log('\n[3/3] 上传附件 …')
  await uploadAssets(token, release, packed.files)

  console.log('\n=== 完成 ===')
  console.log('发行版：' + release.html_url)
  console.log('本地包：' + path.join(ROOT, 'Release', v.tag))
}

main().catch((e) => {
  console.error('\n[x] ' + e.message)
  process.exit(1)
})
