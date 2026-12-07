const {test,expect}=require('@playwright/test');
const fs=require('node:fs'),crypto=require('node:crypto');

test.use({serviceWorkers:'block'});
const artifactId='synthetic-skill-v0-1-0';
const panel=page=>page.locator('#fusion-downloads');
const artifact=page=>panel(page).locator(`[data-deliverable-id="${artifactId}"]`);

async function expanded(page){
  await page.goto('/app/#collision');
  await page.locator('#collision-backend > summary').click();
  await expect(page.locator('#fusion-status')).toContainText('本机服务已连接');
}

async function refreshed(page){
  const responsePromise=page.waitForResponse(response=>new URL(response.url()).pathname==='/api/deliverables');
  const trigger=panel(page).getByRole('button',{name:'刷新可下载 Skill',exact:true});
  await trigger.focus();
  await page.keyboard.press('Enter');
  const response=await responsePromise;
  expect(response.status()).toBe(200);
  const data=await response.json();
  await expect(panel(page).locator('.fusion-deliverable')).toHaveCount(data.deliverables.length);
  await expect(trigger).toBeFocused();
  return data;
}

test('only explicit refresh lists authenticated descriptors; no automatic or model requests',async({page})=>{
  const calls=[];
  page.on('request',request=>{if(new URL(request.url()).pathname.startsWith('/api/'))calls.push(request)});
  await page.goto('/app/#collision');
  await expect(page.locator('#collision-backend')).not.toHaveAttribute('open','');
  await page.locator('#desktop-nav [data-nav="home"]').click();
  await page.locator('#desktop-nav [data-nav="collision"]').click();
  expect(calls).toEqual([]);
  await page.locator('#collision-backend > summary').click();
  await expect(page.locator('#fusion-status')).toContainText('本机服务已连接');
  expect(calls.map(request=>new URL(request.url()).pathname)).toEqual(['/api/session','/api/sources','/api/quota']);
  await expect(panel(page).getByRole('heading',{name:'本地已构建的实验 Skill',exact:true})).toBeVisible();
  await expect(panel(page)).toContainText('不会自动编译或打包当前候选');
  await expect(panel(page)).toContainText('AI 独立审查不等于人工验证');
  await expect(panel(page).getByRole('button',{name:'下载 Skill ZIP',exact:true})).toHaveCount(0);
  const data=await refreshed(page);
  expect(data.deliverables).toHaveLength(2);
  expect(data.invalid_count).toBe(1);
  expect(data.deliverables.every(item=>item.integrity_checked&&!item.value_verified&&!item.evidence.human_reviewed)).toBe(true);
  expect(data.deliverables.every(item=>!Object.hasOwn(item,'files'))).toBe(true);
  expect(JSON.stringify(data)).not.toContain('SYNTHETIC_EVIDENCE_BODY_NOT_A_DESCRIPTOR');
  const request=calls.at(-1);
  expect(request.method()).toBe('POST');
  expect(request.postDataJSON()).toEqual({});
  expect(request.headers()['x-spark-token']).toBeTruthy();
  await expect(panel(page)).toContainText('1 项未通过');
  await expect(panel(page)).toContainText('不是候选方案的 JSON 导出');
  await expect(panel(page).getByRole('button',{name:'导出方案 JSON',exact:true})).toHaveCount(0);
  await page.getByLabel('偏好或限制（选填）').fill('Synthetic changed goal');
  await expect(panel(page).locator('.fusion-deliverable')).toHaveCount(2);
  await page.locator('#desktop-nav [data-nav="home"]').click();
  await page.locator('#desktop-nav [data-nav="collision"]').click();
  expect(calls.map(request=>new URL(request.url()).pathname)).toEqual(['/api/session','/api/sources','/api/quota','/api/deliverables']);
});

