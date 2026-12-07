// 干净环境模拟验收（35号文 M1-8 内部模拟机路径）：全新上下文 + file:// 打开
// 分发用离线单文件，覆盖 冷启动/检索/编辑/碰撞(离线初检)/保存持久化/备份恢复 六步。
// 与 server 版 UI 测试互补：本用例证明「双击即用」的分发形态本身是好的。
const {test,expect}=require('@playwright/test');
const path=require('node:path'),{pathToFileURL}=require('node:url');
const {makeSkill}=require('../skill-fixtures.cjs');
const STANDALONE=pathToFileURL(path.resolve(__dirname,'../../闪光点-离线版.html')).href;
const KEY='sparkroom-state-v1';

test('standalone offline file: cold start, search, edit, offline collision, persistence, backup restore',async({browser})=>{
  const context=await browser.newContext();            // 干净 profile = 模拟新机器
  const page=await context.newPage();
  let online=false; page.on('request',r=>{if(/^https?:/.test(r.url())&&!r.url().startsWith('file:'))online=true});
  // ① 冷启动
  await page.goto(STANDALONE);
  await expect(page.getByRole('heading',{level:1})).toBeVisible();
  // ② 检索（合成 seed 的欢迎记录）
  await page.locator('[data-nav="library"]').first().click();
  await page.locator('#library-search').fill('欢迎');
  await page.waitForTimeout(400);
  await expect(page.locator('.spark-card').first()).toBeVisible();
  // ③ 编辑：新建一条记录并保存
  await page.locator('[data-action="new"]').first().click();
  await expect(page.locator('#editor-dialog[open]')).toBeVisible();
  await page.locator('#editor-form [name="title"]').fill('干净机验收记录');
  await page.locator('#editor-form button[type="submit"]').click();
  await page.waitForTimeout(300);
  // ④ 碰撞（离线声明初检）
  await page.locator('[data-nav="collision"]').first().click();
  for(const [side,body] of [['A',makeSkill('a','collect-evidence').body],['B',makeSkill('b','write-report','evidence.json','report.md').body]]){
    await page.getByRole('button',{name:'导入 Skill '+side,exact:true}).click();
    await page.locator('#skill-text').fill(body);
    await page.getByRole('button',{name:'解析并预览'}).click();
    await page.waitForTimeout(300);
    await page.locator('#skill-save').click();
    await page.waitForTimeout(300);
  }
  await page.locator('[data-action="collide"]').click();
  await page.waitForFunction(()=>{const r=document.querySelector('#collision-result');return r&&!r.querySelector('.result-placeholder')},null,{timeout:10000});
  // ⑤ 保存持久化：刷新后记录仍在
  await page.reload();
  await page.locator('[data-nav="library"]').first().click();
  await page.locator('#library-search').fill('干净机验收');
  await page.waitForTimeout(400);
  await expect(page.locator('.spark-card').first()).toBeVisible();
  // ⑥ 备份导出 → 清空 → 导入恢复
  await page.locator('[data-nav="settings"]').first().click();
  const dl=page.waitForEvent('download');
  await page.getByRole('button',{name:/导出完整备份/}).first().click();
  const backup=await dl;
  const stream=await backup.createReadStream();const chunks=[];for await(const c of stream)chunks.push(c);
  const backupJson=Buffer.concat(chunks).toString('utf-8');
  await page.evaluate(k=>localStorage.removeItem(k),KEY);
  await page.reload();
  await page.locator('#restore-file').setInputFiles({name:'backup.json',mimeType:'application/json',buffer:Buffer.from(backupJson)});
  await page.locator('#restore-confirm').check();
  await page.locator('#restore-apply').click();
  await page.waitForTimeout(400);
  await page.locator('[data-nav="library"]').first().click();
  await page.locator('#library-search').fill('干净机验收');
  await page.waitForTimeout(400);
  await expect(page.locator('.spark-card').first()).toBeVisible();
  // 离线铁律：全程无任何 http(s) 外发
  expect(online).toBe(false);
  await context.close();
});
