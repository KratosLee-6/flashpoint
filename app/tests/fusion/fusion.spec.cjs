const {test,expect}=require('@playwright/test');
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');
const evidenceDir=process.env.SPARK_FUSION_EVIDENCE_DIR?path.resolve(process.env.SPARK_FUSION_EVIDENCE_DIR):path.resolve(__dirname,'../../test-results/fusion-evidence');
async function captureEvidence(target,name){
  fs.mkdirSync(evidenceDir,{recursive:true});
  const page=target.page?target.page():target,originalViewport=page.viewportSize();
  const bounds=target.boundingBox?await target.boundingBox():null;
  const enlarged=Boolean(bounds&&originalViewport&&bounds.height+180>originalViewport.height);
  if(enlarged)await page.setViewportSize({width:originalViewport.width,height:Math.ceil(bounds.height)+180});
  if(target.scrollIntoViewIfNeeded)await target.evaluate(el=>window.scrollTo({top:window.scrollY+el.getBoundingClientRect().top-96,behavior:'instant'}));
  await target.screenshot({path:path.join(evidenceDir,name),animations:'disabled'});
  const png=fs.readFileSync(path.join(evidenceDir,name));
  const manifestPath=path.join(evidenceDir,'manifest.json');
  const previous=fs.existsSync(manifestPath)?JSON.parse(fs.readFileSync(manifestPath,'utf8')):{};
  const sha=bytes=>crypto.createHash('sha256').update(bytes).digest('hex');
  const screenshot={file:name,width:png.readUInt32BE(16),height:png.readUInt32BE(20),sha256:sha(png),
    captured_at:new Date().toISOString(),test:test.info().title,viewport:page.viewportSize()};
  const manifest={content:'Synthetic fixtures and local mock model only; no customer sources',
    capture:'Real browser screenshots; desktop viewport enlarged to fit panels before locator crops; viewport on mobile; no pixel editing',
    playwright:require('@playwright/test/package.json').version,browser:page.context().browser().version(),
    platform:process.platform,node:process.version,ci_commit:process.env.GITHUB_SHA||null,
    sources:Object.fromEntries([['app/fusion-ui.js',path.resolve(__dirname,'../../fusion-ui.js')],
      ['app/tests/fusion/fusion.spec.cjs',__filename],['app/tests/fusion/host.py',path.join(__dirname,'host.py')]]
      .map(([name,file])=>[name,sha(fs.readFileSync(file))])),
    screenshots:[...(previous.screenshots||[]).filter(item=>item.file!==name),screenshot].sort((a,b)=>a.file.localeCompare(b.file))};
  fs.writeFileSync(manifestPath,JSON.stringify(manifest,null,2)+'\n');
  if(enlarged)await page.setViewportSize(originalViewport);
}
async function prepared(page,goal='帮助成人学习者通过图解反馈理解练习错误并复练。'){
  const fixture=await (await page.request.get('/fixture.json')).json();
  await page.goto('/app/#fusion');
  await expect(page.getByRole('button',{name:'读取完整材料清单',exact:true})).toBeEnabled();
  await page.getByLabel('Skill A 路径',{exact:true}).fill(fixture.a);
  await page.getByLabel('Skill B 路径',{exact:true}).fill(fixture.b);
  await page.getByLabel('B 的关联资源（可选）',{exact:true}).fill('shared = '+fixture.shared);
  await page.getByLabel('偏好或限制（选填）').fill(goal);
  await page.getByRole('button',{name:'读取完整材料清单',exact:true}).click();
  await expect(page.getByRole('heading',{name:'材料覆盖与发送选择'})).toBeVisible();
  await page.getByRole('button',{name:'确认上下文并计算方向',exact:true}).click();
  await expect(page.getByRole('heading',{name:'先找到值得探索的方向'})).toBeVisible();
  return fixture;
}
async function ready(page,model='synthetic',goal){
  const fixture=await prepared(page,goal);
  await page.getByLabel('模型端点',{exact:true}).fill(fixture.endpoint);
  await page.getByLabel('模型名',{exact:true}).fill(model);
  await page.getByLabel('API 密钥（仅本次请求；本机模型可留空）').fill('synthetic-secret-never-persist');
  await page.getByLabel('我同意连接检查可能产生供应商费用',{exact:true}).check();
  await page.getByRole('button',{name:'检查模型连接',exact:true}).click();
  await expect(page.locator('.fusion-probe [role="status"]')).toContainText('基础 JSON 检查通过');
  await page.getByLabel('API 密钥（仅本次请求；本机模型可留空）').fill('synthetic-secret-never-persist');
  await expect(page.getByRole('button',{name:'发送给模型',exact:true})).toBeDisabled();
  await page.getByRole('button',{name:'查看完整请求',exact:true}).click();
  await expect(page.getByText('完整发送内容 · 含源文件正文',{exact:true})).toBeVisible();
  await page.getByLabel('我已检查请求内容及端点，允许发送本次材料').check();
  await page.getByLabel('我已核对供应商计费，接受本次模型请求费用（未设置费用上限）',{exact:true}).check();
}

