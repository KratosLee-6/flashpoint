const {test,expect}=require('@playwright/test');
const fs=require('node:fs'),path=require('node:path'),{pathToFileURL}=require('node:url');
const S=require('../../core.js');
const KEY='sparkroom-state-v1',PREVIOUS='sparkroom-before-restore-v1';
const fixture=()=>S.initial({records:[S.makeRecord({id:'restored-note',title:'恢复后的合成资料',body:'Reviewed backup',project:'Synthetic'})]});
const backup=()=>Buffer.from(JSON.stringify(S.exportPayload(fixture())));
async function choose(page,buffer=backup()){await page.locator('#restore-file').setInputFiles({name:'synthetic-backup.json',mimeType:'application/json',buffer})}
async function confirm(page){await page.locator('#restore-confirm').check();await page.locator('#restore-apply').click()}
async function content(download){const stream=await download.createReadStream();const chunks=[];for await(const part of stream)chunks.push(part);return Buffer.concat(chunks).toString('utf8')}
async function ready(page){await page.goto('/');await page.evaluate(()=>navigator.serviceWorker.ready);await expect.poll(()=>page.evaluate(()=>Boolean(navigator.serviceWorker.controller))).toBe(true)}
async function store(page){return page.evaluate(key=>localStorage.getItem(key),KEY)}
test.beforeEach(async({request})=>{await request.post('/__test/control',{data:{version:1,failInstall:false}})});

test('damaged workspace is protected; reviewed restore keeps original raw snapshot',async({page})=>{
 await page.addInitScript(key=>{if(!sessionStorage.getItem('seeded')){localStorage.setItem(key,'{damaged-backup');sessionStorage.setItem('seeded','yes')}},KEY);
 await page.goto('/');await expect(page.getByRole('heading',{name:'先把你的资料保护好'})).toBeVisible();
 await expect(page.locator('.sound-toggle')).toBeDisabled();
 const downloaded=page.waitForEvent('download');await page.getByRole('button',{name:'导出原始数据',exact:true}).click();expect(await content(await downloaded)).toBe('{damaged-backup');
 await choose(page);await expect(page.locator('#restore-summary')).toContainText('1 件资料');await expect(page.locator('#restore-apply')).toBeDisabled();
 await page.getByRole('button',{name:'取消，保留当前资料'}).click();expect(await store(page)).toBe('{damaged-backup');
 await page.reload();expect(await store(page)).toBe('{damaged-backup');
 await choose(page);await confirm(page);await expect(page.locator('#restore-dialog')).not.toBeVisible();
 expect(JSON.parse(await store(page)).records[0].id).toBe('restored-note');
 expect(await page.evaluate(key=>JSON.parse(localStorage.getItem(key)).raw,PREVIOUS)).toBe('{damaged-backup');
 await page.reload();await expect(page.getByRole('heading',{name:'先把你的资料保护好'})).toHaveCount(0);
});

test('invalid file and storage quota preserve current workspace and allow retry',async({page})=>{
 await ready(page);await page.locator('.sound-toggle').click();const original=await store(page);
 await choose(page,Buffer.from('null'));await expect(page.locator('#toast')).toContainText('完整备份');expect(await store(page)).toBe(original);
 await choose(page);await page.locator('#restore-confirm').check();expect(await store(page)).toBe(original);await page.evaluate(()=>{const set=Storage.prototype.setItem;window.originalSet=set;Storage.prototype.setItem=function(k,v){if(k==='sparkroom-before-restore-v1')throw new DOMException('quota','QuotaExceededError');return set.call(this,k,v)}});
 await confirm(page);await expect(page.locator('#restore-error')).toContainText('当前资料未替换');expect(await store(page)).toBe(original);
 await page.evaluate(()=>{Storage.prototype.setItem=window.originalSet});await confirm(page);expect(JSON.parse(await store(page)).records[0].id).toBe('restored-note');
 await page.locator('[data-nav="settings"]').first().click();const download=page.waitForEvent('download');await page.getByRole('button',{name:'导出恢复前快照',exact:true}).click();expect(JSON.parse(await content(await download)).state).toEqual(JSON.parse(original));
});

