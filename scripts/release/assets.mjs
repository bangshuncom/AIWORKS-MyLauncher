/**
 * CNB commit 附件上传。
 *
 * 为什么绕这一圈：Release 写入需要 repo-release scope，而 cnb CLI 用的
 * cnb_cli 应用只有 repo-code，直接建 Release / 传 Release 附件会 403。
 * 但 repo-code:rw 足够上传 commit 附件，所以先把包挂到 commit 上，
 * 再由 .cnb.yml 的 tag_push 流水线转存到 Release。
 *
 * 三步：取预签名地址 → PUT 文件到对象存储 → POST 回调确认。
 */
import fs from 'node:fs'
import path from 'node:path'
import { Readable } from 'node:stream'
import { execFileSync } from 'node:child_process'
import { cnbCli, homeDir } from './git.mjs'

const IS_WIN = process.platform === 'win32'
const API_ACCEPT = 'application/vnd.cnb.api+json'

/** 复用 cnb CLI 的登录态：确认回调属于高风险操作，必须带用户令牌。 */
export function cliToken() {
  const file = path.join(homeDir(), '.cnb', 'token')
  const json = JSON.parse(fs.readFileSync(file, 'utf8'))
  const host = Object.keys(json.auths || {})[0]
  const token = host ? json.auths[host].access_token : ''
  if (!token) throw new Error('读不到 CNB 登录令牌，先执行一次 cnb login')
  return token
}

/** 从 CLI 的 YAML 输出里取单个字段，值是引号包裹或裸串。 */
function yamlField(text, key) {
  const re = new RegExp('^\\s*' + key + ':\\s*"?([^"\\n]+?)"?\\s*$', 'm')
  const hit = text.match(re)
  return hit ? hit[1] : ''
}

function requestUploadUrl({ slug, sha, name, size, ttl }) {
  const args = [
    'git',
    'post-commit-asset-upload-url',
    '--repo',
    slug,
    '--sha1',
    sha,
    '--asset-name',
    name,
    '--size',
    String(size),
    '--ttl',
    String(ttl),
  ]
  const out = execFileSync(cnbCli(), args, {
    encoding: 'utf8',
    shell: IS_WIN,
    stdio: ['ignore', 'pipe', 'pipe'],
  })
  const uploadUrl = yamlField(out, 'upload_url')
  const verifyUrl = yamlField(out, 'verify_url')
  if (!uploadUrl || !verifyUrl) {
    throw new Error('取上传地址失败，CLI 返回：\n' + out.trim())
  }
  return { uploadUrl, verifyUrl }
}

/** 流式 PUT，避免把几十 MB 的包读进内存。 */
async function putFile(uploadUrl, file, size) {
  const body = Readable.toWeb(fs.createReadStream(file))
  const res = await fetch(uploadUrl, {
    method: 'PUT',
    body,
    duplex: 'half',
    headers: { 'Content-Length': String(size) },
  })
  if (!res.ok) {
    throw new Error(`上传对象存储失败：HTTP ${res.status} ${await res.text()}`)
  }
}

async function confirm(verifyUrl, token) {
  // 必须是 POST：GET 会 404，POST 才真正登记附件
  const res = await fetch(verifyUrl, {
    method: 'POST',
    headers: { Authorization: `Bearer ${token}`, Accept: API_ACCEPT },
  })
  if (!res.ok) {
    throw new Error(`附件确认失败：HTTP ${res.status} ${await res.text()}`)
  }
}

/** 上传单个文件为 commit 附件，返回 { name, size }。 */
export async function uploadCommitAsset({ slug, sha, file, ttl = 30, token }) {
  const name = file.replace(/\\/g, '/').split('/').pop()
  const size = fs.statSync(file).size
  if (size <= 0) throw new Error(`拒绝上传空文件：${name}`)
  const auth = token || cliToken()
  const { uploadUrl, verifyUrl } = requestUploadUrl({ slug, sha, name, size, ttl })
  await putFile(uploadUrl, file, size)
  await confirm(verifyUrl, auth)
  return { name, size }
}

/** 批量上传，逐个报进度；任何一件失败即抛出。 */
export async function uploadAll({ slug, sha, files, ttl = 30, log = console.log }) {
  const done = []
  for (let i = 0; i < files.length; i++) {
    const file = files[i]
    const name = file.replace(/\\/g, '/').split('/').pop()
    log(`  [${i + 1}/${files.length}] ${name} …`)
    const r = await uploadCommitAsset({ slug, sha, file, ttl })
    log(`        ${(r.size / 1048576).toFixed(2)} MB 已上传`)
    done.push(r)
  }
  return done
}
