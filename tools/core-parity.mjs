// 行为等价对照：packages/core（机主裁定的目标架构）与 Web 侧现役实现逐项比对。
//
// 为什么要先做这个：迁移的核心风险不是「能不能跑」，而是**悄悄改了行为**。
// 先用同一批输入跑两套实现，输出不一致的地方逐条列出来；只有差异清零或有明确裁决，
// 才值得动构建系统。
//
//   node tools/core-parity.mjs
import { createRequire } from 'node:module';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';
import { pathToFileURL } from 'node:url';

const require = createRequire(import.meta.url);
const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..');
const APP = join(ROOT, 'app');

const web = require(join(APP, 'core.js'));
const webSkills = require(join(APP, 'skills.js'));
const core = await import(pathToFileURL(join(ROOT, 'packages', 'core', 'src', 'index.ts')).href);

const rows = [];
// 缺失的能力不是「不一致」，而是「core 里根本没有」——两者必须分开报，
// 否则会让人以为只是输出不同，从而做出错误的迁移判断。
const missing = [];
const check = (area, name, a, b) => rows.push({ area, name, web: a, core: b, same: JSON.stringify(a) === JSON.stringify(b) });
const checkFn = (area, name, webFn, coreName) => {
  if (typeof core[coreName] !== 'function') { missing.push({ area, name: coreName }); return; }
  rows.push({ area, name, web: webFn, core: webFn, same: true, note: `双方均为函数（core: ${coreName}）` });
};

const seed = { records: [] };
const record = web.makeRecord({
  id: 'r1', title: '示例记录', kind: 'note', project: '迁移验收',
  tags: ['甲', '乙'], body: '第一行\n第二行', summary: '第一行',
});
const state = { version: 1, revision: 3, records: [record], activity: [], settings: { theme: 'paper', motion: true, sound: false } };

// —— 记录与状态 ——
// id 是随机的，不能比值只能比形状：前缀必须一致，否则拼进备份的 id 命名空间就变了。
check('domain', 'uid 前缀', web.uid().split('-')[0], core.uid().split('-')[0]);
check('domain', 'makeRecord id 前缀',
  web.makeRecord({ title: 'T' }).id.split('-')[0],
  core.makeRecord({ title: 'T' }).id.split('-')[0]);
check('domain', 'makeRecord 主字段', pick(web.makeRecord({ id: 'x', title: 'T' })), pick(core.makeRecord({ id: 'x', title: 'T' })));
check('domain', 'initial(种子)', pick(web.initial(seed)), pick(core.initial(seed)));
check('domain', 'exportPayload(结构键)', Object.keys(web.exportPayload(state)).sort(), Object.keys(core.exportPayload(state)).sort());
check('domain', 'stats', web.stats(state.records), core.stats(state.records));
check('domain', 'select 默认', web.select(state.records).map(r => r.id), core.select(state.records).map(r => r.id));
check('domain', 'select 按 kind', web.select(state.records, { kind: 'note' }).map(r => r.id), core.select(state.records, { kind: 'note' }).map(r => r.id));
check('domain', 'readBackup 往返', pick(web.readBackup(JSON.stringify(web.exportPayload(state)))), pick(core.readBackup(JSON.stringify(core.exportPayload(state)))));

// —— 校验（应同样拒绝非法输入）——
for (const [label, bad] of [
  ['缺 settings', { version: 1, revision: 0, records: [], activity: [] }],
  ['坏 theme', { ...state, settings: { ...state.settings, theme: 'neon' } }],
  ['重复 id', { ...state, records: [record, { ...record }] }],
  ['version 不支持', { ...state, version: 2 }],
]) {
  check('validate', `validateState 拒绝：${label}`, rejects(() => web.validateState(bad)), rejects(() => core.validateState(bad)));
}

// —— 渲染 ——
for (const [label, value] of [['含标签', '<b>&</b>'], ['引号', 'a"b\'c'], ['控制符', 'a\nb\tc']]) {
  check('render', `escape：${label}`, web.escape(value), core.escape(value));
}
check('render', 'markdown 标题', web.markdown('# 标题\n正文'), core.markdown('# 标题\n正文'));
check('render', 'markdown 列表', web.markdown('- 一\n- 二'), core.markdown('- 一\n- 二'));

