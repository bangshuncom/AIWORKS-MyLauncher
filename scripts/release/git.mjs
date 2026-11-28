/**
 * Git 与 CNB 凭据公共操作。
 *
 * MyLauncher 的 origin 是 GitHub，CNB 挂在副远程 cnb 上，
 * 所以所有推送都必须显式指定远程，并带上 CNB 自带的凭据 helper。
 * 全局 credential.helper=manager 用的是 Windows 凭据管理器里的旧 token，
 * 直接 push 会 403，不能依赖它。
 */
import { execFileSync } from 'node:child_process'
import os from 'node:os'

const ROOT = process.cwd()

export function git(args, opts = {}) {
  const out = execFileSync('git', args, { encoding: 'utf8', cwd: ROOT, ...opts })
  return typeof out === 'string' ? out.trim() : ''
}

export function tryGit(args) {
  try {
    return git(args, { stdio: ['ignore', 'pipe', 'ignore'] })
  } catch {
    return ''
  }
}

/** CNB CLI 路径：优先环境变量，其次 PATH 查找，最后用裸命令名。 */
export function cnbCli() {
  if (process.env.CNB_CLI) return process.env.CNB_CLI
  if (process.platform !== 'win32') return 'cnb'
  try {
    const out = execFileSync('where', ['cnb.cmd'], { encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'] })
    const first = out.split(/\r?\n/)[0]?.trim()
    if (first) return first
  } catch {
    // PATH 里没有就退回裸命令名，由 shell 解析
  }
  return 'cnb.cmd'
}

/** 带 CNB 凭据 helper 执行 git，避免 Windows 凭据管理器里的旧 token。 */
export function gitCnb(args) {
  // Git 把 credential.helper 值里的反斜杠当转义符，where 返回的 Windows 路径
  // 必须转成正斜杠，否则会被解析成 credential-C:\... 这种不存在的命令。
  const cli = cnbCli().replace(/\\/g, '/')
  // 以 ! 开头才会被当成 shell 命令执行；否则 git 会拼成 credential-<值> 子命令
  const helper = `!"${cli}" git-credential`
  return git(['-c', 'credential.helper=', '-c', `credential.helper=${helper}`, ...args], {
    stdio: 'inherit',
  })
}

/** 从指定远程的 URL 解析出 组织/仓库。 */
export function repoSlug(remote) {
  const url = tryGit(['remote', 'get-url', remote])
  const m = url.match(/[/:]([^/:]+)\/([^/]+?)(?:\.git)?$/)
  if (!m) throw new Error(`解析不出 ${remote} 的仓库路径：${url || '(未配置)'}`)
  return m[1] + '/' + m[2]
}

export function ensureClean() {
  const dirty = git(['status', '--porcelain'])
  if (dirty) throw new Error('工作区有未提交的改动，先提交再发版：\n' + dirty)
}

export function ensureTagFree(tag, remote) {
  if (tryGit(['tag', '-l', tag])) throw new Error(`标签 ${tag} 已存在于本地，换一个版本号`)
  if (tryGit(['ls-remote', '--tags', remote, tag])) {
    throw new Error(`标签 ${tag} 已存在于远程 ${remote}，换一个版本号`)
  }
}

export function pushBranch(remote, branch) {
  gitCnb(['push', remote, `${branch}:${branch}`])
}

export function tagAndPush(tag, notes, remote) {
  const msg = notes || `MyLauncher ${tag}`
  git(['tag', '-a', tag, '-m', msg], { stdio: 'inherit' })
  gitCnb(['push', remote, tag])
}

export function currentBranch() {
  return git(['branch', '--show-current'])
}

export function currentSha() {
  return git(['rev-parse', 'HEAD'])
}

export function homeDir() {
  return process.env.USERPROFILE || process.env.HOME || os.homedir()
}

/** 从 Git Credential Manager 读 GitHub token（GitHub 没有 cnb 那样的 CLI helper）。 */
export function githubToken() {
  const out = execFileSync('git', ['credential', 'fill'], {
    encoding: 'utf8',
    input: 'protocol=https\nhost=github.com\n\n',
    stdio: ['pipe', 'pipe', 'ignore'],
  })
  const token = out.split(/\r?\n/).find((l) => l.startsWith('password='))?.slice(9)
  if (!token) throw new Error('读不到 GitHub 凭据，请先 git push 一次缓存凭据')
  return token
}
