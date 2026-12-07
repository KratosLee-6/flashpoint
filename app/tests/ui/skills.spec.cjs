const {test,expect}=require('@playwright/test');
const {pathToFileURL}=require('node:url');
const path=require('node:path');
const S=require('../../core.js'),K=require('../../skills.js');
const {makeSkill}=require('../skill-fixtures.cjs');
const A=makeSkill('a','collect-evidence'),B=makeSkill('b','write-report','evidence.json','report.md');
const KEY='sparkroom-state-v1';
async function importSkill(page,side,body,{file=false,notes=false}={}){
 await page.getByRole('button',{name:'导入 Skill '+side,exact:true}).click();
 if(file){await page.locator('#skill-file').setInputFiles({name:'SKILL.md',mimeType:'text/markdown',buffer:Buffer.from(body)});await expect(page.locator('#skill-text')).toHaveValue(body)}else await page.locator('#skill-text').fill(body);
 if(notes){await page.locator('.skill-supplement summary').click();await page.locator('#skill-form [name="inputs"]').fill('evidence.json')}
 await page.getByRole('button',{name:'解析并预览'}).click();await expect(page.locator('#skill-save')).toBeEnabled();await page.locator('#skill-save').click();await expect(page.locator('#skill-dialog')).not.toBeVisible();
}
async function records(page){return page.evaluate(key=>JSON.parse(localStorage.getItem(key)).records,KEY)}
async function downloadText(download){const stream=await download.createReadStream(),chunks=[];for await(const chunk of stream)chunks.push(chunk);return Buffer.concat(chunks).toString('utf8')}
test.beforeEach(async({request})=>{await request.post('/__test/control',{data:{version:1,failInstall:false}})});

test('Skill file picker matches both themes and remains keyboard accessible on mobile',async({page})=>{
 await page.goto('/#collision');await page.getByRole('button',{name:'导入 Skill A',exact:true}).click();
 const picker=page.locator('#skill-file');
 for(const theme of ['light','night']){
  await page.evaluate(theme=>document.body.dataset.theme=theme,theme);
  for(const width of [1440,390,320]){
   await page.setViewportSize({width,height:1000});await page.mouse.move(0,0);
   const appearance=await picker.evaluate(input=>{
    const field=getComputedStyle(input),button=getComputedStyle(input,'::file-selector-button');
    return {background:button.backgroundColor,color:button.color,border:button.borderStyle,radius:parseFloat(button.borderRadius),height:parseFloat(button.minHeight),font:button.fontFamily,fieldFont:field.fontFamily,soft:field.getPropertyValue('--soft').trim(),accent:field.getPropertyValue('--accent').trim(),fieldWidth:input.getBoundingClientRect().width,parentWidth:input.parentElement.getBoundingClientRect().width};
   });
   const expected=await page.evaluate(({soft,accent})=>{const probe=document.createElement('span');probe.style.backgroundColor=soft;probe.style.color=accent;document.body.append(probe);const computed=getComputedStyle(probe),colors={background:computed.backgroundColor,color:computed.color};probe.remove();return colors},appearance);
   await expect.poll(()=>picker.evaluate(input=>{const button=getComputedStyle(input,'::file-selector-button');return {background:button.backgroundColor,color:button.color}})).toEqual(expected);
   expect(appearance.border).toBe('none');expect(appearance.radius).toBeGreaterThan(0);expect(appearance.height).toBeGreaterThanOrEqual(44);expect(appearance.font).toBe(appearance.fieldFont);expect(appearance.fieldWidth).toBeLessThanOrEqual(appearance.parentWidth);
   expect(await page.locator('#skill-dialog').evaluate(dialog=>dialog.scrollWidth<=dialog.clientWidth+1)).toBe(true);
   if(width!==320)await page.screenshot({path:path.resolve('.test-workspace',`skill-file-${theme}-${width}.png`),fullPage:true});
  }
 }
 await picker.focus();await page.keyboard.press('Tab');await page.keyboard.press('Shift+Tab');await expect(picker).toBeFocused();expect(await picker.evaluate(input=>getComputedStyle(input).outlineStyle)).toBe('solid');
 const chooserPromise=page.waitForEvent('filechooser');await page.keyboard.press('Enter');const chooser=await chooserPromise;await chooser.setFiles({name:'SKILL.md',mimeType:'text/markdown',buffer:Buffer.from(A.body)});await expect(page.locator('#skill-text')).toHaveValue(A.body);
 await picker.evaluate(input=>input.disabled=true);expect(await picker.evaluate(input=>({opacity:getComputedStyle(input).opacity,cursor:getComputedStyle(input,'::file-selector-button').cursor}))).toEqual({opacity:'0.5',cursor:'default'});
});

