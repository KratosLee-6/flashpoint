const {test,expect}=require('@playwright/test');
const fs=require('node:fs');

test.use({serviceWorkers:'block'});
const panel=page=>page.locator('#fusion-reviews');
const action=(page,name)=>panel(page).locator('[data-fusion="review-'+name+'"]');
const originals=page=>panel(page).locator('.fusion-review-response');

async function expanded(page){
  await page.goto('/app/#collision');
  await page.locator('#collision-backend > summary').click();
  await expect(page.locator('#fusion-status')).toContainText('本机服务已连接');
}

async function refreshed(page){
  const responsePromise=page.waitForResponse(response=>new URL(response.url()).pathname==='/api/reviews');
  await action(page,'refresh').focus();
  await page.keyboard.press('Enter');
  const response=await responsePromise;
  expect(response.status()).toBe(200);
  const data=await response.json();
  await expect(action(page,'task')).toHaveCount(6);
  await expect(action(page,'refresh')).toBeFocused();
  return data.experiments[0];
}

async function task(page,identity='A01'){
  const responsePromise=page.waitForResponse(response=>new URL(response.url()).pathname==='/api/reviews/task');
  await panel(page).locator('[data-task="'+identity+'"]').click();
  const response=await responsePromise;
  expect(response.status()).toBe(200);
  await expect(originals(page)).toHaveCount(2);
  return response.json();
}

async function drafted(page){
  await expanded(page);await refreshed(page);const detail=await task(page);
  await page.locator('#review-quote_left').fill((await originals(page).nth(0).textContent()).split('\n')[0]);
  await page.locator('#review-quote_right').fill((await originals(page).nth(1).textContent()).split('\n')[0]);
  await page.locator('#review-reason').fill('Synthetic reviewer: source coverage needs more evidence.');
  return detail;
}

async function validated(page){
  const detail=await drafted(page);
  await page.locator('#review-confirmed').check();
  await action(page,'validate').click();
  await expect(action(page,'save')).toBeVisible();
  return detail;
}

test('explicit evidence reads expose six tasks, seven original arms, rubrics and scoped sources',async({page})=>{
  const calls=[],errors=[];
  page.on('request',request=>{if(new URL(request.url()).pathname.startsWith('/api/'))calls.push(request)});
  page.on('pageerror',error=>errors.push(error.message));
  await expanded(page);
  expect(calls.map(request=>new URL(request.url()).pathname)).toEqual(['/api/session','/api/sources','/api/quota']);
  const descriptor=await refreshed(page);
  expect(descriptor.tasks.filter(item=>!item.fusion_passed_by_model).map(item=>item.id)).toEqual(['A01','A05']);
  await expect(panel(page)).toContainText('融合模型判未过');
  const detail=await task(page);
  expect(detail.value_verified).toBe(false);expect(detail.human_reviewed).toBe(false);
  expect(detail.zip_sha256).toBe(descriptor.zip_sha256);
  await expect(page.locator('#review-left option')).toHaveCount(7);
  await expect(page.locator('#review-right option')).toHaveCount(7);
  for(const side of ['left','right']){
    const chosen=detail.runs.find(row=>row.id===detail.runs.find(row=>row.arm===(side==='left'?'fusion':'A_only')).id);
    await expect(originals(page).nth(side==='left'?0:1)).toHaveText(chosen.response);
  }
  await panel(page).getByText('预先定义的观察项与失败条件',{exact:true}).click();
  await expect(panel(page)).toContainText('Identify observed evidence');
  await panel(page).getByText('冻结评分规则',{exact:true}).click();
  await expect(panel(page)).toContainText('Five dimensions; frozen before fixture responses.');
  await panel(page).locator('.fusion-review-sources summary').click();
  await expect(panel(page).locator('.fusion-review-sources')).toContainText('2: <img');
  const modelOnly=detail.runs.find(row=>row.arm==='model_only');
  await page.locator('#review-right').selectOption(modelOnly.id);
  const right=panel(page).locator('.fusion-review-answer').nth(1);
  await right.getByText('该组实际提供的文件及指纹',{exact:true}).click();
  await expect(right.locator('details').filter({has:page.getByText('该组实际提供的文件及指纹',{exact:true})}).locator('pre')).toHaveText('[]');
  await expect(panel(page).locator('img,svg,script')).toHaveCount(0);
  expect(await page.evaluate(()=>window.reviewXss)).toBeUndefined();
  expect(await page.evaluate(()=>JSON.stringify([localStorage,sessionStorage]))).not.toContain('Synthetic original');
  await page.getByLabel('偏好或限制（选填）').fill('Synthetic new package preference');
  await expect(originals(page)).toHaveCount(2);
  await page.locator('#desktop-nav [data-nav="home"]').click();
  await page.locator('#desktop-nav [data-nav="collision"]').click();
  await expect(originals(page)).toHaveCount(2);
  expect(calls.map(request=>new URL(request.url()).pathname)).toEqual(['/api/session','/api/sources','/api/quota','/api/reviews','/api/reviews/task']);
  for(const request of calls.slice(1))expect(request.headers()['x-spark-token']).toBeTruthy();
  expect(errors).toEqual([]);
});

