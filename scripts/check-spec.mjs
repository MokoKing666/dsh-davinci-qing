#!/usr/bin/env node
/**
 * 规范一致性校验（DSH 0.2.x / 0.3.x 严格门禁）。
 *
 * 校验：
 * 1. `cordis.yml` 与 `cordis.patch.yml` 完全一致；
 * 2. `locale/*.json` 与 `locale/*.yml` 键集合一致；
 * 3. `package.json` 与 `docs/index.json` 符合 DSH 规范（prerelease SemVer 兼容 0.2.2-rc.5、0.3.0-rc.5 与 0.4.0-rc.1，排除 0.5.0-rc.1）；
 * 4. `dist/index.js` 注册的全部工具满足 DSH 严格 JSON Schema 子集、`presentCall({})` 安全、`systemPrompt.section` 设 `interpolate: false`；
 * 5. `SKILL.md` frontmatter name 符合 kebab-case 规范。
 */

import { existsSync, readFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const failures = [];

function fail(msg) {
  failures.push(msg);
}

function readPatchConfig(file) {
  const text = readFileSync(join(ROOT, file), 'utf8');
  const idMatch = text.match(/^\s*-\s*id:\s*(.+)$/m);
  const nameMatch = text.match(/^\s*name:\s*['"]?([^'"\n]+)['"]?\s*$/m);
  const configBlock = text.split(/^\s*config:\s*$/m)[1] ?? '';

  const config = {};
  for (const rawLine of configBlock.split(/\r?\n/)) {
    const line = rawLine.trim();
    if (!line || line.startsWith('#')) continue;
    if (/^[a-zA-Z]/.test(line) && line.includes(':')) {
      const index = line.indexOf(':');
      const key = line.slice(0, index).trim();
      let value = line.slice(index + 1).trim().replace(/\s+#.*$/, '');
      if (value === 'true') value = true;
      else if (value === 'false') value = false;
      else if (/^-?\d+$/.test(value)) value = Number(value);
      else if (value === '{}') value = {};
      else if (/^'.*'$/.test(value) || /^".*"$/.test(value)) value = value.slice(1, -1);
      config[key] = value;
    }
  }
  return {
    id: idMatch ? idMatch[1].trim() : null,
    name: nameMatch ? nameMatch[1].trim() : null,
    config,
  };
}

function parseSemver(ver) {
  const m = /^(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.-]+))?$/.exec(String(ver).trim());
  if (!m) return null;
  return {
    major: Number(m[1]),
    minor: Number(m[2]),
    patch: Number(m[3]),
    pre: m[4] ? m[4].split('.').map((p) => (/^\d+$/.test(p) ? Number(p) : p)) : [],
  };
}

function compareSemver(aStr, bStr) {
  const a = parseSemver(aStr);
  const b = parseSemver(bStr);
  if (!a || !b) throw new Error(`Invalid semver comparison: ${aStr} vs ${bStr}`);
  for (const k of ['major', 'minor', 'patch']) {
    if (a[k] !== b[k]) return a[k] < b[k] ? -1 : 1;
  }
  if (a.pre.length === 0 && b.pre.length === 0) return 0;
  if (a.pre.length === 0) return 1;
  if (b.pre.length === 0) return -1;
  const len = Math.max(a.pre.length, b.pre.length);
  for (let i = 0; i < len; i++) {
    if (i >= a.pre.length) return -1;
    if (i >= b.pre.length) return 1;
    const x = a.pre[i];
    const y = b.pre[i];
    if (x === y) continue;
    if (typeof x === 'number' && typeof y === 'number') return x < y ? -1 : 1;
    if (typeof x === 'number') return -1;
    if (typeof y === 'number') return 1;
    return x < y ? -1 : 1;
  }
  return 0;
}

function satisfiesPrereleaseRange(version, range) {
  if (typeof range !== 'string' || range.trim() === '') return false;
  return range.split('||').some((branch) => {
    const tokens = branch.trim().split(/\s+/).filter(Boolean);
    return tokens.length > 0 && tokens.every((tok) => {
      const m = /^(>=|<=|>|<|=)?(.+)$/.exec(tok);
      if (!m || !parseSemver(m[2])) return false;
      const op = m[1] || '=';
      const cmp = compareSemver(version, m[2]);
      if (op === '>=') return cmp >= 0;
      if (op === '<=') return cmp <= 0;
      if (op === '>') return cmp > 0;
      if (op === '<') return cmp < 0;
      return cmp === 0;
    });
  });
}