test('import two actual Markdown files, compare, export and restore both sources',async({page})=>{
 const errors=[],external=[];page.on('pageerror',e=>errors.push(e.message));page.on('request',r=>{if(/^https?:/.test(r.url())&&!r.url().startsWith('http://127.0.0.1:4329'))external.push(r.url())});
 await page.goto('/#collision');await expect(page.locator('[data-action="collide"]')).toBeDisabled();
 await importSkill(page,'A',A.body,{file:true});await expect(page.locator('[data-action="collide"]')).toBeDisabled();await importSkill(page,'B',B.body,{file:true});
 await page.getByRole('button',{name:'声明初检（离线）',exact:true}).click();await expect(page.locator('.skill-matches')).toContainText('evidence.json');await expect(page.locator('.skill-matches')).toContainText('A L8 ↔ B L6');
 const download=page.waitForEvent('download');await page.getByRole('button',{name:'导出 SKILL.md 草稿'}).click();const draft=await downloadText(await download);expect(draft).toContain('未执行');expect(draft).toContain('name: spark-combination-');expect(draft).toContain('report.md');
 await page.evaluate(()=>window.scrollTo(0,0));await page.screenshot({path:path.resolve('docs/screenshots/r3-real-skill-result.png'),fullPage:true});
 await page.getByRole('button',{name:'保存组合草稿'}).click();const saved=await records(page),result=saved.find(r=>r.kind==='collision');expect(result.parents).toHaveLength(2);expect(result.status).toBe('inbox');expect(result.evidence.executed).toBe(false);expect(saved.filter(K.isSkill)).toHaveLength(2);
 await page.locator('[data-nav="settings"]').first().click();const backupDownload=page.waitForEvent('download');await page.getByRole('button',{name:'导出完整备份',exact:false}).click();const backup=await downloadText(await backupDownload);
 expect(S.readBackup(backup).records.find(r=>r.kind==='collision').parents).toEqual(result.parents);
 await page.locator('#restore-file').setInputFiles({name:'backup.json',mimeType:'application/json',buffer:Buffer.from(backup)});await page.locator('#restore-confirm').check();await page.locator('#restore-apply').click();await page.reload();expect((await records(page)).find(r=>r.kind==='collision').evidence.sources).toEqual(result.evidence.sources);expect(errors).toEqual([]);expect(external).toEqual([]);
});

test('content changes produce different findings; same content is deduplicated',async({page})=>{
 await page.goto('/#collision');await importSkill(page,'A',A.body);await importSkill(page,'B',A.body);expect((await records(page)).filter(K.isSkill)).toHaveLength(1);await expect(page.locator('[data-action="collide"]')).toBeDisabled();
 await importSkill(page,'B',B.body.replaceAll('evidence.json','unrelated.csv'));await page.getByRole('button',{name:'声明初检（离线）',exact:true}).click();await expect(page.locator('.skill-matches')).toContainText('没有同名声明');await expect(page.locator('.collision-result .skill-warnings')).toContainText('需要外部补充');
});

test('import preview, manual declarations and error recovery retain text without partial writes',async({page})=>{
 await page.goto('/#collision');await page.getByRole('button',{name:'导入 Skill A',exact:true}).click();await page.locator('#skill-text').fill('invalid');await page.getByRole('button',{name:'解析并预览'}).click();await expect(page.locator('#skill-error')).toContainText('名称');await expect(page.locator('#skill-save')).toBeDisabled();
 await page.locator('#skill-text').fill('# Minimal\nPurpose only.');await page.getByRole('button',{name:'解析并预览'}).click();await expect(page.locator('#skill-preview')).toContainText('未识别输入');
 await page.locator('.skill-supplement summary').click();await page.locator('#skill-form [name="inputs"]').fill('evidence.json');await expect(page.locator('#skill-save')).toBeDisabled();await page.getByRole('button',{name:'解析并预览'}).click();
 await page.evaluate(()=>{window.originalSet=Storage.prototype.setItem;Storage.prototype.setItem=function(k,v){if(k==='sparkroom-state-v1')throw new DOMException('quota','QuotaExceededError');return window.originalSet.call(this,k,v)}});
 await page.locator('#skill-save').click();await expect(page.locator('#skill-error')).toContainText('保存失败');await expect(page.locator('#skill-dialog')).toBeVisible();await expect(page.locator('#skill-text')).toHaveValue('# Minimal\nPurpose only.');expect(await page.evaluate(key=>localStorage.getItem(key),KEY)).toBeNull();
 await page.evaluate(()=>Storage.prototype.setItem=window.originalSet);await page.locator('#skill-save').click();const source=(await records(page)).find(K.isSkill);expect(source.body).toContain('人工补充');expect(source.evidence.sha256).toBe(K.fingerprint(source.body));
});

