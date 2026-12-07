/* 碰撞台实机功能测试（服务端路由全流程，可观测）+ 截图恢复展示。
   用法：
     FUSE_KEY_FILE=<密钥文件> node ui-e2e-http.cjs
   流程：inventory(auto_select) → run → 轮询 → 物化 → 轮询；全部走真实 server 路由。
   截图：用 playwright 打开 /app/，注入 sessionStorage 任务号，UI 恢复展示结果页。 */
const path = require('node:path');
const fs = require('node:fs');
const http = require('node:http');
let chromium;
try { chromium = require('@playwright/test').chromium; }
catch (e) { chromium = require('playwright-core').chromium; }

const BASE = process.env.FUSE_BASE || 'http://127.0.0.1:4318';
const KEY_FILE = process.env.FUSE_KEY_FILE || '';
const API_KEY = fs.existsSync(KEY_FILE) ? fs.readFileSync(KEY_FILE, 'utf-8').trim() : '';
const ENDPOINT = process.env.FUSE_ENDPOINT || 'https://api.minimax.cn/v1/chat/completions';
const MODEL = process.env.FUSE_MODEL || 'MiniMax-M3';
const THINKING = process.env.FUSE_THINKING || 'disabled';
const A = process.env.FUSE_A || path.join(process.env.LOCALAPPDATA || '', 'flashpoint', 'skillhub-packs', 'parenting-expert');
const REPO = path.resolve(__dirname, '..');  // __dirname = AI闪光点/app，上一级 = AI闪光点（仓库根）
const B = process.env.FUSE_B || path.join(REPO, 'skillhub-skill', 'device-key-attestation');
const GOAL = '把设备密钥证明里逐条核验的纪律，用到育儿建议的安全边界上';
const OUT = process.env.FUSE_OUT || path.resolve('..', 'KratosLee小红书', 'AI技能碰撞能跑了_2026-10-11', 'assets', '实拍');
fs.mkdirSync(OUT, { recursive: true });

let token = '';
function call(route, body) {
  return new Promise((resolve, reject) => {
    const data = JSON.stringify(body || {});
    const req = http.request(BASE + '/api/' + route, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Spark-Token': token, 'Content-Length': Buffer.byteLength(data) }
    }, res => {
      let buf = '';
      res.on('data', c => buf += c);
      res.on('end', () => {
        try { resolve({ status: res.statusCode, body: JSON.parse(buf) }); }
        catch { reject(new Error('bad json ' + res.statusCode)); }
      });
    });
    req.on('error', reject);
    req.write(data); req.end();
  });
}
async function callJson(route, body) {
  const r = await call(route, body);
  if (r.status !== 200) throw new Error(route + ' -> ' + r.status + ' ' + JSON.stringify(r.body).slice(0, 300));
  return r.body;
}
const sleep = ms => new Promise(r => setTimeout(r, ms));

(async () => {
  // 0) 会话令牌
  const sess = await new Promise((resolve, reject) => {
    http.get(BASE + '/api/session', res => {
      let b = ''; res.on('data', c => b += c);
      res.on('end', () => resolve(JSON.parse(b)));
    }).on('error', reject);
  });
  token = sess.token;
  console.log('session ok, token 取到');

  // 1) inventory + 自动精简
  console.log('[1] inventory(auto_select)…');
  const inv = await callJson('inventory', { a: A, b: B, goal: GOAL, auto_select: true, lean_budget: 30000 });
  console.log('    packet_sha256 =', inv.packet_sha256, '| budget_ok =', inv.budget_ok);

  // 2) run（真实模型）
  console.log('[2] run（真实模型）…');
  const run = await callJson('run', {
    packet_sha256: inv.packet_sha256, endpoint: ENDPOINT, model: MODEL,
    api_key: API_KEY, thinking: THINKING
  });
  let job = { id: run.id, status: 'running' };
  const t0 = Date.now();
  while (job.status === 'running') {
    await sleep(15000);
    const j = await callJson('job', { id: job.id });
    job = { ...j, id: run.id };
    process.stdout.write(`    ${Math.round((Date.now() - t0) / 1000)}s ${job.status}\n`);
    if (Date.now() - t0 > 15 * 60000) break;
  }
  if (job.status !== 'completed') {
    fs.writeFileSync(path.join(OUT, 'run-failed.json'), JSON.stringify(job, null, 2));
    throw new Error('run 未完成：' + (job.error || job.status));
  }
  const cands = job.result.result.candidates.map(c => c.orientation + ':' + c.title);
  console.log('    accepted ✓ 候选：', cands.join(' | '));
  fs.writeFileSync(path.join(OUT, 'run-result.json'), JSON.stringify(job.result, null, 2));

  // 3) materialize（真实生成 + selftest）
  console.log('[3] materialize…');
  const orientation = (job.result.result.candidates.find(c => c.expected_outcome.outcome_class === 'independent_usable') || job.result.result.candidates[0]).orientation;
  const mat = await callJson('materialize', {
    packet_sha256: inv.packet_sha256, orientation,
    endpoint: ENDPOINT, model: MODEL, api_key: API_KEY, thinking: THINKING
  });
  let mjob = { id: mat.id, status: 'running' };
  const m0 = Date.now();
  while (mjob.status === 'running') {
    await sleep(15000);
    const j = await callJson('job', { id: mjob.id });
    mjob = { ...j, id: mjob.id };
    process.stdout.write(`    ${Math.round((Date.now() - m0) / 1000)}s ${mjob.status}\n`);
    if (Date.now() - m0 > 20 * 60000) break;
  }
  if (mjob.status !== 'completed') {
    fs.writeFileSync(path.join(OUT, 'materialize-failed.json'), JSON.stringify(mjob, null, 2));
    throw new Error('materialize 未完成：' + (mjob.error || mjob.status));
  }
  console.log('    runnable =', mjob.result.runnable, '| selftest =', JSON.stringify(mjob.result.selftest?.exit_code));
  fs.writeFileSync(path.join(OUT, 'materialize-result.json'), JSON.stringify(mjob.result, null, 2));

  // 4) 截图：UI 恢复路径展示结果页
  console.log('[4] 打开 UI 恢复展示…');
  const { chromium } = require('@playwright/test').chromium ? require('@playwright/test') : require('playwright-core');
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 }, deviceScaleFactor: 2 });
  await page.goto(BASE + '/app/');
  await page.evaluate(id => sessionStorage.setItem('sparkroom-fusion-job', id), run.id);
  await page.reload();
  await page.waitForTimeout(1000);
  await page.locator('[data-nav="collision"]').filter({ visible: true }).first().click();
  await page.waitForTimeout(600);
  await page.evaluate(() => { const d = document.querySelector('#collision-backend'); if (d) d.open = true; });
  await page.waitForTimeout(2500);
  await page.screenshot({ path: path.join(OUT, '实拍-融合工作区恢复.png'), fullPage: true });
  // 结果详情展开
  const det = page.locator('.fusion-candidate details').first();
  if (await det.count()) await det.click();
  await page.waitForTimeout(400);
  await page.screenshot({ path: path.join(OUT, '实拍-候选详情.png'), fullPage: true });
  await browser.close();
  console.log('截图完成 →', OUT);
})().catch(e => { console.error('FATAL', e.message || e); process.exit(1); });