test('contract-shaped failure auto-retries once and stops on non-contract failure',async({page})=>{
  await ready(page);
  let runs=0,jobCalls=0;
  await page.route('**/api/run',route=>{
    runs++;
    // 产品契约：run 响应必须回显 request_id（客户端 state.job===j2.id 防串台检查）
    const req=route.request().postDataJSON();
    route.fulfill({status:200,contentType:'application/json',body:JSON.stringify({id:req.request_id,status:'running'})});
  });
  await page.route('**/api/job',route=>{
    jobCalls++;
    if(jobCalls===1){
      // 契约形状类失败（服务端 is_contract_failure 会标 retry_contract=true）
      route.fulfill({status:200,contentType:'application/json',body:JSON.stringify({id:'job-1',status:'failed',error:'independent_new_skill must claim independent_usable',retry_contract:true})});
    }else{
      // 重试后非契约失败 → 停止（不再第三次）
      route.fulfill({status:200,contentType:'application/json',body:JSON.stringify({id:'job-2',status:'failed',error:'provider quota exhausted',retry_contract:false})});
    }
  });
  await page.getByRole('button',{name:'发送给模型',exact:true}).click();
  await expect(page.locator('.fusion-status')).toContainText('自动重试已发出（1/2）',{timeout:10000});
  await page.waitForTimeout(3000);
  await expect(page.locator('.fusion-error')).toContainText('provider quota exhausted',{timeout:10000});
  expect(runs).toBe(2);
  // 密钥不落盘（该流程无保存动作，localStorage 可为 null——null 同样不含密钥）
  const stored=await page.evaluate(()=>localStorage.getItem('sparkroom-state-v1'));
  expect(stored===null||!stored.includes('synthetic-secret-never-persist')).toBe(true);
});
test('non-contract failure never auto-retries',async({page})=>{
  await ready(page);
  let runs=0;
  await page.route('**/api/run',route=>{
    runs++;
    route.fulfill({status:200,contentType:'application/json',body:JSON.stringify({id:'job-x',status:'running'})});
  });
  await page.route('**/api/job',route=>{
    route.fulfill({status:200,contentType:'application/json',body:JSON.stringify({id:'job-x',status:'failed',error:'provider quota exhausted',retry_contract:false})});
  });
  await page.getByRole('button',{name:'发送给模型',exact:true}).click();
  await expect(page.locator('.fusion-error')).toContainText('provider quota exhausted',{timeout:10000});
  expect(runs).toBe(1);
});
test('complete package-to-model flow saves a reviewed proposal and exports JSON without credentials',async({page})=>{
  const errors=[];page.on('pageerror',e=>errors.push(e.message));
  await ready(page);
  await captureEvidence(page.getByRole('heading',{name:'先找到值得探索的方向'}).locator('..'),'directions-desktop.png');
  await captureEvidence(page.getByRole('heading',{name:'后端分析服务 · 辅助生成 Skill 方案'}).locator('..'),'model-review-desktop.png');
  await page.getByRole('button',{name:'发送给模型',exact:true}).click();
  await expect(page.getByRole('heading',{name:'融合后的 Skill 方案 · 待验证'})).toBeVisible();
  await expect(page.locator('#fusion-key')).toHaveValue('');
  await page.getByRole('button',{name:'保存方案到成品库',exact:true}).click();
  await expect(page.getByRole('button',{name:'已保存到成品库',exact:true})).toBeDisabled();
  const stored=await page.evaluate(()=>localStorage.getItem('sparkroom-state-v1'));
  expect(stored).toContain('fusion-proposal');expect(stored).not.toContain('synthetic-secret');
  const downloadPromise=page.waitForEvent('download');
  await page.getByRole('button',{name:'导出方案 JSON'}).click();
  const download=await downloadPromise,downloadPath=await download.path();
  const result=JSON.parse(fs.readFileSync(downloadPath,'utf8'));
  expect(result.value_verified).toBe(false);expect(result.result.candidates).toHaveLength(3);
  await page.getByRole('heading',{name:'融合后的 Skill 方案 · 待验证'}).scrollIntoViewIfNeeded();
  await page.setViewportSize({width:1440,height:1500});
  await captureEvidence(page.locator('.fusion-panel').filter({has:page.getByRole('heading',{name:'融合后的 Skill 方案 · 待验证',exact:true})}),'proposals-desktop.png');
  await page.setViewportSize({width:1440,height:1000});
  await page.locator('#desktop-nav [data-nav="library"]').click();
  await expect(page.getByRole('button',{name:'Skill 融合 · A learning experiment',exact:true})).toBeVisible();
  await page.reload();
  await expect(page.getByRole('button',{name:'Skill 融合 · A learning experiment',exact:true})).toBeVisible();
  expect(errors).toEqual([]);
});
test('editing materials discards stale preview; endpoint edits revoke send consent',async({page})=>{
  await ready(page);
  await page.getByLabel('模型名',{exact:true}).fill('another');
  await expect(page.getByRole('button',{name:'发送给模型',exact:true})).toBeDisabled();
  await page.getByLabel('偏好或限制（选填）').fill('新的任务目标');
  await expect(page.getByRole('button',{name:'发送给模型',exact:true})).toHaveCount(0);
  await expect(page.getByRole('heading',{name:'先找到值得探索的方向'})).toHaveCount(0);
});
test('free exploration reaches candidates and exports an explicit empty preference after consent',async({page})=>{
  const previewPromise=page.waitForResponse(response=>response.url().endsWith('/api/preview'));
  const runs=[];page.on('request',request=>{if(request.url().endsWith('/api/run'))runs.push(request)});
  await ready(page,'synthetic','');
  const preview=await (await previewPromise).json(),payload=JSON.parse(preview.messages.find(message=>message.role==='user').content);
  expect(payload.goal).toBe('');expect(payload.intent_mode).toBe('explore');expect(runs).toHaveLength(0);
  await expect(page.locator('#fusion-direction-intent')).toContainText('自由探索');
  await page.getByRole('button',{name:'发送给模型',exact:true}).click();
  await expect(page.locator('.fusion-candidate')).toHaveCount(3);
  await expect(page.locator('#fusion-result-intent')).toContainText('自由探索');
  await expect(page.locator('#fusion-result-intent')).toContainText('尚待你选择与审查');
  expect(runs).toHaveLength(1);
  const downloadPromise=page.waitForEvent('download');await page.getByRole('button',{name:'导出方案 JSON',exact:true}).click();
  const result=JSON.parse(fs.readFileSync(await (await downloadPromise).path(),'utf8'));
  expect(result.goal).toBe('');expect(result.intent_mode).toBe('explore');expect(result.value_verified).toBe(false);expect(result.executed).toBe(false);
  await page.getByRole('button',{name:'保存方案到成品库',exact:true}).click();
  const stored=await page.evaluate(()=>JSON.parse(localStorage.getItem('sparkroom-state-v1')));
  const saved=JSON.parse(stored.records.find(record=>record.evidence?.type==='fusion-proposal').body);
  expect(saved.intent_mode).toBe('explore');expect(saved.goal).toBe('');expect(saved.value_verified).toBe(false);expect(JSON.stringify(stored)).not.toContain('synthetic-secret');
});
test('changing or clearing a preference revokes the previous exploration preview and consent',async({page})=>{
  for(const [original,changed,mode] of [['','仅使用本地工具','按偏好探索'],['仅使用本地工具','','自由探索']]){
    await ready(page,'synthetic',original);
    await expect(page.getByRole('button',{name:'发送给模型',exact:true})).toBeEnabled();
    await page.getByLabel('偏好或限制（选填）').fill(changed);
    await expect(page.locator('#fusion-intent-mode')).toContainText(mode);
    await expect(page.getByRole('button',{name:'发送给模型',exact:true})).toHaveCount(0);
    await expect(page.getByText('完整发送内容 · 含源文件正文',{exact:true})).toHaveCount(0);
    await expect(page.locator('#fusion-consent')).toHaveCount(0);await expect(page.locator('#fusion-cost-consent')).toHaveCount(0);
  }
});
test('cancellation survives navigation and discards the late provider result',async({page})=>{
  await ready(page,'slow');
  await page.getByRole('button',{name:'发送给模型',exact:true}).click();
  await page.getByRole('button',{name:'停止等待并丢弃返回结果'}).click();
  await page.locator('#desktop-nav [data-nav="home"]').click();
  await page.locator('#desktop-nav [data-nav="collision"]').click();
  await expect(page.locator('.fusion-status')).toContainText('请求已结束', {timeout:10000});
  await expect(page.getByRole('heading',{name:'融合后的 Skill 方案 · 待验证'})).toHaveCount(0);
});
test('provider failure and invalid evidence never become a successful draft',async({page})=>{
  for(const model of ['failure','invalid']){
    await ready(page,model);
    await page.getByRole('button',{name:'发送给模型',exact:true}).click();
    await expect(page.locator('.fusion-error')).toBeVisible();
    await expect(page.getByRole('button',{name:'保存方案到成品库',exact:true})).toHaveCount(0);
    await expect(page.getByRole('button',{name:'读取完整材料清单',exact:true})).toBeEnabled();
  }
});
test('mobile material entry has no horizontal overflow and respects reduced motion',async({page})=>{
  await page.setViewportSize({width:390,height:844});
  await page.emulateMedia({reducedMotion:'reduce'});
  await prepared(page);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
  await page.getByRole('heading',{name:'先找到值得探索的方向'}).evaluate(el=>el.scrollIntoView({block:'start'}));
  await page.evaluate(()=>window.scrollBy(0,-85));
  await captureEvidence(page,'directions-mobile.png');
});
test('disconnected service gives a useful recovery message',async({page})=>{
  await page.route('**/api/session',route=>route.abort());
  await page.goto('/app/#fusion');
  await expect(page.locator('.fusion-error')).toBeVisible();
  await expect(page.getByRole('button',{name:'重新连接本机服务'})).toBeVisible();
  await expect(page.getByRole('button',{name:'读取完整材料清单',exact:true})).toBeDisabled();
});

