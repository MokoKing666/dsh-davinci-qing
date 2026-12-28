import assert from 'node:assert';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const mod = await import(pathToFileURL(join(ROOT, 'dist', 'index.js')).href);

console.log('=== 导出检查 ===');
console.log('name     :', mod.name);
console.log('inject   :', mod.inject);
console.log('apply    :', typeof mod.apply);
assert.equal(mod.name, 'dsh-davinci-qing');
assert.deepEqual(mod.inject, ['tools']);
assert.equal(typeof mod.apply, 'function');

// 模拟 DSH 0.3.x 服务（tools / systemPrompt / skills / attachments / llm）
const registered = new Map();
const promptSections = [];
const skillsRegistered = [];
const savedImages = [];
const effects = [];
const logs = [];
const ctx = {
  logger: {
    info: (m) => logs.push(['info', m]),
    warn: (m) => logs.push(['warn', m]),
    debug: () => {},
    error: (m) => logs.push(['error', m]),
  },
  tools: {
    register(def) {
      if (!def || typeof def.name !== 'string') throw new Error('bad definition');
      if (registered.has(def.name)) throw new Error(`duplicate tool ${def.name}`);
      registered.set(def.name, def);
      return () => registered.delete(def.name);
    },
  },
  get systemPrompt() {
    throw new Error('cannot get property "systemPrompt" without inject');
  },
  get(svc) {
    if (svc === 'systemPrompt') {
      return {
        section(sec) {
          promptSections.push(sec);
          return () => {};
        },
      };
    }
    if (svc === 'skills') {
      return { register: (sk) => { skillsRegistered.push(sk); return () => {}; } };
    }
    if (svc === 'attachments') {
      return {
        saveImage: async (req) => {
          savedImages.push(req);
          return { id: 'att_test_1', mediaType: req.mediaType, name: req.name };
        },
      };
    }
    if (svc === 'llm') {
      return {
        resolveModelInfo: async () => ({ inputModalities: ['text', 'image'] }),
      };
    }
    return undefined;
  },
  effect(fn) {
    const dispose = fn();
    effects.push(dispose);
    return () => { if (typeof dispose === 'function') dispose(); };
  },
};

console.log('\n=== apply() ===');
await mod.apply(ctx, { env: { QING_DAVINCI_FAKE: '1' }, startupTimeoutMs: 60000 });

console.log('注册工具数:', registered.size);
console.log('日志:', logs.map((l) => l.join(': ')).join(' | '));
assert.equal(registered.size, 76, `期望 76 个工具，实际 ${registered.size}`);
assert.equal(registered.has('qing_color_drx_library'), true);
assert.equal(registered.has('qing_color_dctl_node'), true);
assert.equal(registered.has('qing_color_gui_nodes'), true);
assert.equal(registered.has('qing_compound_project'), true);
assert.equal(registered.has('qing_official_describe_timeline'), true);
assert.equal(promptSections.length, 1, '应注册 1 个 systemPrompt section');
assert.equal(promptSections[0].interpolate, false, 'systemPrompt section 必须设 interpolate: false');
assert.equal(typeof promptSections[0].text, 'string', 'systemPrompt section 必须使用 text 字段');
assert.equal(skillsRegistered.length, 1, '应注册 bundled SKILL.md');
assert.equal(registered.has('qing_resolve_version'), false, 'qing_resolve_version 应已删除');
assert.equal(registered.has('qing_color_grab_frame'), false, 'qing_color_grab_frame 应已删除');

const health = registered.get('qing_resolve_health');
console.log('\n=== 实际调用 qing_resolve_health ===');
const result = await health.execute({});
assert.equal(result.ok, true, 'health 应通过（模拟器模式）');
assert.equal(typeof health.presentCall, 'function');
assert.equal(typeof health.presentCall({}).title, 'string');

console.log('\n=== 原生 ImageBlock 内联测试（qing_preview_bundle）===');
const tmp = mkdtempSync(join(tmpdir(), 'qing_ts_img_'));
const imgPath = join(tmp, 'sample.png');
// 1x1 PNG bytes
writeFileSync(
  imgPath,
  Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=', 'base64'),
);
const pb = registered.get('qing_preview_bundle');
const pbRes = await pb.execute(
  { action: 'capture', image_path: imgPath, root_dir: join(tmp, 'bundles') },
  { agent: { session: { requestHeader: () => ({ config: { provider: 'mock', model: 'vision-1' } }) } } },
);
assert.equal(pbRes.ok, true, `preview_bundle capture failed: ${JSON.stringify(pbRes)}`);
assert.equal(pbRes.imageInContext, true, '应已触发 attachments.saveImage 内联');
assert.equal(savedImages.length, 1);
const blocks = pb.output.render({}, pbRes);
assert.equal(blocks.some((b) => b.type === 'image'), true, 'render 应返回 image content block');

console.log('\n=== 只读工具并发标记 ===');
const overview = registered.get('qing_project_overview');
assert.equal(overview.isConcurrencySafe({}), true);

console.log('\n=== 错误路径：未知参数 ===');
const bad = await overview.execute({ unexpected_param: 1 });
console.log('unexpected param result ok:', bad?.ok, '| error:', bad?.error ?? '(ignored)');

console.log('\n=== 清理（触发 effect disposer）===');
for (const dispose of effects) {
  try { dispose(); } catch (e) { console.log('dispose error:', e.message); }
}
await new Promise((r) => setTimeout(r, 800));
assert.equal(registered.size, 0);

console.log('\n✅ Cordis TS 壳 v2.1.2 验证通过（含 DSH 0.3.x / 0.4.0-rc ImageBlock / skills / systemPrompt / Color Node Lab）');
