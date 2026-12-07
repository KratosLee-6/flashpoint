const {test,expect}=require('@playwright/test');
const path=require('node:path');

async function openPackages(page){
  const fixture=await (await page.request.get('/fixture.json')).json();
  await page.goto('/app/#collision');
  await page.getByRole('button',{name:'完整包碰撞（文件夹 / ZIP）',exact:true}).click();
  await expect(page.getByRole('button',{name:'读取完整材料清单',exact:true})).toBeEnabled();
  return fixture;
}

async function choosePackages(page,fixture){
  await page.locator('#fusion-folder-A').setInputFiles(fixture.complete);
  await page.locator('#fusion-zip-B').setInputFiles(fixture.zip);
}

test('complete folder and ZIP selection is explicit, keyboard accessible and only prepares local evidence',async({page})=>{
  await page.addInitScript(()=>{
    window.packageReads=[];const original=FileReader.prototype.readAsDataURL;
    FileReader.prototype.readAsDataURL=function(file){window.packageReads.push(file.name);return original.call(this,file)};
  });
  const fixture=await openPackages(page),calls=[];
  page.on('request',request=>{if(/\/api\/(packages|inventory|documents|run|preflight)$/.test(request.url()))calls.push(request)});
  const picker=page.getByRole('button',{name:'选择文件夹 A',exact:true});await picker.focus();
  const chooserPromise=page.waitForEvent('filechooser');await page.keyboard.press('Enter');await (await chooserPromise).setFiles(fixture.complete);
  await page.locator('#fusion-zip-B').setInputFiles(fixture.zip);
  await expect(page.locator('#fusion-upload-A')).toContainText('complete');await expect(page.locator('#fusion-upload-B')).toContainText('complete.zip');
  await expect(page.locator('#fusion-upload-B')).toContainText('ZIP 材料包');await expect(page.locator('#fusion-upload-A')).toContainText('模型发送需另行确认');
  await expect(page.getByLabel('Skill A 路径',{exact:true})).toBeDisabled();await expect(page.locator('#fusion-goal')).toHaveValue('');
  expect(calls).toHaveLength(0);expect(await page.evaluate(()=>window.packageReads)).toEqual([]);
  for(const width of [593,320]){
    await page.setViewportSize({width,height:698});expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
    await page.locator('.fusion-panel').first().screenshot({path:path.resolve('.test-workspace',`package-selection-${width}.png`),animations:'disabled'});
  }
  const reportPromise=page.waitForResponse(response=>response.url().endsWith('/api/packages'));
  await page.getByRole('button',{name:'读取完整材料清单',exact:true}).click();
  const report=await (await reportPromise).json();expect(report.intent_mode).toBe('explore');expect(calls).toHaveLength(1);
  expect(calls[0].postDataJSON().uploads.A.files.find(file=>file.path==='.env').content).toBeNull();
  expect(await page.evaluate(()=>window.packageReads)).not.toContain('.env');
  await expect(page.getByRole('heading',{name:'材料覆盖与发送选择'})).toBeVisible();
  for(const name of ['scripts/run.py','references/guide.md','templates/card.html','tests/test_feedback.py','requirements.txt']){
    expect(report.packages.A.files.some(file=>file.path===name)).toBe(true);expect(report.packages.B.files.some(file=>file.path===name)).toBe(true);
  }
  await page.getByRole('button',{name:'确认上下文并计算方向',exact:true}).click();
  const previewPromise=page.waitForResponse(response=>response.url().endsWith('/api/preview'));await page.getByRole('button',{name:'查看完整请求',exact:true}).click();
  const wire=JSON.stringify(await (await previewPromise).json());expect(wire).toContain('SYNTHETIC_CODE_MUST_NOT_EXECUTE');expect(wire).not.toContain('SYNTHETIC_PACKAGE_SECRET');expect(wire).toContain('references/absent.md');
  await expect(page.getByRole('button',{name:'发送给模型',exact:true})).toBeDisabled();expect(calls).toHaveLength(1);
  expect(await page.evaluate(()=>localStorage.getItem('sparkroom-state-v1'))).toBeNull();
});