test('storage failure keeps the reviewed result available for export and retry',async({page})=>{
  await ready(page);
  await page.getByRole('button',{name:'发送给模型',exact:true}).click();
  await expect(page.getByRole('heading',{name:'融合后的 Skill 方案 · 待验证'})).toBeVisible();
  await page.evaluate(()=>{window.originalStorageSet=Storage.prototype.setItem;Storage.prototype.setItem=function(){throw new Error('Synthetic quota failure')}});
  await page.getByRole('button',{name:'保存方案到成品库',exact:true}).click();
  await expect(page.locator('.fusion-error')).toBeVisible();
  await expect(page.getByRole('button',{name:'保存方案到成品库',exact:true})).toBeEnabled();
  await expect(page.getByRole('button',{name:'导出方案 JSON'})).toBeVisible();
  await page.evaluate(()=>{Storage.prototype.setItem=window.originalStorageSet});
  await page.getByRole('button',{name:'保存方案到成品库',exact:true}).click();
  await expect(page.getByRole('button',{name:'已保存到成品库',exact:true})).toBeDisabled();
});

test('lost job-status connection can reconnect without resending the model request',async({page})=>{
  await ready(page,'slow');
  let interrupted=false,runs=0;
  page.on('request',req=>{if(req.url().endsWith('/api/run'))runs++});
  await page.route('**/api/job',route=>{if(!interrupted){interrupted=true;return route.abort()}return route.continue()});
  await page.getByRole('button',{name:'发送给模型',exact:true}).click();
  await expect(page.getByRole('button',{name:'重新连接本机服务'})).toBeVisible();
  await page.getByRole('button',{name:'重新连接本机服务'}).click();
  await expect(page.getByRole('heading',{name:'融合后的 Skill 方案 · 待验证'})).toBeVisible();
  expect(runs).toBe(1);
});

test('session completion preserves typing focus and selection',async({page})=>{
  let release;
  const gate=new Promise(resolve=>{release=resolve});
  await page.route('**/api/session',async route=>{await gate;await route.continue()});
  await page.goto('/app/#fusion');
  const input=page.getByLabel('Skill A 路径',{exact:true});
  await input.fill('synthetic-path');
  await input.evaluate(el=>el.setSelectionRange(2,6));
  release();
  await expect(page.getByRole('button',{name:'读取完整材料清单',exact:true})).toBeEnabled();
  await expect(input).toBeFocused();
  expect(await input.evaluate(el=>[el.selectionStart,el.selectionEnd])).toEqual([2,6]);
});
test('model polling preserves expanded evidence and keyboard focus',async({page})=>{
  await ready(page,'slow');
  await page.getByRole('button',{name:'发送给模型',exact:true}).click();
  const summary=page.getByText('完整发送内容 · 含源文件正文',{exact:true});
  await summary.click();
  await expect(summary.locator('..')).toHaveAttribute('open','');
  // Observe a real poll response then assert that its repaint kept UI context.
  await page.waitForResponse(response=>response.url().endsWith('/api/job'));
  await expect(summary.locator('..')).toHaveAttribute('open','');
  await expect(summary).toBeFocused();
  await page.getByRole('button',{name:'停止等待并丢弃返回结果'}).click();
  await expect(page.locator('.fusion-status')).toContainText('请求已结束',{timeout:10000});
});

