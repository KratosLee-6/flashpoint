/* 快速碰撞探针：点击后持续抓取状态与错误文本（诊断用，真实模型一次）。 */
const path = require('node:path');
const fs = require('node:fs');
let chromium;
try { chromium = require('@playwright/test').chromium; }
catch (e) { chromium = require('playwright-core').chromium; }

const BASE = process.env.FLASHPOINT_UI_URL || 'http://127.0.0.1:4318/app/';
const KEY_FILE = process.env.FLASHPOINT_UI_KEY_FILE || '';
const API_KEY = fs.existsSync(KEY_FILE) ? fs.readFileSync(KEY_FILE, 'utf-8').trim() : '';
const ENDPOINT = process.env.FLASHPOINT_ENDPOINT || 'https://api.minimax.cn/v1/chat/completions';
const MODEL = process.env.FLASHPOINT_MODEL || 'MiniMax-M3';
const OUT = process.argv[2] || path.resolve('..', 'KratosLee小红书', 'AI技能碰撞能跑了_2026-10-11', 'assets', '实拍');
fs.mkdirSync(OUT, { recursive: true });
function skillhub(name) {
  return path.join(process.env.LOCALAPPDATA || path.join(require('node:os').homedir(), 'AppData', 'Local'),
    'flashpoint', 'skillhub-packs', name);
}

(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 }, deviceScaleFactor: 2 });
  page.on('console', m => { if (m.type() === 'error') console.log('[console.error]', m.text().slice(0, 160)); });
  await page.goto(BASE);
  await page.waitForTimeout(1200);
  await page.locator('[data-nav="collision"]').filter({ visible: true }).first().click();
  await page.waitForTimeout(600);
  await page.evaluate(() => { const d = document.querySelector('#collision-backend'); if (d) d.open = true; });
  await page.waitForTimeout(1500);
  await page.locator('[data-fusion="set-mode"][data-mode="quick"]').click();
  await page.waitForTimeout(400);
  await page.locator('[data-nav="settings"]').filter({ visible: true }).first().click();
  await page.waitForTimeout(400);
  await page.locator('[data-model-access="endpoint"]').fill(ENDPOINT);
  await page.locator('[data-model-access="model"]').fill(MODEL);
  await page.locator('#model-access-key').fill(API_KEY);
  await page.locator('[data-action="save-model-access"]').click();
  await page.waitForTimeout(400);
  await page.locator('[data-nav="collision"]').filter({ visible: true }).first().click();
  await page.waitForTimeout(800);
  await page.evaluate(() => { const d = document.querySelector('#collision-backend'); if (d) d.open = true; });
  await page.locator('#fusion-quick-a').waitFor({ state: 'visible', timeout: 15000 });
  await page.locator('#fusion-quick-a').fill(skillhub('parenting-expert'));
  await page.locator('#fusion-quick-b').fill(skillhub('device-key-attestation'));
  await page.locator('#fusion-quick-goal').fill('把设备密钥证明里逐条核验的纪律，用到育儿建议的安全边界上');
  await page.locator('#fusion-thinking').selectOption('disabled');
  await page.locator('#fusion-quick-consent').check();
  await page.locator('[data-fusion="quick-run"]').click();
  console.log('已点击开始碰撞；轮询状态…');
  for (let i = 0; i < 40; i++) {
    await page.waitForTimeout(15000);
    const st = await page.evaluate(() => ({
      msg: document.querySelector('#fusion-status')?.textContent || '',
      err: document.querySelector('.fusion-error')?.textContent || '',
      candidates: document.querySelectorAll('.fusion-candidate').length,
      busy: document.body.innerHTML.includes('碰撞进行中')
    })).catch(e => ({ msg: 'evaluate fail: ' + e.message }));
    console.log(`[${i * 15}s] candidates=${st.candidates} | ${st.msg.slice(0, 90)} ${st.err ? 'ERR:' + st.err.slice(0, 200) : ''}`);
    if (st.candidates > 0 || st.err) break;
  }
  await page.screenshot({ path: path.join(OUT, '探针-最终状态.png'), fullPage: true });
  await browser.close();
})().catch(e => { console.error('FATAL', e); process.exit(1); });