test('a selected folder can be combined with an existing path and changing sources revokes review',async({page})=>{
  const fixture=await openPackages(page);await page.locator('#fusion-folder-A').setInputFiles(fixture.complete);
  await page.getByLabel('Skill B 路径',{exact:true}).fill(fixture.b);
  await page.getByRole('button',{name:'读取完整材料清单',exact:true}).click();await page.getByRole('button',{name:'确认上下文并计算方向',exact:true}).click();
  await page.getByRole('button',{name:'查看完整请求',exact:true}).click();
  await page.getByLabel('我已检查请求内容及端点，允许发送本次材料').check();
  await page.getByLabel('API 密钥（仅本次请求；本机模型可留空）').fill('synthetic-package-test-key');
  await page.locator('#fusion-zip-A').setInputFiles(fixture.zip);
  await expect(page.getByText('完整发送内容 · 含源文件正文',{exact:true})).toHaveCount(0);
  await expect(page.getByRole('button',{name:'发送给模型',exact:true})).toHaveCount(0);await expect(page.locator('#fusion-key')).toHaveCount(0);
  await page.getByRole('button',{name:'改用本机路径 A',exact:true}).click();await expect(page.getByLabel('Skill A 路径',{exact:true})).toBeEnabled();
  await expect(page.locator('#fusion-upload-A')).not.toContainText('complete.zip');await expect(page.getByLabel('Skill B 路径',{exact:true})).toHaveValue(fixture.b);
});

test('broken ZIP and oversized files fail visibly without fallback or model calls',async({page})=>{
  const fixture=await openPackages(page),calls=[];
  page.on('request',request=>{if(/\/api\/(run|preflight)$/.test(request.url()))calls.push(request)});
  await page.locator('#fusion-folder-A').setInputFiles(fixture.complete);await page.locator('#fusion-zip-B').setInputFiles(fixture.broken_zip);
  await page.getByRole('button',{name:'读取完整材料清单',exact:true}).click();await expect(page.locator('.fusion-error')).toContainText('Unreadable ZIP');
  await expect(page.getByRole('heading',{name:'材料覆盖与发送选择'})).toHaveCount(0);
  await page.locator('#fusion-zip-B').setInputFiles({name:'oversized.zip',mimeType:'application/zip',buffer:Buffer.alloc(16*1024*1024+1)});
  await expect(page.locator('.fusion-error')).toContainText('16 MB');await expect(page.locator('#fusion-upload-B')).toContainText('broken.zip');
  await page.locator('#fusion-zip-B').setInputFiles(fixture.zip);await page.getByRole('button',{name:'读取完整材料清单',exact:true}).click();
  await expect(page.getByRole('heading',{name:'材料覆盖与发送选择'})).toBeVisible();expect(calls).toHaveLength(0);
});

test('importing existing source mappings clears file handles but does not read or send anything',async({page})=>{
  const fixture=await openPackages(page);await choosePackages(page,fixture);
  const calls=[];page.on('request',request=>{if(/\/api\/(packages|inventory|run|preflight)$/.test(request.url()))calls.push(request)});
  await page.locator('#fusion-source-map').setInputFiles({name:'sources.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify({a:fixture.a,b:fixture.b}))});
  await expect(page.getByLabel('Skill A 路径',{exact:true})).toBeEnabled();await expect(page.getByLabel('Skill A 路径',{exact:true})).toHaveValue(fixture.a);
  await expect(page.locator('#fusion-upload-A')).not.toContainText('complete');await expect(page.locator('#fusion-upload-B')).not.toContainText('complete.zip');expect(calls).toHaveLength(0);
});

test('old backends do not receive selected file bytes or invent support for complete uploads',async({page})=>{
  await page.route('**/api/session',async route=>{const response=await route.fetch(),body=await response.json();delete body.capabilities.package_uploads;await route.fulfill({response,json:body})});
  const fixture=await openPackages(page);await choosePackages(page,fixture);
  const calls=[];page.on('request',request=>{if(/\/api\/(packages|inventory|run|preflight)$/.test(request.url()))calls.push(request)});
  await page.getByRole('button',{name:'读取完整材料清单',exact:true}).click();
  await expect(page.getByRole('alert')).toContainText('当前本机服务尚不支持文件夹 / ZIP');expect(calls).toHaveLength(0);
});