test('lost run acknowledgement recovers the original job without resubmitting',async({page})=>{
  await ready(page,'slow');
  let sends=0;
  await page.route('**/api/run',async route=>{
    sends++;
    await route.fetch(); // Production service accepts it, but the browser loses the ack.
    await route.abort('failed');
  });
  await page.getByRole('button',{name:'发送给模型',exact:true}).click();
  await expect(page.getByRole('heading',{name:'融合后的 Skill 方案 · 待验证'})).toBeVisible({timeout:10000});
  expect(sends).toBe(1);
  await expect(page.locator('#fusion-key')).toHaveValue('');
});

test('a run that never reaches the service leaves a recoverable manual retry',async({page})=>{
  await ready(page);
  await page.route('**/api/run',route=>route.abort('failed'));
  await page.getByRole('button',{name:'发送给模型',exact:true}).click();
  await expect(page.getByRole('alert')).toContainText('没有可恢复的任务');
  await expect(page.getByLabel('模型端点',{exact:true})).toBeEnabled();
  await page.unroute('**/api/run');
  await page.getByLabel('我已检查请求内容及端点，允许发送本次材料').check();
  await page.getByLabel('我已核对供应商计费，接受本次模型请求费用（未设置费用上限）',{exact:true}).check();
  await page.getByRole('button',{name:'发送给模型',exact:true}).click();
  await expect(page.getByRole('heading',{name:'融合后的 Skill 方案 · 待验证'})).toBeVisible();
});

test('preparing by keyboard moves focus to progress then restores the trigger',async({page})=>{
  await prepared(page);
  let release;
  const gate=new Promise(resolve=>{release=resolve});
  await page.route('**/api/inventory',async route=>{await gate;await route.continue()});
  const button=page.locator('[data-fusion="prepare"]');
  await button.focus();
  await page.keyboard.press('Enter');
  await expect(page.locator('#fusion-status')).toBeFocused();
  release();
  await expect(button).toBeEnabled();
  await expect(button).toBeFocused();
});

test('refresh resumes a running task with only its ID stored and never resends',async({page})=>{
  await ready(page,'slow-recovery');
  let sends=0;page.on('request',req=>{if(req.url().endsWith('/api/run'))sends++});
  const accepted=page.waitForResponse(response=>response.url().endsWith('/api/run'));
  await page.getByRole('button',{name:'发送给模型',exact:true}).click();
  await accepted;
  const before=await page.evaluate(()=>Object.fromEntries(Object.entries(sessionStorage)));
  expect(before).toEqual({'spark-fusion-job-v1':expect.stringMatching(/^[0-9a-f]{32}$/)});
  await page.reload();
  await expect(page.getByRole('heading',{name:'恢复中的融合任务'})).toBeVisible();
  await expect(page.getByRole('button',{name:'读取完整材料清单',exact:true})).toBeDisabled();
  await expect(page.getByRole('heading',{name:'融合后的 Skill 方案 · 待验证'})).toBeVisible({timeout:10000});
  await expect(page.getByLabel('Skill A 路径',{exact:true})).toHaveValue('');
  await expect(page.locator('#fusion-key')).toHaveCount(0);
  await expect(page.locator('#fusion-consent')).toHaveCount(0);
  expect(sends).toBe(1);
  const downloadPromise=page.waitForEvent('download');
  await page.getByRole('button',{name:'导出方案 JSON'}).click();
  const download=await downloadPromise;
  const result=JSON.parse(fs.readFileSync(await download.path(),'utf8'));
  expect(result.result.candidates).toHaveLength(3);
  expect(result.value_verified).toBe(false);
  expect(JSON.stringify(result)).not.toContain('synthetic-secret');
});

test('unsaved completion survives refresh but saving clears the recovery pointer',async({page})=>{
  await ready(page);
  await page.getByRole('button',{name:'发送给模型',exact:true}).click();
  await expect(page.getByRole('heading',{name:'融合后的 Skill 方案 · 待验证'})).toBeVisible();
  let sends=0;page.on('request',req=>{if(req.url().endsWith('/api/run'))sends++});
  await page.reload();
  await expect(page.getByRole('heading',{name:'融合后的 Skill 方案 · 待验证'})).toBeVisible();
  await page.getByRole('button',{name:'保存方案到成品库',exact:true}).click();
  expect(await page.evaluate(()=>sessionStorage.getItem('spark-fusion-job-v1'))).toBeNull();
  await page.reload();
  await page.locator('#collision-backend > summary').click();
  await expect(page.getByRole('button',{name:'读取完整材料清单',exact:true})).toBeEnabled();
  await expect(page.getByRole('heading',{name:'融合后的 Skill 方案 · 待验证'})).toHaveCount(0);
  await page.locator('#desktop-nav [data-nav="library"]').click();
  await expect(page.getByRole('button',{name:'Skill 融合 · A learning experiment',exact:true})).toBeVisible();
  expect(sends).toBe(0);
});

test('a restored running task can be cancelled without recovering material or consent',async({page})=>{
  await ready(page,'slow-recovery');
  const accepted=page.waitForResponse(response=>response.url().endsWith('/api/run'));
  await page.getByRole('button',{name:'发送给模型',exact:true}).click();
  await accepted;
  await page.reload();
  await expect(page.getByRole('heading',{name:'恢复中的融合任务'})).toBeVisible();
  await page.getByRole('button',{name:'停止等待并丢弃返回结果'}).click();
  await expect(page.locator('.fusion-status')).toContainText('请求已结束',{timeout:10000});
  await expect(page.getByRole('heading',{name:'融合后的 Skill 方案 · 待验证'})).toHaveCount(0);
  expect(await page.evaluate(()=>sessionStorage.getItem('spark-fusion-job-v1'))).toBeNull();
});