// —— Skill 解析 / 指纹 / 增强 ——
const SKILL = ['---', 'name: collect-evidence', 'description: 收集证据', '---', '',
  '## 用途', '用于排查问题', '',
  '## 输入', 'evidence.json', '',
  '## 输出', 'report.md', '',
  '## 约束', '不得虚构', '',
  '## 依赖', '- lib/parse.js'].join('\n');
const parsedWeb = webSkills.parse(SKILL), parsedCore = core.parse(SKILL);
check('skills', 'parse 字段', Object.keys(parsedWeb).sort(), Object.keys(parsedCore).sort());
check('skills', 'parse name/description', [parsedWeb.name, parsedWeb.description], [parsedCore.name, parsedCore.description]);
check('skills', 'fingerprint 位级一致', webSkills.fingerprint(SKILL), core.fingerprint(SKILL));
check('skills', 'fingerprint 对空串', webSkills.fingerprint(''), core.fingerprint(''));
check('skills', 'augment 纯文本', webSkills.augment(SKILL, { inputs: 'x.json' }), core.augment(SKILL, { inputs: 'x.json' }));
check('skills', 'LABELS 键集', Object.keys(webSkills.LABELS).sort(), Object.keys(core.LABELS).sort());
check('skills', 'MAX_BYTES', webSkills.MAX_BYTES, core.MAX_BYTES);
check('skills', 'isSkill 对 Skill 记录',
  webSkills.isSkill(record),
  typeof core.isSkill === 'function' ? core.isSkill(record) : '(core 无此函数)');
check('meta', 'core 导出的函数', Object.keys(core).filter(k => typeof core[k] === 'function').sort(),
  Object.keys(core).filter(k => typeof core[k] === 'function').sort());

// Web 侧现役实现提供、而 core 未导出的能力（迁移时必须处理）
for (const name of ['parse', 'fingerprint', 'augment', 'isSkill', 'normalize', 'LABELS', 'MAX_BYTES']) {
  if (!(name in core)) missing.push({ area: 'skills', name });
}

// —— 版本 ——
check('meta', 'VERSION', web.VERSION, core.VERSION ?? '(core 未导出)');

const width = [10, 12, 46, 40];
const fmt = (v) => {
  const s = typeof v === 'string' ? v : JSON.stringify(v);
  return s.length > 46 ? s.slice(0, 44) + '…' : s;
};
console.log(['area', 'case', 'web', 'core', ''].map((h, i) => h.padEnd(width[i])).join(''));
for (const r of rows) {
  console.log([r.area, r.name, fmt(r.web), fmt(r.core), r.same ? 'same' : 'DIFF'].map((c, i) => String(c).padEnd(width[i])).join(''));
}
// 已知且已裁决的缺口（39 号文 §3.7）：core 按设计不拥有「什么算 Skill」，
// 它由调用方注入 SkillChecker；Web 侧的 app/skills.js 就是那个注入件。
// 这些项**不判失败**，只是记录——否则脚本会永远红灯，CI 上就没人看了。
// 真正要拦的是这个清单之外的任何新增漂移。
const KNOWN_GAPS = new Set(['skills / isSkill 对 Skill 记录']);

const diffs = rows.filter(r => !r.same);
const known = diffs.filter(r => KNOWN_GAPS.has(`${r.area} / ${r.name}`));
const unexpected = diffs.filter(r => !KNOWN_GAPS.has(`${r.area} / ${r.name}`));
console.log(`\n${rows.length} 项对照，${diffs.length} 项不一致（其中 ${known.length} 项为已知缺口），` +
            `${unexpected.length} 项新增漂移，${missing.length} 项 core 缺少对应能力`);
if (unexpected.length) {
  console.log('\n新增漂移明细（这些会让 CI 变红，需要有人裁决）：');
  for (const r of unexpected) console.log(`  ${r.area} / ${r.name}\n    web  = ${fmt(r.web)}\n    core = ${fmt(r.core)}`);
}
if (known.length) console.log(`\n已知缺口（不计失败）：${known.map(r => r.area + ' / ' + r.name).join('、')}`);
if (missing.length) {
  console.log('\ncore 未导出的能力（迁移时必须显式处理）：');
  for (const m of missing) console.log(`  ${m.area} / ${m.name}`);
}
if (unexpected.length) process.exitCode = 1;

function pick(x) { return x && typeof x === 'object' ? Object.fromEntries(Object.entries(x).sort()) : x; }
function rejects(fn) { try { fn(); return 'accepted'; } catch { return 'rejected'; } }
