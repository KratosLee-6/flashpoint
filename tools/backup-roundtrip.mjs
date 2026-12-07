// 备份 / 恢复闭环的数据层验收（迁移 A 之后）。
//
// 验的是 `app/storage.js` 的真实语义：字符串级 CAS、替换前快照、恢复保护，
// 以及 `core.js` 的备份信封。adapter 是文件实现——把 adapter 换成桌面壳的
// SQLite 时这一层逻辑一字不变；SQLite 那一侧由 `store.rs` 的 cargo 测试
// 与真实桌面壳实机记录（建记录 → 重启 → 仍在）背书。
//
// 为什么不走 sidecar HTTP：`store_get` / `store_set` 是 Tauri IPC 命令，
// **刻意没有开 HTTP 路由**——否则浏览器版也能去改桌面壳的数据库。
//
//   node tools/backup-roundtrip.mjs
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';
import { mkdtempSync, readFileSync, writeFileSync, existsSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';

const require = createRequire(import.meta.url);
const HERE = dirname(fileURLToPath(import.meta.url));
const APP = join(HERE, '..', 'app');

const { createWorkspace, KEY, PREVIOUS } = require(join(APP, 'storage.js'));
const S = require(join(APP, 'core.js'));

// 存储 adapter：文件实现。
//
// 为什么不是 sidecar：`store_get` / `store_set` 是 Tauri IPC 命令，**刻意没有**开 HTTP 路由
// ——否则浏览器版也能去改桌面壳的 SQLite，那是两条存储线混在一起。这里验的是
// `app/storage.js` 的语义（CAS、替换前快照、恢复保护、备份信封），adapter 换成 SQLite
// 时这层逻辑一字不变；SQLite 那一侧由 `store.rs` 的 cargo 测试与真实桌面壳实机记录背书。
const dir = mkdtempSync(join(tmpdir(), 'flashpoint-store-'));
const FILE = join(dir, 'state.json');
const readAll = () => (existsSync(FILE) ? JSON.parse(readFileSync(FILE, 'utf8')) : {});
const store = {
  getItem: async key => readAll()[key] ?? null,
  setItem: async (key, value) => {
    const all = readAll();
    all[key] = value;
    writeFileSync(FILE, JSON.stringify(all), 'utf8');
  },
  // 「没有数据」是**键不存在**，不是空串：写成 '' 会让 reload() 去 JSON.parse('') 而失败，
  // 于是白白触发恢复保护。清场必须用删除。
  removeItem: async key => {
    const all = readAll();
    delete all[key];
    writeFileSync(FILE, JSON.stringify(all), 'utf8');
  },
};

const rows = [];
const check = (name, actual, expected) => {
  const ok = JSON.stringify(actual) === JSON.stringify(expected);
  rows.push({ name, ok, actual, expected });
};

const seed = () => S.initial({ records: [S.makeRecord({ id: 'seed', title: '合成种子', kind: 'note' })] });
const fresh = () => createWorkspace({
  storage: () => store,
  initial: seed,
  validate: S.validateState,
});

// 测试不得依赖上一次的残留：先删掉两个键，从干净状态开始
for (const key of [KEY, PREVIOUS]) await store.removeItem(key);
process.on('exit', () => { try { rmSync(dir, { recursive: true, force: true }); } catch {} });

const stateWithRecord = async () => {
  const ws = fresh();
  await ws.reload();
  const next = ws.snapshot().state;
  next.records.unshift(S.makeRecord({ id: 'acceptance', title: '存储迁移验收 A1', kind: 'note', project: '备份恢复' }));
  await ws.commit(next);
  return ws;
};

// 1. 写入
const written = await stateWithRecord();
check('写入后立即可读回', (await store.getItem(KEY)) !== null, true);
const payload = JSON.parse(await store.getItem(KEY));
check('写入内容含验收记录', payload.records.some(r => r.id === 'acceptance'), true);

// 2. 导出备份（真实信封）
const backup = S.exportPayload(payload);
check('备份信封格式', backup.format, 'sparkroom-backup');
const backupText = JSON.stringify(backup);

// 3. 读取（模拟重启后另一个窗口打开）
const reopened = fresh();
await reopened.reload();
check('重开后可读回同一条记录', reopened.snapshot().state.records.some(r => r.id === 'acceptance'), true);

// 4. 重置工作区：记录应消失，且替换前快照留存
const resetState = resetSeed => { const s = { ...resetSeed, records: resetSeed.records.map(r => ({ ...r })) }; return s; };
const beforeReset = reopened.status().raw;
const resetNext = S.initial({ records: seed().records });
await reopened.replace(resetNext, beforeReset);
const afterReset = JSON.parse(await store.getItem(KEY));
check('重置后验收记录已消失', afterReset.records.some(r => r.id === 'acceptance'), false);
check('重置后仍保留种子记录', afterReset.records.length > 0, true);
check('替换前快照已留存', (await store.getItem(PREVIOUS)) !== null, true);

// 5. 从备份恢复
const restored = fresh();
await restored.reload();
await restored.replace(S.readBackup(backupText), restored.status().raw);
const afterRestore = JSON.parse(await store.getItem(KEY));
check('恢复后验收记录回来了', afterRestore.records.some(r => r.id === 'acceptance'), true);
check('恢复后种子记录也在', afterRestore.records.some(r => r.id === 'seed'), true);

// 6. 恢复保护：写坏的数据不得被静默覆盖
const damaged = '{"version":1,"records":[]';   // 缺 settings / 形态不对
await store.setItem(KEY, damaged);
const protectedWs = fresh();
await protectedWs.reload();
check('损坏数据触发恢复保护', protectedWs.status().recovery, true);
check('原始损坏内容未被覆盖', await store.getItem(KEY), damaged);
let rejected = false;
try { await protectedWs.commit(protectedWs.snapshot().state); } catch { rejected = true; }
check('恢复保护期间拒绝写入', rejected, true);

// 收尾：恢复一份干净数据，别把验收残留留在用户库里
const clean = fresh();
await clean.reload();
await clean.replace(seed(), await store.getItem(KEY));

const width = [34, 12, 46];
const header = ['检查项', '结果', '实际'];
console.log(header.map((h, i) => h.padEnd(width[i])).join(''));
for (const r of rows) {
  const shown = r.actual === true ? 'true' : r.actual === false ? 'false'
    : (typeof r.actual === 'object' ? JSON.stringify(r.actual).slice(0, 44) : String(r.actual).slice(0, 44));
  console.log([r.name, r.ok ? 'PASS' : 'FAIL', shown].map((c, i) => String(c).padEnd(width[i])).join(''));
}
const failed = rows.filter(r => !r.ok);
console.log(`\n${rows.length} 项，${failed.length} 项失败`);
if (failed.length) process.exitCode = 1;