test('a disconnected reload retains the pointer and reconnects without resending',async({page})=>{
  await ready(page);
  await page.getByRole('button',{name:'发送给模型',exact:true}).click();
  await expect(page.getByRole('heading',{name:'融合后的 Skill 方案 · 待验证'})).toBeVisible();
  let sends=0;page.on('request',req=>{if(req.url().endsWith('/api/run'))sends++});
  await page.route('**/api/session',route=>route.abort());
  await page.reload();
  await expect(page.getByRole('button',{name:'重新连接本机服务'})).toBeVisible();
  await expect(page.getByRole('button',{name:'读取完整材料清单',exact:true})).toBeDisabled();
  expect(await page.evaluate(()=>sessionStorage.getItem('spark-fusion-job-v1'))).toMatch(/^[0-9a-f]{32}$/);
  await page.unroute('**/api/session');
  await page.getByRole('button',{name:'重新连接本机服务'}).click();
  await expect(page.getByRole('heading',{name:'融合后的 Skill 方案 · 待验证'})).toBeVisible();
  expect(sends).toBe(0);
});

test('expired and malformed recovery pointers never send a model request',async({page})=>{
  await page.goto('/app/#fusion');
  let sends=0,lookups=0;
  page.on('request',req=>{if(req.url().endsWith('/api/run'))sends++;if(req.url().endsWith('/api/job'))lookups++});
  await page.evaluate(()=>sessionStorage.setItem('spark-fusion-job-v1','0'.repeat(32)));
  await page.reload();
  await expect(page.getByRole('alert')).toContainText('可能已重启或材料已被替换');
  await expect(page.getByRole('button',{name:'读取完整材料清单',exact:true})).toBeEnabled();
  expect(await page.evaluate(()=>sessionStorage.getItem('spark-fusion-job-v1'))).toBeNull();
  expect(lookups).toBe(1);
  await page.evaluate(()=>sessionStorage.setItem('spark-fusion-job-v1','not-a-task'));
  await page.reload();
  await expect(page.getByText('保存的任务编号无效，未恢复或发送任何模型请求。',{exact:true})).toBeVisible();
  expect(await page.evaluate(()=>sessionStorage.getItem('spark-fusion-job-v1'))).toBeNull();
  expect(lookups).toBe(1);expect(sends).toBe(0);
});

test('blocked session storage warns without blocking the model result or export',async({page})=>{
  await ready(page);
  await page.evaluate(()=>{
    const original=Storage.prototype.setItem;
    Storage.prototype.setItem=function(key,value){if(key==='spark-fusion-job-v1')throw new DOMException('blocked','QuotaExceededError');return original.call(this,key,value)};
  });
  await page.getByRole('button',{name:'发送给模型',exact:true}).click();
  await expect(page.getByText(/浏览器不允许保存任务编号/)).toBeVisible();
  await expect(page.getByRole('heading',{name:'融合后的 Skill 方案 · 待验证'})).toBeVisible();
  await expect(page.getByRole('button',{name:'导出方案 JSON'})).toBeEnabled();
  expect(await page.evaluate(()=>sessionStorage.getItem('spark-fusion-job-v1'))).toBeNull();
});

test('changing source material drops the completed task pointer',async({page})=>{
  await ready(page);
  await page.getByRole('button',{name:'发送给模型',exact:true}).click();
  await expect(page.getByRole('heading',{name:'融合后的 Skill 方案 · 待验证'})).toBeVisible();
  expect(await page.evaluate(()=>sessionStorage.getItem('spark-fusion-job-v1'))).not.toBeNull();
  await page.getByLabel('偏好或限制（选填）').fill('另一个明确的任务');
  expect(await page.evaluate(()=>sessionStorage.getItem('spark-fusion-job-v1'))).toBeNull();
  await page.reload();
  await page.locator('#collision-backend > summary').click();
  await expect(page.getByRole('button',{name:'读取完整材料清单',exact:true})).toBeEnabled();
  await expect(page.getByRole('heading',{name:'融合后的 Skill 方案 · 待验证'})).toHaveCount(0);
});

async function largeInventory(page){
  const fixture=await prepared(page);
  await page.getByLabel('Skill A 路径',{exact:true}).fill(fixture.large);
  await page.getByRole('button',{name:'读取完整材料清单',exact:true}).click();
  await expect(page.getByRole('heading',{name:'材料覆盖与发送选择'})).toBeVisible();
  return fixture;
}
test('P0 full inventory survives excess budget and explicit omission sends metadata only',async({page})=>{
  let modelCalls=0;page.on('request',req=>{if(/\/api\/(run|preflight)$/.test(req.url()))modelCalls++});
  await largeInventory(page);
  await expect(page.locator('.fusion-budget')).toContainText('超出预算');
  await expect(page.getByRole('button',{name:'发送给模型',exact:true})).toHaveCount(0);
  await expect(page.getByLabel('发送正文 A / SKILL.md',{exact:true})).toBeDisabled();
  await page.getByRole('button',{name:'确认上下文并计算方向',exact:true}).click();
  await expect(page.locator('.fusion-status')).toContainText('仍超出预算');
  await page.getByRole('button',{name:'查看原文 A / vendor.min.js',exact:true}).click();
  await expect(page.locator('.fusion-source pre')).toContainText('PRIVATE_SYNTHETIC_VENDOR_BODY');
  await page.getByRole('button',{name:'下一段原文',exact:true}).click();
  await expect(page.locator('.fusion-source')).toContainText('12001');
  await page.getByRole('button',{name:'采用第三方依赖排除建议'}).click();
  await expect(page.getByLabel('发送正文 A / vendor.min.js',{exact:true})).not.toBeChecked();
  await page.getByRole('button',{name:'确认上下文并计算方向',exact:true}).click();
  await expect(page.getByRole('heading',{name:'先找到值得探索的方向'})).toBeVisible();
  const responsePromise=page.waitForResponse(response=>response.url().endsWith('/api/preview'));
  await page.getByRole('button',{name:'查看完整请求',exact:true}).click();
  const wire=JSON.stringify(await (await responsePromise).json());
  expect(wire).not.toContain('PRIVATE_SYNTHETIC_VENDOR_BODY');
  expect(wire).toContain('vendor.min.js');expect(wire).toContain('body_sent');expect(wire).toContain('references/missing.md');
  expect(modelCalls).toBe(0);
  await captureEvidence(page.locator('.fusion-coverage'),'p0-context-desktop.png');
});