test('file read failure is visible and reselecting the file succeeds',async({page})=>{
 await ready(page);await page.evaluate(()=>{window.RealReader=FileReader;window.FileReader=class {readAsText(){this.onerror()}}});
 await choose(page);await expect(page.locator('#toast')).toContainText('文件读取失败');expect(await store(page)).toBeNull();
 await page.evaluate(()=>{window.FileReader=window.RealReader});await choose(page);await expect(page.locator('#restore-dialog')).toBeVisible();
});

test('another tab cannot silently invalidate a reviewed replacement',async({page,context})=>{
 await ready(page);await choose(page);
 const other=await context.newPage();await other.goto('/');await other.locator('.sound-toggle').click();
 await expect(page.locator('#toast')).toContainText('另一窗口');const newer=await store(page);
 await confirm(page);await expect(page.locator('#restore-error')).toContainText('另一窗口');expect(await store(page)).toBe(newer);
 await page.getByRole('button',{name:'取消，保留当前资料'}).click();await expect(page.locator('#toast')).toContainText('重新读取');
 await choose(page);await confirm(page);expect(JSON.parse(await store(page)).records[0].id).toBe('restored-note');
});

test('cached PWA cold reopen stays usable offline with no external requests',async({page,context})=>{
 const external=[];context.on('request',r=>{if(/^(https?|wss?):/.test(r.url())&&!r.url().startsWith('http://127.0.0.1:4329'))external.push(r.url())});
 await ready(page);await choose(page);await confirm(page);await page.close();await context.setOffline(true);
 const offline=await context.newPage();await offline.goto('/');await offline.locator('[data-nav="library"]').first().click();await offline.locator('#library-search').fill('恢复后的合成资料');await expect(offline.locator('.spark-card')).toHaveCount(1);
 await offline.locator('[data-action="new"]').first().click();await offline.locator('#editor-form [name="title"]').fill('离线编辑验收');await offline.locator('#editor-form [name="body"]').fill('断网编辑仍可保存。');await offline.locator('#editor-form [type="submit"]').click();await expect(offline.locator('#editor-dialog')).not.toBeVisible();expect(JSON.parse(await store(offline)).records.map(r=>r.title)).toContain('离线编辑验收');
 await offline.locator('[data-nav="settings"]').first().click();const downloaded=offline.waitForEvent('download');await offline.getByRole('button',{name:'导出完整备份',exact:false}).click();const text=await content(await downloaded);
 await choose(offline,Buffer.from(text));await confirm(offline);await offline.reload();expect(JSON.parse(await store(offline)).records.map(r=>r.title)).toContain('离线编辑验收');expect(external).toEqual([]);
});

test('self-contained file opens and restores with browser offline',async({page,context})=>{
 await context.setOffline(true);await page.goto(pathToFileURL(path.resolve('.test-workspace/standalone.html')).href);
 await expect(page.locator('#view')).toContainText('验收资料');await choose(page);await confirm(page);await page.reload();
 expect(JSON.parse(await store(page)).records[0].id).toBe('restored-note');
 const registrations=await page.evaluate(()=>navigator.serviceWorker?.getRegistrations().then(list=>list.length).catch(()=>0)??0);expect(registrations).toBe(0);
});

test('update waits for editing and preserves saved data across activation',async({page,request})=>{
 await ready(page);await choose(page);await confirm(page);const original=await store(page);
 await page.locator('[data-action="new"]').first().click();await page.locator('#editor-form [name="title"]').fill('未保存的草稿');
 await request.post('/__test/control',{data:{version:2}});
 await page.evaluate(async()=>{const reg=await navigator.serviceWorker.ready;await reg.update()});
 await expect(page.locator('#update-banner')).toBeVisible();await page.locator('#apply-update').evaluate(el=>el.click());await expect(page.locator('#toast')).toContainText('请先完成或关闭');await expect(page.locator('#editor-form [name="title"]')).toHaveValue('未保存的草稿');
 // Another window can activate the update; this page must still retain the editor.
 await page.evaluate(async()=>{const reg=await navigator.serviceWorker.ready;reg.waiting.postMessage({type:'ACTIVATE'})});
 await expect(page.locator('#update-message')).toContainText('新版本已启用');await expect(page.locator('#editor-form [name="title"]')).toHaveValue('未保存的草稿');expect(await store(page)).toBe(original);
 await page.locator('[data-close="editor-dialog"]').click();await page.locator('#apply-update').click();await expect(page.locator('#view')).toBeVisible();expect(await store(page)).toBe(original);
});