test('ZIP and separate evidence are authenticated byte downloads, not proposal exports',async({page})=>{
  const calls=[],errors=[];
  page.on('request',request=>{if(new URL(request.url()).pathname.startsWith('/api/'))calls.push(request)});
  page.on('pageerror',error=>errors.push(error.message));
  await expanded(page);
  const data=await refreshed(page),descriptor=data.deliverables.find(item=>item.id===artifactId);
  await expect(artifact(page).locator('.fusion-fingerprint')).toHaveText('SHA-256 '+descriptor.sha256);
  await expect(artifact(page)).toContainText(descriptor.size_bytes.toLocaleString()+' 字节');
  for(const evidence of [false,true]){
    const trigger=artifact(page).getByRole('button',{name:evidence?'下载证据 JSON':'下载 Skill ZIP',exact:true});
    const downloadPromise=page.waitForEvent('download');
    await trigger.click();
    const download=await downloadPromise;
    expect(download.suggestedFilename()).toBe(artifactId+(evidence?'-evidence.json':'.zip'));
    const bytes=fs.readFileSync(await download.path());
    if(evidence){
      const report=JSON.parse(bytes.toString('utf8'));
      expect(report.marker).toBe('SYNTHETIC_EVIDENCE_BODY_NOT_A_DESCRIPTOR');
      expect(report.human_reviewed).toBe(false);
      expect(report.value_verified).toBe(false);
      expect(report.note).toContain('<img');
    }else{
      expect(bytes.length).toBe(descriptor.size_bytes);
      expect(crypto.createHash('sha256').update(bytes).digest('hex')).toBe(descriptor.sha256);
      expect(bytes.subarray(0,4).equals(Buffer.from([80,75,3,4]))).toBe(true);
      expect(bytes.includes(Buffer.from('synthetic-skill/SKILL.md'))).toBe(true);
      expect(bytes.includes(Buffer.from(artifactId+'-evidence.json'))).toBe(false);
    }
    await expect(trigger).toBeFocused();
    expect(calls.at(-1).method()).toBe('POST');
    expect(calls.at(-1).postDataJSON()).toEqual({id:artifactId});
    expect(calls.at(-1).headers()['x-spark-token']).toBeTruthy();
  }
  await expect(panel(page).locator('img,svg,script')).toHaveCount(0);
  expect(await page.evaluate(()=>window.deliverableXss)).toBeUndefined();
  const storage=await page.evaluate(()=>JSON.stringify([localStorage,sessionStorage]));
  expect(storage).not.toContain('SYNTHETIC_EVIDENCE_BODY_NOT_A_DESCRIPTOR');
  expect(storage).not.toContain(descriptor.sha256);
  expect(calls.map(request=>new URL(request.url()).pathname)).toEqual([
    '/api/session','/api/sources','/api/quota','/api/deliverables','/api/deliverables/download','/api/deliverables/evidence']);
  expect(errors).toEqual([]);
});

test('metadata stays inert text, smoke labels stay unverified, mobile has no overflow',async({page})=>{
  await expanded(page);
  await refreshed(page);
  await expect(artifact(page).getByRole('heading',{name:'Synthetic <img src=x onerror="window.deliverableXss=1"> Skill',exact:true})).toBeVisible();
  await expect(artifact(page)).toContainText('<script>window.deliverableXss=2</script>');
  await expect(artifact(page).locator('.fusion-workflow li')).toHaveText([
    'Synthetic <svg onload="window.deliverableXss=3"> source','Return a sourced observation']);
  await expect(artifact(page)).toContainText('<a href="javascript:alert(1)">limitation</a>');
  await expect(panel(page).locator('img,svg,script,a')).toHaveCount(0);
  const comparison=artifact(page).getByRole('table',{name:'独立模型辅助审阅（非人审）'});
  await expect(comparison.getByRole('row')).toHaveCount(8);
  await expect(comparison.locator('tbody th')).toHaveText(['仅 A','仅 B','机械拼接','仅模型','融合 Skill','融合 · 移除 A','融合 · 移除 B']);
  await expect(comparison.locator('tbody tr').last()).toContainText('6 / 6');
  await expect(comparison.locator('tbody tr').last()).toContainText('30 / 30');
  await expect(artifact(page).locator('.fusion-evidence-conclusion')).toHaveText('Synthetic AI review is not human verification.');
  const noReport=panel(page).locator('[data-deliverable-id="synthetic-no-evidence"]');
  await expect(noReport).toContainText('冒烟记录（非收益验证）');
  await expect(noReport).toContainText('尚未证明融合收益');
  await expect(noReport).toContainText('AI 独立审查不等于人工验证');
  await expect(noReport.getByRole('button',{name:'下载证据 JSON',exact:true})).toHaveCount(0);
  await expect(noReport.getByRole('button',{name:'下载 Skill ZIP',exact:true})).toBeEnabled();
  await page.setViewportSize({width:390,height:844});
  await artifact(page).scrollIntoViewIfNeeded();
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
  expect(await page.evaluate(()=>window.deliverableXss)).toBeUndefined();
});