test('P0 selection and reason changes revoke preview and require complete review reasons',async({page})=>{
  await ready(page);
  const reason=page.getByLabel('取舍理由 B / shared/guide.md',{exact:true});
  await reason.fill('');
  await expect(page.getByRole('button',{name:'发送给模型',exact:true})).toHaveCount(0);
  await page.getByRole('button',{name:'确认上下文并计算方向',exact:true}).click();
  await expect(page.getByRole('alert')).toContainText('nonempty review reason');
  await reason.fill('Not selected for this task; retain inventory');
  await page.getByLabel('发送正文 B / shared/guide.md',{exact:true}).uncheck();
  await page.getByRole('button',{name:'确认上下文并计算方向',exact:true}).click();
  await expect(page.getByRole('button',{name:'发送给模型',exact:true})).toBeDisabled();
  await expect(page.locator('#fusion-consent')).not.toBeChecked();
  await page.getByRole('button',{name:'查看完整请求',exact:true}).click();
  await expect(page.locator('#fusion-consent')).not.toBeChecked();
});

test('P1 readiness probe requires billable consent and does not authorize source submission',async({page})=>{
  await ready(page);
  let probes=0,runs=0;page.on('request',req=>{if(req.url().endsWith('/api/preflight'))probes++;if(req.url().endsWith('/api/run'))runs++});
  await expect(page.getByRole('button',{name:'检查模型连接',exact:true})).toBeDisabled();
  await page.getByLabel('我同意连接检查可能产生供应商费用',{exact:true}).check();
  await page.getByRole('button',{name:'检查模型连接',exact:true}).click();
  await expect(page.locator('.fusion-probe [role="status"]')).toContainText('基础 JSON 检查通过');
  // 2026-10-21 产品决策：探测不消费临时密钥（清掉会让「探测→发送」主路径取不到
  // 表单密钥而失败）。探测通过后输入框应保留临时密钥，仅在真正发送(run)时清空。
  await expect(page.locator('#fusion-key')).toHaveValue('synthetic-secret-never-persist');
  await expect(page.locator('#fusion-consent')).not.toBeChecked();
  await expect(page.getByRole('button',{name:'发送给模型',exact:true})).toBeDisabled();
  await captureEvidence(page.locator('.fusion-probe'),'p0-connection-check.png');
  await page.getByLabel('模型名',{exact:true}).fill('changed');
  await expect(page.locator('.fusion-probe [role="status"]')).toHaveCount(0);
  expect(probes).toBe(1);expect(runs).toBe(0);
});

test('P0 material coverage fits a mobile viewport without hiding omitted files',async({page})=>{
  await page.setViewportSize({width:390,height:844});
  await largeInventory(page);
  await page.getByRole('button',{name:'采用第三方依赖排除建议'}).click();
  await page.getByRole('button',{name:'确认上下文并计算方向',exact:true}).click();
  await expect(page.getByRole('heading',{name:'先找到值得探索的方向'})).toBeVisible();
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
  await expect(page.getByLabel('发送正文 A / vendor.min.js',{exact:true})).not.toBeChecked();
  await page.getByRole('heading',{name:'材料覆盖与发送选择'}).scrollIntoViewIfNeeded();
  await captureEvidence(page,'p0-context-mobile.png');
});

test('optional preference validation blocks oversized requests with focused Chinese feedback and no truncation',async({page})=>{
  const fixture=await (await page.request.get('/fixture.json')).json();
  await page.setViewportSize({width:593,height:698});await page.goto('/app/#fusion');
  const prepare=page.getByRole('button',{name:'读取完整材料清单',exact:true});await expect(prepare).toBeEnabled();
  await page.getByLabel('Skill A 路径',{exact:true}).fill(fixture.a);await page.getByLabel('Skill B 路径',{exact:true}).fill(fixture.b);
  const goal=page.locator('#fusion-goal'),requests=[];
  page.on('request',request=>{if(/\/api\/(inventory|documents|run|preflight)$/.test(request.url()))requests.push(request)});
  await expect(goal).not.toHaveAttribute('required','');await expect(page.locator('#fusion-goal-hint')).toContainText('可留空，直接探索');
  await expect(page.locator('#fusion-intent-mode')).toContainText('自由探索');
  for(const value of ['文'.repeat(6001), '🧩'.repeat(6001)]){
    await goal.fill(value);await prepare.click();await expect(goal).toBeFocused();await expect(goal).toHaveAttribute('aria-invalid','true');await expect(goal).toHaveValue(value);
    await expect(page.locator('#fusion-goal-error')).toContainText('当前 6001 个');
    await expect(page.locator('#fusion-status')).not.toContainText('正在本机完整清点');await expect(page.getByLabel('Skill A 路径',{exact:true})).toHaveValue(fixture.a);
    expect(requests).toHaveLength(0);expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
  }
  const validGoal='帮助成人复练'+'🧩'.repeat(5994);await goal.fill(validGoal);
  await expect(goal).toHaveAttribute('aria-invalid','false');await expect(page.locator('#fusion-goal-error')).toBeHidden();await expect(page.locator('#fusion-goal-count')).toHaveText('当前 6000 / 6000 字符');
  await prepare.click();await expect(page.getByRole('heading',{name:'材料覆盖与发送选择'})).toBeVisible();expect(requests).toHaveLength(1);expect(requests[0].postDataJSON().goal).toBe(validGoal);
});