test('confirmation and exact quotes are mandatory; unsaved notes cannot switch evidence',async({page})=>{
  await drafted(page);
  await expect(action(page,'refresh')).toBeDisabled();
  await expect(panel(page).locator('[data-task="A02"]')).toBeDisabled();
  await expect(page.locator('#review-left')).toBeDisabled();
  await action(page,'validate').click();
  await expect(panel(page).getByRole('alert')).toContainText('勾选确认');
  await expect(action(page,'save')).toHaveCount(0);
  await page.locator('#review-confirmed').check();
  await page.locator('#review-quote_right').fill('Invented source quotation');
  await action(page,'validate').click();
  await expect(panel(page).getByRole('alert')).toContainText('右侧引文');
  await expect(action(page,'export')).toHaveCount(0);
  await expect(page.locator('#review-reason')).toHaveValue('Synthetic reviewer: source coverage needs more evidence.');
  await page.getByLabel('偏好或限制（选填）').fill('Synthetic material edit');
  await expect(page.locator('#review-quote_right')).toHaveValue('Invented source quotation');
  await action(page,'discard').click();
  await expect(page.locator('#review-reason')).toHaveValue('');
  await expect(action(page,'refresh')).toBeEnabled();
  await task(page,'A02');
  await expect(panel(page).getByRole('heading',{name:'A02 · Synthetic task 2',exact:true})).toBeVisible();
});

test('a separately exported and saved opinion preserves frozen hashes and never becomes acceptance',async({page})=>{
  const calls=[];
  page.on('request',request=>{if(new URL(request.url()).pathname.startsWith('/api/'))calls.push(new URL(request.url()).pathname)});
  const detail=await validated(page);
  const downloadPromise=page.waitForEvent('download');
  await action(page,'export').click();
  const download=await downloadPromise;
  expect(download.suggestedFilename()).toBe('fusion-review-A01.json');
  const note=JSON.parse(fs.readFileSync(await download.path(),'utf8'));
  expect(note.artifact_id).toBe(detail.id);expect(note.evidence_sha256).toBe(detail.evidence_sha256);
  expect(note.zip_sha256).toBe(detail.zip_sha256);expect(note.protocol_sha256).toBe(detail.protocol_sha256);
  expect(note.human_acceptance).toBe(false);expect(note.value_verified).toBe(false);
  expect(note.reviewer_type).toBe('user_entered_not_identity_verified');
  expect(note.scope).toBe('one_task_two_answers');expect(note.quotes).toHaveLength(2);
  expect(note.quotes.map(row=>row.arm)).toEqual(['fusion','A_only']);
  await action(page,'save').click();
  await expect(action(page,'save')).toBeDisabled();
  const records=await page.evaluate(()=>JSON.parse(localStorage.getItem('sparkroom-state-v1')).records);
  const saved=records.filter(row=>row.evidence?.type==='fusion-review-note');
  expect(saved).toHaveLength(1);expect(JSON.parse(saved[0].body)).toEqual(note);
  expect(saved[0].evidence.value_verified).toBe(false);
  await page.locator('#review-reason').fill('Synthetic amended opinion, not yet saved.');
  await expect(panel(page).locator('#review-receipt')).toHaveCount(0);
  await expect(panel(page).locator('#review-status')).toContainText('意见已修改，请重新核对引文');
  await expect(action(page,'refresh')).toBeDisabled();
  await page.locator('#desktop-nav [data-nav="library"]').click();
  await expect(page.getByRole('button',{name:'人工审查 · A01',exact:true})).toBeVisible();
  await page.reload();
  await expect(page.getByRole('button',{name:'人工审查 · A01',exact:true})).toBeVisible();
  expect(calls.filter(path=>path!=='/api/session'&&path!=='/api/sources'&&path!=='/api/quota')).toEqual(['/api/reviews','/api/reviews/task','/api/reviews/note']);
});

