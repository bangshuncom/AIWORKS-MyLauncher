#!/usr/bin/env node
/**
 * 生成插件页用的内联图标表：plugins-src/_shared/lucide-paths.json + lucide-icons.js
 *
 * 插件窗口是网关直接吐静态文件，跑不到宿主打包好的 AppIcon，所以插件页要自己
 * 有一份图标表。图标源用宿主已安装的 @lucide/vue，保证插件页和宿主的图标一致。
 *
 *   node scripts/gen-plugin-icons.mjs                     看现有图标
 *   node scripts/gen-plugin-icons.mjs Sunrise CloudRain   追加图标（Pascal 或 kebab 都认）
 *   node scripts/gen-plugin-icons.mjs --force             重新生成全部（含 js 运行时）
 *
 * 新图标追加在末尾，不改动已有键，避免产生无意义的 diff。
 */

import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const SHARED = path.join(ROOT, "plugins-src", "_shared");
const PATHS_FILE = path.join(SHARED, "lucide-paths.json");
const ICONS_FILE = path.join(SHARED, "lucide-icons.js");
const LUCIDE_DIR = path.join(ROOT, "MyLauncher-src", "node_modules", "@lucide", "vue", "dist", "esm", "icons");

const RUNTIME = `/* Lucide 图标（ISC）内联渲染，供插件 HTML 离线使用。由 lucide-paths.json 生成。 */
(function (global) {
  var PATHS = __PATHS__;
  function esc(s){return String(s).replace(/&/g,"&amp;").replace(/"/g,"&quot;").replace(/</g,"&lt;")}
  global.lucideIcon = function (name, size, cls) {
    size = size || 16; cls = cls || "";
    var node = PATHS[name] || PATHS.CircleHelp || [];
    var svg = '<svg xmlns="http://www.w3.org/2000/svg" width="' + size + '" height="' + size + '" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" class="lucide ' + esc(cls) + '">';
    node.forEach(function (n) { var t = n[0], a = n[1]; var attrs = ''; for (var k in a) attrs += ' ' + k + '="' + esc(a[k]) + '"'; svg += '<' + t + attrs + '/>'; });
    return svg+"</svg>";
  };
})(window);
`;

/** PascalCase / camelCase / 空格分隔 → lucide 的 kebab-case 文件名 */
function toKebab(name) {
  return name
    .replace(/([a-z0-9])([A-Z])/g, "$1-$2")
    .replace(/[\s_]+/g, "-")
    .toLowerCase();
}

/** lucide 改过名的图标：键沿用宿主注册表里的旧名，文件取新名 */
const RENAMED = { "circle-help": "circle-question-mark" };

/** 从 `node: [ ... ]` 里取出图标节点数组，并去掉只给 Vue diff 用的 key */
function readIconNode(kebab) {
  const file = path.join(LUCIDE_DIR, (RENAMED[kebab] || kebab) + ".mjs");
  if (!fs.existsSync(file)) throw new Error("没有这个图标：" + kebab + "（" + file + "）");
  const source = fs.readFileSync(file, "utf8");
  const start = source.indexOf("node: [");
  if (start < 0) throw new Error("图标文件格式不认识：" + file);
  const from = source.indexOf("[", start);
  let depth = 0;
  let end = -1;
  for (let i = from; i < source.length; i += 1) {
    if (source[i] === "[") depth += 1;
    else if (source[i] === "]") {
      depth -= 1;
      if (depth === 0) { end = i + 1; break; }
    }
  }
  if (end < 0) throw new Error("图标节点括号不闭合：" + file);
  // 来自本地依赖的受信内容，直接求值即可，省掉写一套 JSON5 解析
  const node = new Function("return " + source.slice(from, end))();
  return node.map(([tag, attrs]) => {
    const clean = {};
    for (const [key, value] of Object.entries(attrs || {})) {
      if (key !== "key") clean[key] = String(value);
    }
    return [tag, clean];
  });
}

function writeOutputs(paths) {
  fs.mkdirSync(SHARED, { recursive: true });
  fs.writeFileSync(PATHS_FILE, JSON.stringify(paths), "utf8");
  const body = RUNTIME.replace("__PATHS__", JSON.stringify(paths));
  fs.writeFileSync(ICONS_FILE, body, "utf8");
}

function main() {
  const args = process.argv.slice(2);
  const force = args.includes("--force");
  const names = args.filter(a => !a.startsWith("--"));

  const paths = fs.existsSync(PATHS_FILE)
    ? JSON.parse(fs.readFileSync(PATHS_FILE, "utf8"))
    : {};

  if (!names.length || force) {
    console.log("现有图标 " + Object.keys(paths).length + " 个：" + Object.keys(paths).join(", "));
    if (force) {
      writeOutputs(paths);
      console.log("已重新生成 " + path.relative(ROOT, ICONS_FILE));
    }
    return;
  }

  let added = 0;
  for (const name of names) {
    const pascal = name.replace(/(^|-)([a-z])/g, (_, __, c) => c.toUpperCase());
    const key = pascal;
    if (paths[key]) {
      console.log("跳过 " + key + "（已在表内）");
      continue;
    }
    paths[key] = readIconNode(toKebab(name));
    added += 1;
    console.log("加入 " + key);
  }

  if (!added) return;
  writeOutputs(paths);
  console.log("共 " + Object.keys(paths).length + " 个图标，已写入 " + path.relative(ROOT, SHARED));
}

main();
