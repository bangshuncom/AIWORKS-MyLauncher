/**
 * 一键发版入口：构建（可选）→ 打包 → 推送 → 传附件 → 打 tag。
 *
 * 用法：
 *   node scripts\release\index.mjs                 用当前 exe 发布
 *   node scripts\release\index.mjs 26.11.28        指定版本
 *   node scripts\release\index.mjs --build         先重新编译再发布
 *   node scripts\release\index.mjs --notes "更新说明"
 *   node scripts\release\index.mjs --dry           只打包，不碰远程
 *
 * tag 推上去后，.cnb.yml 的流水线负责建 Release 并把附件转存过去。
 */
import path from 'node:path'
import { execFileSync } from 'node:child_process'
import {
  git, tryGit, repoSlug, ensureClean, ensureTagFree,
  pushBranch, tagAndPush, currentBranch, currentSha,
} from './git.mjs'
import { resolveVersion } from './version.mjs'
import { buildPackages, deployBuild } from './pack.mjs'
import { uploadAll } from './assets.mjs'

const ROOT = process.cwd()
const REMOTE = 'cnb'

function parseArgs(argv) {
  const flags = { dry: false, build: false, notes: '' }
  const rest = []
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i]
    if (a === '--dry') flags.dry = true
    else if (a === '--build') flags.build = true
    else if (a === '--notes') flags.notes = argv[++i] || ''
    else if (!a.startsWith('--')) rest.push(a)
  }
  return { version: rest[0] || '', flags }
}

function build(root) {
  console.log('\n[3/7] 重新构建 …')
  execFileSync('npm', ['run', 'tauri', 'build'], {
    cwd: path.join(root, 'MyLauncher-src'),
    stdio: 'inherit',
    shell: process.platform === 'win32',
  })
  deployBuild(root)
}

function commitVersionChanges(plain) {
  const targets = [
    'MyLauncher-src/src-tauri/tauri.conf.json',
    'MyLauncher-src/src-tauri/Cargo.lock',
    'MyLauncher-src/package.json',
  ]
  const changed = targets.filter((f) => tryGit(['status', '--porcelain', f]))
  if (!changed.length) return
  git(['add', ...changed], { stdio: 'inherit' })
  git(['commit', '-m', `chore: 版本号同步到 ${plain}`], { stdio: 'inherit' })
  console.log('  已提交版本改动：' + changed.join('、'))
}

async function main() {
  const { version, flags } = parseArgs(process.argv.slice(2))
  const v = resolveVersion(version, ROOT)
  const slug = repoSlug(REMOTE)
  const outDir = path.join(ROOT, 'Release', v.tag)

  console.log(`\n=== MyLauncher 发布 ${v.tag} ===`)
  console.log(`仓库  ${slug}`)
  console.log(`模式  ${flags.dry ? '演练（不推送、不打 tag）' : '正式发布'}`)

  console.log('\n[1/7] 检查 …')
  if (!flags.dry) ensureClean()
  ensureTagFree(v.tag, REMOTE)
  if (flags.build && v.plain !== v.builtVersion) {
    throw new Error('指定版本与当前不一致，--build 会覆盖它；请去掉版本号参数')
  }
  console.log('  工作区干净，标签可用')

  console.log('\n[2/7] 版本：' + v.tag + (flags.build ? '（重新构建）' : '（复用现有 exe）'))
  if (flags.build) build(ROOT)
  else console.log('  跳过构建（用 --build 可重新编译）')

  console.log('\n[4/7] 打包 …')
  const packed = await buildPackages({ root: ROOT, tag: v.tag, outDir })

  if (flags.dry) {
    console.log('\n--- 演练结束，产物在 ' + outDir + ' ---')
    return
  }

  if (flags.build) commitVersionChanges(v.plain)

  console.log('\n[5/7] 推送主分支到 ' + REMOTE + ' …')
  const branch = currentBranch()
  pushBranch(REMOTE, branch)

  const sha = currentSha()
  console.log('\n[6/7] 上传附件到提交 ' + sha.slice(0, 8) + ' …')
  await uploadAll({ slug, sha, files: packed.files })

  console.log('\n[7/7] 打标签并推送 …')
  tagAndPush(v.tag, flags.notes, REMOTE)

  console.log('\n=== 完成 ===')
  console.log('流水线：https://cnb.cool/' + slug + '/-/build')
  console.log('发行版：https://cnb.cool/' + slug + '/-/releases')
  console.log('本地包：' + outDir)
}

main().catch((e) => {
  console.error('\n[x] ' + e.message)
  process.exit(1)
})