// --- 1) cordis.yml vs cordis.patch.yml -------------------------------------
const patch = readPatchConfig('cordis.patch.yml');
const manifest = readPatchConfig('cordis.yml');
if (patch.id !== manifest.id) fail(`cordis 清单 id 不一致：patch=${patch.id} / manifest=${manifest.id}`);
if (patch.name !== manifest.name) fail(`cordis 清单 name 不一致：patch=${patch.name} / manifest=${manifest.name}`);
if (patch.name !== 'dsh-davinci-qing') fail(`插件 name 必须是 dsh-davinci-qing，实际 ${patch.name}`);

const patchKeys = Object.keys(patch.config).sort();
const manifestKeys = Object.keys(manifest.config).sort();
if (patchKeys.join(',') !== manifestKeys.join(',')) {
  fail(`cordis 配置项不一致：patch=${patchKeys.join(', ')} / manifest=${manifestKeys.join(', ')}`);
} else {
  for (const key of patchKeys) {
    if (String(patch.config[key]) !== String(manifest.config[key])) {
      fail(`配置项 ${key} 不一致：patch=${patch.config[key]} / manifest=${manifest.config[key]}`);
    }
  }
}

// --- 2) locale json vs yml -------------------------------------------------
const pairs = [
  ['locale/zh.json', 'locale/zh-CN.yml'],
  ['locale/en.json', 'locale/en-US.yml'],
];

function flattenJson(value, prefix = '') {
  const out = {};
  for (const [key, entry] of Object.entries(value)) {
    const path = prefix ? `${prefix}.${key}` : key;
    if (entry && typeof entry === 'object' && !Array.isArray(entry)) {
      Object.assign(out, flattenJson(entry, path));
    } else {
      out[path] = String(entry);
    }
  }
  return out;
}