test('standalone supports import and two-Skill analysis with browser offline',async({page,context})=>{
 await context.setOffline(true);await page.goto(pathToFileURL(path.resolve('.test-workspace/standalone.html')).href+'#collision');await importSkill(page,'A',A.body);await importSkill(page,'B',B.body);await page.getByRole('button',{name:'声明初检（离线）',exact:true}).click();await expect(page.locator('.skill-matches')).toContainText('evidence.json');await page.getByRole('button',{name:'保存组合草稿'}).click();await page.reload();expect((await records(page)).find(r=>r.kind==='collision').parents).toHaveLength(2);
});

test('source edits create a new version and preserve prior result lineage',async({page})=>{
 await page.goto('/#collision');await importSkill(page,'A',A.body);await importSkill(page,'B',B.body);await page.getByRole('button',{name:'声明初检（离线）',exact:true}).click();await expect(page.locator('.collision-result')).toBeVisible();await page.getByRole('button',{name:'保存组合草稿'}).click();
 const before=await records(page),old=before.find(r=>K.isSkill(r)&&r.title==='collect-evidence');await page.locator('.card-open').filter({hasText:'collect-evidence'}).last().click();await page.getByRole('button',{name:'创建新版本'}).click();await page.locator('#skill-text').fill(A.body.replace('evidence.json','changed.csv'));await page.getByRole('button',{name:'解析并预览'}).click();await page.locator('#skill-save').click();
 const after=await records(page);expect(after.filter(K.isSkill)).toHaveLength(3);expect(after.find(r=>r.id===old.id).body).toBe(A.body);expect(after.find(r=>r.kind==='collision').parents).toContain(old.id);
});

test('closing an import ignores a delayed file reader, and a new session remains editable',async({page})=>{
 await page.goto('/#collision');await page.evaluate(()=>{window.NativeReader=FileReader;window.FileReader=class{readAsText(){window.pendingSkillReader=this}}});await page.getByRole('button',{name:'导入 Skill A',exact:true}).click();await page.locator('#skill-file').setInputFiles({name:'SKILL.md',mimeType:'text/markdown',buffer:Buffer.from(A.body)});await page.keyboard.press('Escape');
 await page.getByRole('button',{name:'导入 Skill B',exact:true}).click();await page.locator('#skill-text').fill(B.body);await page.evaluate(body=>{window.pendingSkillReader.result=body;window.pendingSkillReader.onload()},A.body);await expect(page.locator('#skill-text')).toHaveValue(B.body);await page.getByRole('button',{name:'解析并预览'}).click();await expect(page.locator('#skill-save')).toBeEnabled();
});

test('another tab cannot overwrite an import draft or silently accept stale input',async({page,context})=>{
 await page.goto('/#collision');const other=await context.newPage();await other.goto('/#collision');
 await page.getByRole('button',{name:'导入 Skill A',exact:true}).click();await page.locator('#skill-text').fill(A.body);await page.getByRole('button',{name:'解析并预览'}).click();
 await importSkill(other,'A',B.body);await page.locator('#skill-save').click();await expect(page.locator('#skill-error')).toContainText('另一窗口');await expect(page.locator('#skill-text')).toHaveValue(A.body);expect((await records(page)).filter(K.isSkill)).toHaveLength(1);
 await page.keyboard.press('Escape');await expect(page.locator('#collision-my')).toContainText('write-report');
});

test('file read errors and unsafe text are displayed safely at mobile width',async({page})=>{
 await page.setViewportSize({width:390,height:844});await page.goto('/#collision');await page.getByRole('button',{name:'导入 Skill A',exact:true}).click();
 await page.evaluate(()=>{window.NativeReader=FileReader;window.FileReader=class{readAsText(){this.onerror()}}});await page.locator('#skill-file').setInputFiles({name:'SKILL.md',mimeType:'text/markdown',buffer:Buffer.from(A.body)});await expect(page.locator('#skill-error')).toContainText('读取失败');
 await page.evaluate(()=>window.FileReader=window.NativeReader);const text='# <img src=x onerror="window.injected=1">\n## Inputs\n- evidence.json';await page.locator('#skill-file').setInputFiles({name:'SKILL.md',mimeType:'text/markdown',buffer:Buffer.from(text)});await expect(page.locator('#skill-text')).toHaveValue(text);await page.getByRole('button',{name:'解析并预览'}).click();await expect(page.locator('#skill-preview img')).toHaveCount(0);expect(await page.evaluate(()=>window.injected)).toBeUndefined();expect(await page.locator('#skill-dialog').evaluate(el=>el.scrollWidth<=el.clientWidth+1)).toBe(true);
 await page.evaluate(()=>window.scrollTo(0,0));await page.screenshot({path:path.resolve('docs/screenshots/r3-import-preview-mobile.png'),fullPage:true});await page.keyboard.press('Escape');expect(await page.evaluate(key=>localStorage.getItem(key),KEY)).toBeNull();
});