test('source mappings with invalid preferences fail without replacing the current form',async({page})=>{
  const fixture=await (await page.request.get('/fixture.json')).json();await page.goto('/app/#fusion');await expect(page.getByRole('button',{name:'读取完整材料清单',exact:true})).toBeEnabled();
  await page.getByLabel('Skill A 路径',{exact:true}).fill(fixture.a);await page.locator('#fusion-goal').fill('保留已填写的合成目标');
  for(const goal of [false,'文'.repeat(6001)]){
    await page.locator('#fusion-source-map').setInputFiles({name:'invalid-goal.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify({a:fixture.b,b:fixture.a,goal}))});
    await expect(page.getByRole('alert')).toContainText(typeof goal==='string'?'当前 6001 个':'偏好或限制须为文本');
    await expect(page.locator('#fusion-goal')).toHaveValue('保留已填写的合成目标');await expect(page.getByLabel('Skill A 路径',{exact:true})).toHaveValue(fixture.a);
  }
});
test('source mappings without a preference only fill the form until explicit exploration preparation',async({page})=>{
  const fixture=await (await page.request.get('/fixture.json')).json();
  for(const preference of [{},{goal:''},{goal:' \n\t'},{goal:null}]){
    await page.goto('/app/#fusion');await expect(page.getByRole('button',{name:'读取完整材料清单',exact:true})).toBeEnabled();
    const calls=[],collect=request=>{if(/\/api\/(inventory|documents|run|preflight)$/.test(request.url()))calls.push(request)};page.on('request',collect);
    await page.locator('#fusion-source-map').setInputFiles({name:'explore.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify({a:fixture.a,b:fixture.b,...preference}))});
    await expect(page.getByLabel('Skill A 路径',{exact:true})).toHaveValue(fixture.a);await expect(page.locator('#fusion-status')).toContainText('尚未读取文件');
    await expect(page.locator('#fusion-intent-mode')).toContainText('自由探索');expect(calls).toHaveLength(0);
    const responsePromise=page.waitForResponse(response=>response.url().endsWith('/api/inventory'));
    await page.getByRole('button',{name:'读取完整材料清单',exact:true}).click();
    const report=await (await responsePromise).json();expect(report.intent_mode).toBe('explore');expect(report.goal).toBe('');
    await expect(page.getByRole('heading',{name:'材料覆盖与发送选择'})).toBeVisible();expect(calls).toHaveLength(1);expect(calls[0].postDataJSON().goal.trim()).toBe('');
    page.off('request',collect);
  }
});
test('an old service explains the exploration upgrade without inventing a goal or reading materials',async({page})=>{
  await page.route('**/api/session',async route=>{
    const response=await route.fetch(),body=await response.json();delete body.capabilities;await route.fulfill({response,json:body});
  });
  const fixture=await (await page.request.get('/fixture.json')).json();await page.goto('/app/#fusion');
  await expect(page.getByRole('button',{name:'读取完整材料清单',exact:true})).toBeEnabled();
  await page.getByLabel('Skill A 路径',{exact:true}).fill(fixture.a);await page.getByLabel('Skill B 路径',{exact:true}).fill(fixture.b);
  const calls=[];page.on('request',request=>{if(/\/api\/(inventory|documents|run|preflight)$/.test(request.url()))calls.push(request)});
  await page.getByRole('button',{name:'读取完整材料清单',exact:true}).click();
  await expect(page.getByRole('alert')).toContainText('当前任务结束后重启本机服务');
  await expect(page.getByRole('alert')).toContainText('无需编造目标');
  await expect(page.locator('#fusion-goal')).toHaveValue('');await expect(page.locator('#fusion-goal')).toHaveAttribute('aria-invalid','false');expect(calls).toHaveLength(0);
});

test('source-map file picker shares Skill styling at the annotated viewport and supports keyboard import',async({page})=>{
  const fixture=await (await page.request.get('/fixture.json')).json();
  await page.goto('/app/#fusion');
  await expect(page.getByRole('button',{name:'读取完整材料清单',exact:true})).toBeEnabled();
  const picker=page.locator('#fusion-source-map');
  const styles=selector=>page.locator(selector).evaluate(input=>{
    const field=getComputedStyle(input),button=getComputedStyle(input,'::file-selector-button');
    const properties=['borderRadius','backgroundColor','color','fontFamily','fontSize'];
    return {field:Object.fromEntries([...properties,'padding'].map(name=>[name,field[name]])),button:Object.fromEntries([...properties,'borderStyle','minHeight'].map(name=>[name,button[name]]))};
  });
  let reads=0,runs=0;
  page.on('request',request=>{if(request.url().endsWith('/api/inventory'))reads++;if(request.url().endsWith('/api/run'))runs++});
  for(const theme of ['paper','night']){
    await page.evaluate(theme=>document.body.dataset.theme=theme,theme);
    for(const width of [593,320,1440]){
      await page.setViewportSize({width,height:698});await page.mouse.move(0,0);
      const expected=await styles('#skill-file');
      expect(expected.button.borderStyle).toBe('none');expect(parseFloat(expected.button.borderRadius)).toBeGreaterThan(0);expect(parseFloat(expected.button.minHeight)).toBeGreaterThanOrEqual(44);
      await expect.poll(()=>styles('#fusion-source-map')).toEqual(expected);
      expect(await picker.evaluate(input=>input.getBoundingClientRect().width<=input.parentElement.getBoundingClientRect().width)).toBe(true);
      expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
      if(width===593)await page.locator('label[for="fusion-source-map"]').screenshot({path:path.resolve('.test-workspace',`source-map-${theme}-${width}.png`),animations:'disabled'});
    }
  }
  await picker.focus();await page.keyboard.press('Tab');await page.keyboard.press('Shift+Tab');await expect(picker).toBeFocused();expect(await picker.evaluate(input=>getComputedStyle(input).outlineStyle)).toBe('solid');
  const chooserPromise=page.waitForEvent('filechooser');await page.keyboard.press('Enter');const chooser=await chooserPromise;
  await chooser.setFiles({name:'sources.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify({a:fixture.a,b:fixture.b,goal:'Synthetic upload control check'}))});
  await expect(page.getByLabel('Skill A 路径',{exact:true})).toHaveValue(fixture.a);await expect(page.locator('.fusion-status')).toContainText('尚未读取文件');
  expect(reads).toBe(0);expect(runs).toBe(0);
  await expect(page.locator('#import-files')).toBeHidden();await expect(page.locator('#restore-file')).toBeHidden();
});

test('P0 existing source mapping imports without reading files or calling a model',async({page})=>{
  const fixture=await (await page.request.get('/fixture.json')).json();
  await page.goto('/app/#fusion');
  await expect(page.getByRole('button',{name:'读取完整材料清单',exact:true})).toBeEnabled();
  let reads=0,runs=0;
  page.on('request',request=>{if(request.url().endsWith('/api/inventory'))reads++;if(request.url().endsWith('/api/run'))runs++});
  const config={a:fixture.a,b:fixture.b,goal:'Synthetic adult diagram review',resources:{A:[],B:[{mount:'shared',path:fixture.shared}]},known_gaps:{A:[],B:['No image interpretation verified']},max_context_chars:160000};
  await page.locator('#fusion-source-map').setInputFiles({name:'sources.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(config))});
  await expect(page.locator('.fusion-status')).toContainText('尚未读取文件');
  await expect(page.getByLabel('Skill A 路径',{exact:true})).toHaveValue(fixture.a);
  await expect(page.getByLabel('B 的关联资源（可选）',{exact:true})).toHaveValue('shared = '+fixture.shared);
  expect(reads).toBe(0);expect(runs).toBe(0);
  await page.locator('#fusion-source-map').setInputFiles({name:'invalid.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify({...config,api_key:'rejected-secret'}))});
  await expect(page.getByRole('alert')).toContainText('不接受端点或密钥');
  await expect(page.getByLabel('Skill A 路径',{exact:true})).toHaveValue(fixture.a);
  expect(await page.evaluate(()=>JSON.stringify({...localStorage,...sessionStorage}))).not.toContain('rejected-secret');
});

test('P0 revised classification, exact budget and coverage receipt remain auditable',async({page})=>{
  await ready(page);
  const role=page.getByLabel('材料分类 B / shared/guide.md',{exact:true});
  await role.focus();
  await role.selectOption('template');
  await expect(role).toBeFocused();
  await page.getByLabel('分类依据 B / shared/guide.md',{exact:true}).fill('Synthetic template reviewed against source');
  await expect(page.getByRole('button',{name:'导出材料审查回执',exact:true})).toBeDisabled();
  await expect(page.getByRole('button',{name:'发送给模型',exact:true})).toHaveCount(0);
  const response=page.waitForResponse(item=>item.url().endsWith('/api/context'));
  await page.getByRole('button',{name:'确认上下文并计算方向',exact:true}).click();
  const report=await (await response).json();
  const file=report.packages.B.files.find(item=>item.path==='shared/guide.md');
  expect(file.role).toBe('template');expect(file.classification_basis).toContain('Synthetic template');
  expect(report.budget_breakdown.total_characters).toBe(report.budget_breakdown.selected_body_characters+report.budget_breakdown.other_characters);
  await expect(page.locator('.fusion-budget')).toContainText('其余含清单');
  await expect(page.getByLabel('我已检查请求内容及端点，允许发送本次材料')).not.toBeChecked();
  const downloaded=page.waitForEvent('download');
  await page.getByRole('button',{name:'导出材料审查回执',exact:true}).click();
  const receipt=JSON.parse(fs.readFileSync(await (await downloaded).path(),'utf8'));
  expect(receipt.context_confirmed).toBe(true);
  expect(receipt.report.packet_sha256).toBe(report.packet_sha256);
  expect(JSON.stringify(receipt)).not.toContain('synthetic-secret');
  for(const pkg of Object.values(receipt.report.packages))for(const entry of pkg.files){expect(entry).not.toHaveProperty('text');expect(entry).not.toHaveProperty('numbered_text');}
});

test('P1 gate requires connection, source consent and separate cost consent',async({page})=>{
  const fixture=await prepared(page);
  await page.getByLabel('模型端点',{exact:true}).fill(fixture.endpoint);
  await page.getByLabel('模型名',{exact:true}).fill('synthetic');
  await page.getByRole('button',{name:'查看完整请求',exact:true}).click();
  await page.getByLabel('我已检查请求内容及端点，允许发送本次材料').check();
  const cost=page.getByLabel('我已核对供应商计费，接受本次模型请求费用（未设置费用上限）',{exact:true});
  await expect(cost).toBeDisabled();
  await expect(page.getByRole('button',{name:'发送给模型',exact:true})).toBeDisabled();
  await page.getByLabel('我同意连接检查可能产生供应商费用',{exact:true}).check();
  await page.getByRole('button',{name:'检查模型连接',exact:true}).click();
  await expect(page.locator('.fusion-probe [role="status"]')).toContainText('基础 JSON 检查通过');
  await expect(cost).not.toBeChecked();
  await page.getByLabel('我已检查请求内容及端点，允许发送本次材料').check();
  await expect(page.getByRole('button',{name:'发送给模型',exact:true})).toBeDisabled();
  await cost.check();
  await expect(page.getByRole('button',{name:'发送给模型',exact:true})).toBeEnabled();
  await page.getByLabel('模型名',{exact:true}).fill('another');
  await expect(cost).not.toBeChecked();
  await expect(cost).toBeDisabled();
  await expect(page.getByRole('button',{name:'发送给模型',exact:true})).toBeDisabled();
});

test('P0 imported review is fingerprint-bound and never auto-confirms sending',async({page})=>{
  const inventoryResponse=page.waitForResponse(response=>response.url().endsWith('/api/inventory'));
  const fixture=await prepared(page),inventory=await (await inventoryResponse).json();
  const review={package_sha256:Object.fromEntries(Object.entries(inventory.packages).map(([parent,pkg])=>[parent,pkg.sha256])),selection:inventory.context_selection};
  const choice=review.selection.B.find(row=>row.path==='shared/guide.md');
  choice.include=false;choice.reason='Previously audited: omit this synthetic template';
  const config={a:fixture.a,b:fixture.b,goal:'Synthetic review reuse',resources:{A:[],B:[{mount:'shared',path:fixture.shared}]},context_review:review};
  for(const matches of [true,false]){
    if(!matches)review.package_sha256.A='0'.repeat(64);
    await page.locator('#fusion-source-map').setInputFiles({name:'reviewed-sources.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(config))});
    await expect(page.locator('.fusion-status')).toContainText('尚未读取文件');
    await page.getByRole('button',{name:'读取完整材料清单',exact:true}).click();
    await expect(page.getByRole('heading',{name:'材料覆盖与发送选择'})).toBeVisible();
    const include=page.getByLabel('发送正文 B / shared/guide.md',{exact:true});
    if(matches){await expect(include).not.toBeChecked();await expect(page.locator('.fusion-status')).toContainText('材料指纹一致');}
    else{await expect(include).toBeChecked();await expect(page.locator('.fusion-status')).toContainText('未套用旧选择');}
    await expect(page.getByRole('button',{name:'发送给模型',exact:true})).toHaveCount(0);
  }
});