function flattenYaml(text) {
  const out = {};
  const stack = [];
  let folding = null;
  const flushFolding = () => {
    if (folding) {
      out[folding.path] = folding.parts.join(' ').replace(/\s+/g, ' ').trim();
      folding = null;
    }
  };
  for (const rawLine of text.split(/\r?\n/)) {
    if (!rawLine.trim() || rawLine.trim().startsWith('#')) continue;
    const indent = rawLine.match(/^\s*/)[0].length;
    const line = rawLine.trim();
    if (folding && indent > 2 && !/^[A-Za-z_][\w-]*:\s/.test(line)) {
      folding.parts.push(line);
      continue;
    }
    flushFolding();
    if (line.startsWith('- ')) continue;
    const index = line.indexOf(':');
    if (index < 0) continue;
    const key = line.slice(0, index).trim();
    const value = line.slice(index + 1).trim();
    const depth = Math.floor(indent / 2);
    stack.length = depth;
    stack[depth] = key;
    if (value === '' || value === '|') continue;
    if (value === '>-' || value === '>' || value === '|-') {
      folding = { path: stack.slice(0, depth + 1).join('.'), parts: [] };
      continue;
    }
    out[stack.slice(0, depth + 1).join('.')] = value.replace(/^['"]|['"]$/g, '');
  }
  flushFolding();
  return out;
}

for (const [jsonPath, ymlPath] of pairs) {
  try {
    const jsonFlat = flattenJson(JSON.parse(readFileSync(join(ROOT, jsonPath), 'utf8')));
    const ymlFlat = flattenYaml(readFileSync(join(ROOT, ymlPath), 'utf8'));
    const missingInYml = Object.keys(jsonFlat).filter((k) => !(k in ymlFlat));
    if (missingInYml.length > 0) fail(`${ymlPath} 缺少 ${missingInYml.length} 个键：${missingInYml.slice(0, 5).join(', ')}`);
    const missingInJson = Object.keys(ymlFlat).filter((k) => !(k in jsonFlat));
    if (missingInJson.length > 0) fail(`${jsonPath} 缺少 ${missingInJson.length} 个键：${missingInJson.slice(0, 5).join(', ')}`);
  } catch (error) {
    fail(`${jsonPath}/${ymlPath} 校验失败：${error.message}`);
  }
}

// --- 3) package.json + docs/index.json ------------------------------------
const pkg = JSON.parse(readFileSync(join(ROOT, 'package.json'), 'utf8'));
let marketIndex = null;
try {
  marketIndex = JSON.parse(readFileSync(join(ROOT, 'docs', 'index.json'), 'utf8'));
} catch (error) {
  fail(`docs/index.json 缺失或无法解析：${error.message}`);
}
const latestEntry = marketIndex?.plugins?.[0]?.versions?.[0];

const checks = [
  ['keywords 含 "dsh-plugin"', Array.isArray(pkg.keywords) && pkg.keywords.includes('dsh-plugin')],
  ['dependencies 为空对象', !pkg.dependencies || Object.keys(pkg.dependencies).length === 0],
  ['main 指向 dist/index.js', pkg.main === 'dist/index.js'],
  ['types 指向 dist/index.d.ts', pkg.types === 'dist/index.d.ts'],
  ['exports["."].default', pkg.exports?.['.']?.default === './dist/index.js'],
  ['exports["."].types', pkg.exports?.['.']?.types === './dist/index.d.ts'],
  ['exports["./SKILL.md"]', pkg.exports?.['./SKILL.md'] === './SKILL.md'],
  ['exports["./icon"]', pkg.exports?.['./icon'] === './icon.svg'],
  ['icon 文件存在', pkg.icon === './icon.svg' && existsSync(join(ROOT, 'icon.svg'))],
  ['dsh.manifestVersion === 1', pkg.dsh?.manifestVersion === 1],
  ['dsh.bundle.patch 指向 cordis.patch.yml', pkg.dsh?.bundle?.patch === './cordis.patch.yml'],
  ['bin.dsh-qing 存在', typeof pkg.bin?.['dsh-qing'] === 'string'],
  ['bin.cli-anything-davinci-resolve 存在', typeof pkg.bin?.['cli-anything-davinci-resolve'] === 'string'],
  ['scripts.build 存在', typeof pkg.scripts?.build === 'string'],
  ['type 为 module', pkg.type === 'module'],
  ['engines.node 已声明', typeof pkg.engines?.node === 'string'],
  ['engines.dsh 兼容 0.2.2-rc.5', satisfiesPrereleaseRange('0.2.2-rc.5', pkg.engines?.dsh)],
  ['engines.dsh 兼容 0.3.0-rc.5', satisfiesPrereleaseRange('0.3.0-rc.5', pkg.engines?.dsh)],
  ['engines.dsh 兼容 0.4.0-rc.1', satisfiesPrereleaseRange('0.4.0-rc.1', pkg.engines?.dsh)],
  ['engines.dsh 排除 0.5.0-rc.1', !satisfiesPrereleaseRange('0.5.0-rc.1', pkg.engines?.dsh)],
  ['peerDependencies dsh-tools 兼容 0.4.0-rc.1', satisfiesPrereleaseRange('0.4.0-rc.1', pkg.peerDependencies?.['@deepseek-ai/dsh-tools'])],
  ['docs/index.json 最新版本与 package.json 一致', latestEntry?.version === pkg.version],
  ['docs/index.json engines.dsh 与 package.json 一致', latestEntry?.engines?.dsh === pkg.engines?.dsh],
];

for (const [label, pass] of checks) {
  if (!pass) fail(`package.json / index.json 规范不满足：${label}`);
}

// --- 4) SKILL.md frontmatter ----------------------------------------------
if (!existsSync(join(ROOT, 'SKILL.md'))) {
  fail('根目录缺少 SKILL.md');
} else {
  const skillText = readFileSync(join(ROOT, 'SKILL.md'), 'utf8');
  const m = skillText.match(/^---\r?\n[\s\S]*?name:\s*['"]?([a-z0-9-]+)['"]?/m);
  if (!m || !/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(m[1])) {
    fail('SKILL.md frontmatter name 不符合 DSH kebab-case 规范');
  }
}

// --- 5) Live dist/index.js tool schema & DSH 0.3.x subset check -----------
const VALID_TYPES = new Set(['object', 'array', 'string', 'number', 'integer', 'boolean', 'null']);
const ALLOWED_KEYWORDS = new Set([
  'type', 'oneOf', 'properties', 'required', 'additionalProperties', 'items', 'enum', 'const',
  'description', 'title', 'default', 'examples',
]);
const ONE_OF_SIBLINGS = new Set(['properties', 'required', 'additionalProperties', 'items', 'enum', 'const']);

function checkDshSchema(node, path, violations) {
  if (!node || typeof node !== 'object' || Array.isArray(node)) {
    violations.push(`${path} must be a plain object schema`);
    return;
  }
  for (const key of Object.keys(node)) {
    if (!ALLOWED_KEYWORDS.has(key)) violations.push(`${path}.${key} is not allowed in DSH JSON Schema subset`);
  }
  const hasType = Object.hasOwn(node, 'type');
  const hasOneOf = Object.hasOwn(node, 'oneOf');
  if (hasType && hasOneOf) {
    violations.push(`${path} cannot declare both type and oneOf`);
    return;
  }
  if (!hasType && !hasOneOf) {
    for (const s of ONE_OF_SIBLINGS) {
      if (Object.hasOwn(node, s)) violations.push(`${path}.${s} requires type or oneOf`);
    }
    return;
  }
  if (hasOneOf) {
    for (const s of ONE_OF_SIBLINGS) {
      if (Object.hasOwn(node, s)) violations.push(`${path}.${s} cannot sit beside oneOf`);
    }
    if (!Array.isArray(node.oneOf) || node.oneOf.length < 2) {
      violations.push(`${path}.oneOf must have at least 2 schemas`);
    } else {
      node.oneOf.forEach((b, i) => checkDshSchema(b, `${path}.oneOf[${i}]`, violations));
    }
    return;
  }
  if (typeof node.type !== 'string' || !VALID_TYPES.has(node.type)) {
    violations.push(`${path}.type invalid: ${JSON.stringify(node.type)}`);
    return;
  }
  if (node.type === 'object') {
    if (Object.hasOwn(node, 'additionalProperties') && typeof node.additionalProperties !== 'boolean') {
      violations.push(`${path}.additionalProperties must be boolean`);
    }
    const props = node.properties ?? {};
    if (Object.hasOwn(node, 'required')) {
      if (!Array.isArray(node.required) || node.required.some((k) => typeof k !== 'string' || !Object.hasOwn(props, k))) {
        violations.push(`${path}.required must reference declared properties`);
      }
    }
    for (const [k, v] of Object.entries(props)) checkDshSchema(v, `${path}.properties.${k}`, violations);
  } else if (node.type === 'array' && Object.hasOwn(node, 'items')) {
    checkDshSchema(node.items, `${path}.items`, violations);
  }
}

const registered = [];
const promptSections = [];
const skillsRegistered = [];
const disposers = [];
if (existsSync(join(ROOT, 'dist', 'index.js'))) {
  try {
    const mod = await import(pathToFileURL(join(ROOT, 'dist', 'index.js')).href);
    await mod.apply({
      tools: { register: (def) => { registered.push(def); return () => {}; } },
      get systemPrompt() {
        throw new Error('cannot get property "systemPrompt" without inject');
      },
      get: (svc) => {
        if (svc === 'systemPrompt') return { section: (sec) => { promptSections.push(sec); return () => {}; } };
        if (svc === 'skills') return { register: (sk) => { skillsRegistered.push(sk); return () => {}; } };
        return undefined;
      },
      effect: (fn) => { const clean = fn(); if (typeof clean === 'function') disposers.push(clean); },
      logger: { info: () => {}, warn: () => {} },
    }, { enabled: true, env: { QING_DAVINCI_FAKE: '1' } });
  } catch (error) {
    fail(`加载 dist/index.js 失败：${error.message}`);
  } finally {
    for (const d of disposers) {
      try { d(); } catch {}
    }
  }
} else {
  fail('缺少 dist/index.js（请先运行 npm run build）');
}

if (
  promptSections.length === 0
  || promptSections[0]?.interpolate !== false
  || typeof promptSections[0]?.text !== 'string'
  || !promptSections[0].text.includes('Tri-Mode routing')
) {
  fail('systemPrompt.section 必须显式设置 interpolate: false 并使用 text 字段');
}
if (skillsRegistered.length === 0) {
  fail('未通过 ctx.get("skills").register 注册 SKILL.md');
}

let schemaViolations = 0;
for (const def of registered) {
  const v = [];
  checkDshSchema(def.parameters, `${def.name}.parameters`, v);
  if (def.parameters?.type !== 'object') v.push(`${def.name}.parameters must be object-rooted`);
  checkDshSchema(def.output?.schema, `${def.name}.output.schema`, v);
  if (typeof def.presentCall !== 'function') {
    v.push(`${def.name}.presentCall missing`);
  } else {
    try {
      const view = def.presentCall({});
      if (!view || typeof view.card !== 'string' || typeof view.title !== 'string') {
        v.push(`${def.name}.presentCall({}) returned invalid view`);
      }
    } catch (error) {
      v.push(`${def.name}.presentCall({}) threw: ${error.message}`);
    }
  }
  schemaViolations += v.length;
  for (const issue of v.slice(0, 5)) fail(`Schema 违规: ${issue}`);
}

console.log('dsh-davinci-qing 规范一致性校验');
console.log('='.repeat(56));
console.log(`version        : ${pkg.version}`);
console.log(`插件 name       : ${patch.name}`);
console.log(`配置项           : ${patchKeys.join(', ')}`);
console.log(`已注册工具       : ${registered.length}`);
console.log(`Schema 违规数    : ${schemaViolations}`);
console.log(`skills 注册      : ${skillsRegistered.length}`);
console.log(`systemPrompt     : ${promptSections.length} (interpolate=${promptSections[0]?.interpolate})`);
console.log(`package 检查     : ${checks.length} 项`);
console.log('-'.repeat(56));

if (failures.length === 0) {
  console.log('✅ 全部一致，符合 DSH 0.2.x / 0.3.x / 0.4.x 插件规范与严格 Schema 子集');
  process.exit(0);
}
console.error(`❌ 发现 ${failures.length} 处不一致：`);
for (const failure of failures) console.error(`   - ${failure}`);
process.exit(1);
