// Security regression (35号文 M1-2)：恶意标题/正文不得在卡片与详情中执行。
// 背景：2026-09-25 对 app.js/fusion-ui.js 全量插值审计 —— 所有出口均 esc() 或
// 白名单（validateRecord 的 kind 枚举）；markdown 渲染器逐行 escape。
// 本文件把该结论锁进 CI：任何新增的未转义插值路径会让这里变红。
const {test,expect}=require('@playwright/test');
const S=require('../../core.js');
const KEY='sparkroom-state-v1';

const XSS='<img src=x onerror="window.__xss=1">';
const SCRIPT='<script>window.__xss=2</script>';

function maliciousFixture(){
  return S.initial({records:[
    S.makeRecord({id:'xss-note',title:XSS+'恶意标题',body:'# 标题\n'+SCRIPT+'\n正文 '+XSS,project:'Synthetic'}),
  ]});
}
const storedState=()=>JSON.stringify(maliciousFixture());       // localStorage 存 state 本身
const backupFile=()=>Buffer.from(JSON.stringify(S.exportPayload(maliciousFixture()))); // 备份文件带 format 外壳

test('malicious title and body render as text, never execute (storage channel)',async({page})=>{
  await page.addInitScript(({key,value})=>{localStorage.setItem(key,value)},{key:KEY,value:storedState()});
  await page.goto('/');
  await expect(page.locator('.spark-card').first()).toBeVisible();
  expect(await page.evaluate(()=>window.__xss)).toBeUndefined();
  await page.locator('.card-open').first().click();
  await expect(page.locator('#detail-dialog')).toBeVisible();
  expect(await page.evaluate(()=>window.__xss)).toBeUndefined();
  await expect(page.locator('#detail-content h2').first()).toContainText('<img src=x onerror=');
  await expect(page.locator('#detail-content .detail-body')).toContainText('<script>');
});

test('malicious backup import renders as text, never executes (import channel)',async({page})=>{
  await page.goto('/');
  await page.locator('.sound-toggle').click();
  const buffer=backupFile();
  await page.locator('#restore-file').setInputFiles({name:'malicious-backup.json',mimeType:'application/json',buffer});
  await page.locator('#restore-confirm').check();
  await page.locator('#restore-apply').click();
  await expect(page.locator('#restore-dialog')).not.toBeVisible();
  await expect(page.locator('.spark-card').first()).toBeVisible();
  expect(await page.evaluate(()=>window.__xss)).toBeUndefined();
  await page.locator('.card-open').first().click();
  await expect(page.locator('#detail-content h2').first()).toContainText('<img src=x onerror=');
  expect(await page.evaluate(()=>window.__xss)).toBeUndefined();
});
