/* 碰撞台实机功能测试 + 截图采集（真实模型，MiniMax-M3）。
   用法：
     FLASHPOINT_UI_URL=http://127.0.0.1:4318/app/ \
     FLASHPOINT_UI_KEY_FILE=%LOCALAPPDATA%\flashpoint\api-key \
     node ui-shots-collision.cjs
   截图输出到 --out 目录（默认 ../KratosLee小红书/AI技能碰撞能跑了_2026-10-11/assets/实拍）。
   密钥只经内存传入表单，绝不入截图与日志。 */
const path = require('node:path');
const fs = require('node:fs');
let chromium;
try { chromium = require('@playwright/test').chromium; }
catch (e) { chromium = require('playwright-core').chromium; }

const BASE = process.env.FLASHPOINT_UI_URL || 'http://127.0.0.1:4318/app/';
const KEY_FILE = process.env.FLASHPOINT_UI_KEY_FILE || '';
const OUT = process.argv[2] || path.resolve('..', 'KratosLee小红书', 'AI技能碰撞能跑了_2026-10-11', 'assets', '实拍');
const API_KEY = KEY_FILE && fs.existsSync(KEY_FILE) ? fs.readFileSync(KEY_FILE, 'utf-8').trim() : (process.env.FLASHPOINT_UI_KEY || '');
const ENDPOINT = process.env.FLASHPOINT_ENDPOINT || 'https://api.minimax.cn/v1/chat/completions';
const MODEL = process.env.FLASHPOINT_MODEL || 'MiniMax-M3';

const PACK_A = path.resolve('..', 'KratosLee小红书', 'AI技能碰撞能跑了_2026-10-11') /* 占位，下面覆盖 */;
function skillhub(name) {
  return path.join(process.env.LOCALAPPDATA || path.join(require('node:os').homedir(), 'AppData', 'Local'),
    'flashpoint', 'skillhub-packs', name);
}
const A = process.env.FUSE_A || skillhub('parenting-expert');
const B = process.env.FUSE_B || skillhub('device-key-attestation');
const GOAL = '把设备密钥证明里逐条核验的纪律，用到育儿建议的安全边界上';

fs.mkdirSync(OUT, { recursive: true });
function shot(name) {
  return path.join(OUT, name + '.png');
}

(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 }, deviceScaleFactor: 2 });
  const errors = [];
  page.on('pageerror', e => errors.push(String(e)));

  async function openBackend() {
    await page.evaluate(() => { const d = document.querySelector('#collision-backend'); if (d && !d.open) d.open = true; });
    await page.waitForTimeout(300);
  }
  async function visible(loc) {
    await loc.waitFor({ state: 'visible', timeout: 15000 });
  }

  await page.goto(BASE);
  await page.waitForTimeout(1200);

  // ① 碰撞台入口 + 融合工作区（连接）
  await page.locator('[data-nav="collision"]').filter({ visible: true }).first().click();
  await page.waitForTimeout(600);
  await page.locator('#collision-backend summary').click();
  await page.waitForTimeout(1500); // connect + sources 拉取
  await page.evaluate(() => { const d = document.querySelector('#collision-backend'); if (d) d.open = true; });
  await page.screenshot({ path: shot('实拍-01-融合工作区'), fullPage: true });
  console.log('shot 01 融合工作区');

  // ② 快速碰撞模式（空表单）
  await page.locator('[data-fusion="set-mode"][data-mode="quick"]').click();
  await page.waitForTimeout(500);
  await page.screenshot({ path: shot('实拍-02-快速碰撞面板'), fullPage: true });
  console.log('shot 02 快速碰撞面板');

  // ③ 设置页录入模型（真实端点/模型/密钥；密钥只进内存）
  await page.locator('[data-nav="settings"]').filter({ visible: true }).first().click();
  await page.waitForTimeout(400);
  await page.locator('[data-model-access="endpoint"]').fill(ENDPOINT);
  await page.locator('[data-model-access="model"]').fill(MODEL);
  await page.locator('#model-access-key').fill(API_KEY);
  await page.screenshot({ path: shot('实拍-03-模型设置'), fullPage: true });
  await page.locator('[data-action="save-model-access"]').click();
  await page.waitForTimeout(400);
  const accessState = await page.locator('#model-access-state').textContent();
  console.log('model access:', accessState);

  // ④ 回碰撞台，填快速碰撞
  await page.locator('[data-nav="collision"]').filter({ visible: true }).first().click();
  await page.waitForTimeout(800); // 重绘后回到上次模式/状态
  await openBackend();
  if (!(await page.locator('#fusion-quick-a').count())) {
    await page.locator('[data-fusion="set-mode"][data-mode="quick"]').click();
    await page.waitForTimeout(400);
    await openBackend();
  }
  await visible(page.locator('#fusion-quick-a'));
  await page.locator('#fusion-quick-a').fill(A);
  await page.locator('#fusion-quick-b').fill(B);
  await page.locator('#fusion-quick-goal').fill(GOAL);
  await page.locator('#fusion-thinking').selectOption('disabled');
  await page.locator('#fusion-quick-consent').check();
  await page.screenshot({ path: shot('实拍-04-快速碰撞已填'), fullPage: true });
  console.log('shot 04 已填表单');

  // ⑤ 开始碰撞（真实模型，数分钟）
  await page.locator('[data-fusion="quick-run"]').click();
  console.log('碰撞已发出，等待结果（最长 12 分钟）…');
  try {
    await page.locator('.fusion-candidate').first().waitFor({ timeout: 720000 });
    await page.waitForTimeout(1500);
    await page.screenshot({ path: shot('实拍-05-融合结果'), fullPage: true });
    console.log('shot 05 融合结果 ✓');
  } catch (e) {
    await page.screenshot({ path: shot('实拍-05-融合结果-超时'), fullPage: true });
    console.log('结果等待超时：', e.message.split('\n')[0]);
  }

  // ⑥ 物化并自测（对第一个候选）
  await openBackend();
  const mat = page.locator('[data-fusion="materialize"]').first();
  if (await mat.count()) {
    await mat.scrollIntoViewIfNeeded();
    await page.locator('#fusion-materialize-consent').first().check();
    await mat.click();
    console.log('物化已发出，等待 selftest（最长 15 分钟）…');
    try {
      await page.getByText('可运行：').first().waitFor({ timeout: 900000 });
      await page.waitForTimeout(1200);
      await page.locator('.fusion-materialize').first().scrollIntoViewIfNeeded();
      await page.screenshot({ path: shot('实拍-06-物化自测结果'), fullPage: true });
      console.log('shot 06 物化自测 ✓');
    } catch (e) {
      await page.screenshot({ path: shot('实拍-06-物化超时'), fullPage: true });
      console.log('物化等待超时');
    }
  }

  // ⑦ 设置页 + 资料库（通用界面）
  await page.locator('[data-nav="settings"]').filter({ visible: true }).first().click();
  await page.waitForTimeout(400);
  await page.screenshot({ path: shot('实拍-07-设置页'), fullPage: true });
  await page.locator('[data-nav="library"]').filter({ visible: true }).first().click();
  await page.waitForTimeout(500);
  await page.screenshot({ path: shot('实拍-08-资料库'), fullPage: true });
  console.log('shot 07/08 设置页与资料库');

  if (errors.length) console.log('PAGE ERRORS:', errors.slice(0, 5));
  else console.log('全程无页面错误');
  await browser.close();
})().catch(e => { console.error('FATAL', e); process.exit(1); });
