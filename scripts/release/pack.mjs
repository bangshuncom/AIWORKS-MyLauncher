/**
 * 发布包打包：便携版 exe + 插件，打成单个 zip 并生成校验值。
 *
 * 复用现有构建产物（dev.bat 的 [B] 已部署好），不在这里重新编译。
 * staging 用硬链接搭，再交给 Windows 自带 bsdtar 打 zip，避免复制大文件。
 */
import fs from 'node:fs'
import path from 'node:path'
import crypto from 'node:crypto'
import { execFileSync } from 'node:child_process'

// 插件目录里这些是本机运行时产物，不能进包
const SKIP = new Set(['.venv', '__pycache__', '.pytest_cache', 'node_modules'])

const README = `MyLauncher 便携版
=================

解压到任意目录，双击 MyLauncher.exe 即可运行。

- 插件在 plugins\\ 目录，每个子目录是一个自包含插件。
- 配置、图标、数据首次启动时自动释放到 data\\ 和 assets\\。
- 依赖 WebView2 运行时；Windows 11 与较新的 Windows 10 自带。

校验值见 SHA256SUMS.txt。
源码：https://cnb.cool/bangshun/MyLauncher
许可：MIT（见 LICENSE）
`

function tarBin() {
  if (process.platform !== 'win32') return 'tar'
  const sys = process.env.SystemRoot || 'C:\\Windows'
  const p = path.join(sys, 'System32', 'tar.exe')
  return fs.existsSync(p) ? p : 'tar'
}

function copyTree(src, dst, skip) {
  if (fs.statSync(src).isDirectory()) {
    fs.mkdirSync(dst, { recursive: true })
    for (const name of fs.readdirSync(src)) {
      if (skip.has(name)) continue
      copyTree(path.join(src, name), path.join(dst, name), skip)
    }
    return
  }
  try {
    fs.linkSync(src, dst)
  } catch {
    fs.copyFileSync(src, dst)
  }
}

function zipStage(stageDir, zipPath) {
  const entries = fs.readdirSync(stageDir)
  if (!entries.length) throw new Error('打包目录为空：' + stageDir)
  if (fs.existsSync(zipPath)) fs.rmSync(zipPath, { force: true })
  try {
    execFileSync(tarBin(), ['-a', '-cf', zipPath, '-C', stageDir, ...entries], {
      stdio: ['ignore', 'inherit', 'inherit'],
    })
  } catch (e) {
    throw new Error(`打包失败（${path.basename(zipPath)}）：${e.message}`)
  }
  if (!fs.existsSync(zipPath)) throw new Error('打包失败：' + zipPath)
  return { file: zipPath, size: fs.statSync(zipPath).size }
}

function sha256(file) {
  return new Promise((resolve, reject) => {
    const h = crypto.createHash('sha256')
    fs.createReadStream(file)
      .on('data', (c) => h.update(c))
      .on('end', () => resolve(h.digest('hex')))
      .on('error', reject)
  })
}

/** 把刚编译好的 exe 和插件部署到便携版目录，供 --build 使用。 */
export function deployBuild(root, log = console.log) {
  const built = path.join(root, 'MyLauncher-src', 'src-tauri', 'target', 'release', 'MyLauncher.exe')
  if (!fs.existsSync(built)) throw new Error('找不到构建产物：' + built)
  const portable = path.join(root, 'MyLauncherPortable')
  const exe = path.join(portable, 'MyLauncher.exe')
  fs.copyFileSync(built, exe)
  log('  [OK] exe 已部署到 MyLauncherPortable')
  const plugins = path.join(root, 'plugins')
  if (fs.existsSync(plugins)) {
    copyTree(plugins, path.join(portable, 'plugins'), SKIP)
    log('  [OK] 插件已部署')
  }
}

/** @returns {Promise<{files:string[], sums:string, zipBytes:number}>} */
export async function buildPackages({ root, tag, outDir, log = console.log }) {
  const portable = path.join(root, 'MyLauncherPortable')
  const exe = path.join(portable, 'MyLauncher.exe')
  if (!fs.existsSync(exe)) throw new Error('找不到便携版 exe：' + exe + '\n请先构建（菜单 [B]）')

  const base = 'MyLauncher-' + tag
  const stage = path.join(outDir, '.stage', 'portable')
  fs.mkdirSync(stage, { recursive: true })
  // 重跑发版时清掉上一轮内容，避免混进包里
  for (const name of fs.readdirSync(stage)) {
    fs.rmSync(path.join(stage, name), { recursive: true, force: true })
  }

  log('  打包便携版 …')
  fs.copyFileSync(exe, path.join(stage, 'MyLauncher.exe'))
  copyTree(path.join(portable, 'plugins'), path.join(stage, 'plugins'), SKIP)
  fs.writeFileSync(path.join(stage, 'README.txt'), '\ufeff' + README, 'utf8')
  const legal = path.join(root, 'LICENSE')
  if (fs.existsSync(legal)) fs.copyFileSync(legal, path.join(stage, 'LICENSE'))

  const zip = zipStage(stage, path.join(outDir, base + '-Portable.zip'))

  const sums = path.join(outDir, 'SHA256SUMS.txt')
  const hash = await sha256(zip.file)
  fs.writeFileSync(sums, hash + '  ' + path.basename(zip.file) + '\n', 'utf8')
  log(`    ${path.basename(zip.file)}  ${(zip.size / 1048576).toFixed(2)} MB`)

  return { files: [zip.file, sums], sums, zipBytes: zip.size }
}