test('offline or rejected evidence clears stale results and never invents a review receipt',async({page})=>{
  await validated(page);
  await page.route('**/api/reviews/note',route=>route.fulfill({status:400,contentType:'application/json',body:JSON.stringify({error:'证据报告已变化 <img src=x onerror="window.reviewXss=2">'})}));
  await action(page,'validate').click();
  await expect(panel(page).getByRole('alert')).toContainText('证据报告已变化 <img');
  await expect(action(page,'save')).toHaveCount(0);
  await expect(panel(page).locator('#review-status')).toContainText('本次操作未完成');
  await action(page,'discard').click();
  await page.route('**/api/reviews',route=>route.abort('internetdisconnected'));
  await action(page,'refresh').click();
  await expect(panel(page).getByRole('alert')).toBeVisible();
  await expect(originals(page)).toHaveCount(0);
  await expect(action(page,'task')).toHaveCount(0);
  await expect(action(page,'refresh')).toBeFocused();
  await expect(panel(page).locator('img')).toHaveCount(0);
  expect(await page.evaluate(()=>window.reviewXss)).toBeUndefined();
});

test('storage failure cannot mark the opinion saved and leaves export available',async({page})=>{
  await validated(page);
  await page.evaluate(()=>{Storage.prototype.setItem=function(){throw new DOMException('Synthetic storage quota failure','QuotaExceededError')}});
  await action(page,'save').click();
  await expect(panel(page).getByRole('alert')).toBeVisible();
  await expect(action(page,'save')).toBeEnabled();
  await expect(action(page,'export')).toBeEnabled();
  expect(await page.evaluate(()=>localStorage.getItem('sparkroom-state-v1'))).toBeNull();
});

test('desktop comparison and mobile source windows stay readable and inert',async({page})=>{
  await expanded(page);await refreshed(page);await task(page);
  await panel(page).locator('.fusion-review-columns').screenshot({path:test.info().outputPath('review-pair-desktop.png'),animations:'disabled'});
  await page.setViewportSize({width:390,height:844});
  await panel(page).locator('.fusion-review-sources summary').click();
  await panel(page).locator('.fusion-review-sources').scrollIntoViewIfNeeded();
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
  const left=await panel(page).locator('.fusion-review-answer').nth(0).boundingBox();
  const right=await panel(page).locator('.fusion-review-answer').nth(1).boundingBox();
  expect(right.y).toBeGreaterThan(left.y+left.height);
  await page.screenshot({path:test.info().outputPath('review-sources-mobile.png'),animations:'disabled'});
  await expect(panel(page).locator('img,svg,script')).toHaveCount(0);
});

test('old services do not expose a working review action or make unknown requests',async({page})=>{
  const calls=[];
  await page.route('**/api/session',async route=>{
    const response=await route.fetch(),body=await response.json();
    delete body.capabilities.evidence_reviews;
    await route.fulfill({response,json:body});
  });
  page.on('request',request=>{if(new URL(request.url()).pathname.startsWith('/api/reviews'))calls.push(request)});
  await expanded(page);
  await expect(panel(page)).toContainText('当前本机服务版本不支持逐题证据');
  await expect(action(page,'refresh')).toBeDisabled();
  expect(calls).toEqual([]);
});