test('failed cache installation leaves the verified old cache usable offline',async({page,context,request})=>{
 await ready(page);await request.post('/__test/control',{data:{version:3,failInstall:true}});
 await page.evaluate(async()=>{const reg=await navigator.serviceWorker.ready;const finished=new Promise(resolve=>reg.addEventListener('updatefound',()=>{const worker=reg.installing;worker.addEventListener('statechange',()=>{if(worker.state==='redundant')resolve()})},{once:true}));await reg.update();await finished});
 await context.setOffline(true);await page.reload();await expect(page.locator('#view')).toContainText('验收资料');await expect(page.locator('#update-banner')).toBeHidden();
});

test('recovery and preview fit mobile and keyboard cancellation preserves data',async({page})=>{
 await page.setViewportSize({width:390,height:844});await page.addInitScript(key=>localStorage.setItem(key,'{damaged'),KEY);await page.goto('/');
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
 fs.mkdirSync(path.resolve('docs/screenshots'),{recursive:true});await page.screenshot({path:'docs/screenshots/recovery-mobile.png',fullPage:true});
 await choose(page);await expect(page.locator('#restore-heading')).toBeVisible();expect(await page.locator('#restore-dialog').evaluate(el=>el.scrollWidth<=el.clientWidth)).toBe(true);
 await page.screenshot({path:'docs/screenshots/restore-preview-mobile.png',fullPage:true});await page.keyboard.press('Escape');await expect(page.locator('#restore-dialog')).not.toBeVisible();expect(await store(page)).toBe('{damaged');
});

test('completed recovery stays successful when the view cannot refresh',async({page})=>{
 await ready(page);await choose(page);
 await page.evaluate(()=>{window.Spark.stats=()=>{throw Error('Synthetic rendering failure')}});
 await confirm(page);await expect(page.locator('#toast')).toContainText('资料已恢复，但界面刷新失败');
 expect(JSON.parse(await store(page)).records[0].id).toBe('restored-note');
 await page.reload();await expect(page.locator('#view')).toContainText('恢复后的合成资料');
});

test('editor does not steal focus later and failed saving keeps the draft',async({page})=>{
 await ready(page);
 await page.evaluate(()=>{const later=window.setTimeout;window.deferredUI=[];window.setTimeout=(fn,ms,...args)=>{if(ms<100){window.deferredUI.push(()=>fn(...args));return 0}return later(fn,ms,...args)}});
 await page.locator('[data-action="new"]').first().click();
 await page.locator('#editor-form [name="title"]').fill('稳定的标题');await page.locator('#editor-form [name="body"]').fill('保留正文与焦点');
 await page.evaluate(()=>window.deferredUI.forEach(fn=>fn()));await expect(page.locator('#editor-form [name="body"]')).toBeFocused();
 await page.evaluate(()=>{const write=Storage.prototype.setItem;window.originalSet=write;Storage.prototype.setItem=function(k,v){if(k==='sparkroom-state-v1')throw Error('quota');return write.call(this,k,v)}});
 await page.locator('#editor-form [type="submit"]').click();await expect(page.locator('#toast')).toContainText('保存失败');await expect(page.locator('#editor-dialog')).toBeVisible();await expect(page.locator('#editor-form [name="body"]')).toHaveValue('保留正文与焦点');expect(await store(page)).toBeNull();
 await page.evaluate(()=>{Storage.prototype.setItem=window.originalSet});await page.locator('#editor-form [type="submit"]').click();await expect(page.locator('#editor-dialog')).not.toBeVisible();expect(JSON.parse(await store(page)).records[0].title).toBe('稳定的标题');
});