test('offline refresh clears stale downloads, reports error and restores keyboard focus',async({page})=>{
  await expanded(page);
  await refreshed(page);
  let attempts=0;
  await page.route('**/api/deliverables',route=>{attempts++;return route.abort('internetdisconnected')});
  const trigger=panel(page).getByRole('button',{name:'刷新可下载 Skill',exact:true});
  await trigger.click();
  await expect(panel(page).getByRole('alert')).toContainText('无法连接本机下载服务');
  await expect(panel(page).getByRole('button',{name:'下载 Skill ZIP',exact:true})).toHaveCount(0);
  await expect(trigger).toBeFocused();
  expect(attempts).toBe(1);
});

test('expired authorization and HTML-like errors never create downloads or unsafe DOM',async({page})=>{
  await expanded(page);
  await refreshed(page);
  const downloads=[];
  page.on('download',download=>downloads.push(download));
  await page.route('**/api/deliverables/download',route=>route.fulfill({status:403,contentType:'application/json',body:JSON.stringify({error:'Session expired <img src=x onerror="window.deliverableXss=4">'})}));
  await artifact(page).getByRole('button',{name:'下载 Skill ZIP',exact:true}).click();
  await expect(panel(page).getByRole('alert')).toContainText('Session expired <img');
  await expect(panel(page).locator('img')).toHaveCount(0);
  await expect(panel(page).getByRole('button',{name:'下载 Skill ZIP',exact:true})).toHaveCount(0);
  await expect(page.locator('#fusion-download-status')).toBeFocused();
  expect(downloads).toEqual([]);
  expect(await page.evaluate(()=>window.deliverableXss)).toBeUndefined();
});

test('downloaded bytes must match the displayed backend digest even with matching headers',async({page})=>{
  await expanded(page);
  await refreshed(page);
  const downloads=[];
  page.on('download',download=>downloads.push(download));
  await page.route('**/api/deliverables/download',async route=>{
    const response=await route.fetch(),bytes=Buffer.from(await response.body());
    bytes[0]^=1;
    await route.fulfill({response,body:bytes});
  });
  await artifact(page).getByRole('button',{name:'下载 Skill ZIP',exact:true}).click();
  await expect(panel(page).getByRole('alert')).toContainText('ZIP 指纹不一致');
  expect(downloads).toEqual([]);
});

test('offline ZIP download fails without a fake export or retry',async({page})=>{
  await expanded(page);
  await refreshed(page);
  const downloads=[];let attempts=0;
  page.on('download',download=>downloads.push(download));
  await page.route('**/api/deliverables/download',route=>{attempts++;return route.abort('internetdisconnected')});
  await artifact(page).getByRole('button',{name:'下载 Skill ZIP',exact:true}).click();
  await expect(panel(page).getByRole('alert')).toContainText('无法连接本机下载服务');
  await expect(page.locator('#fusion-download-status')).toBeFocused();
  expect(downloads).toEqual([]);
  expect(attempts).toBe(1);
});

test('non-local pages cannot request the download API',async({page})=>{
  const calls=[];
  page.on('request',request=>{if(new URL(request.url()).pathname.startsWith('/api/'))calls.push(request.url())});
  await page.route('http://localhost:4330/**',async route=>{
    const response=await page.request.get(route.request().url().replace('localhost','127.0.0.1'));
    await route.fulfill({response});
  });
  await page.goto('http://localhost:4330/app/#collision');
  await page.locator('#collision-backend > summary').click();
  await panel(page).getByRole('button',{name:'刷新可下载 Skill',exact:true}).click();
  await expect(panel(page).getByRole('alert')).toContainText('离线版或非本机页面不能读取交付物');
  await expect(panel(page)).toContainText('AI 独立审查不等于人工验证');
  expect(calls).toEqual([]);
});
