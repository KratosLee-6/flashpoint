const {test,expect}=require('@playwright/test');
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');
const S=require('../../core.js');
const {makeSkill}=require('../skill-fixtures.cjs');
const sources=[makeSkill('collision-a','synthetic-domain'),makeSkill('collision-b','synthetic-visual','evidence.json','practice.md'),makeSkill('collision-c','synthetic-alternative','evidence.json','check.md')];

async function selected(page){
  await page.addInitScript(data=>localStorage.setItem('sparkroom-state-v1',JSON.stringify(data)),S.initial({records:sources}));
  await page.goto('/app/#collision');
  await page.locator('#collision-my').selectOption('collision-a');
  await page.locator('#collision-other').selectOption('collision-b');
  await page.getByRole('button',{name:'碰一碰',exact:true}).click();
  await expect(page.getByRole('heading',{name:'沿用碰撞台的两个 Skill'})).toBeVisible();
  await page.getByLabel('偏好或限制（选填）').fill('为合成学习者解释错误，设计视觉反馈与换问法复练。');
}

async function reviewed(page){
  await selected(page);
  await page.getByRole('button',{name:'读取所选 Skill 正文',exact:true}).click();
  await expect(page.getByRole('heading',{name:'材料覆盖与发送选择'})).toBeVisible();
  await page.getByRole('button',{name:'确认上下文并计算方向',exact:true}).click();
  await expect(page.getByRole('heading',{name:'后端分析服务 · 辅助生成 Skill 方案'})).toBeVisible();
}

async function authorized(page){
  await reviewed(page);
  const fixture=await (await page.request.get('/fixture.json')).json();
  await page.getByLabel('模型端点',{exact:true}).fill(fixture.endpoint);
  await page.getByLabel('模型名',{exact:true}).fill('synthetic');
  await page.getByLabel('我同意连接检查可能产生供应商费用',{exact:true}).check();
  await page.getByRole('button',{name:'检查模型连接',exact:true}).click();
  await expect(page.locator('.fusion-probe [role="status"]')).toContainText('基础 JSON 检查通过');
  await page.getByLabel('API 密钥（仅本次请求；本机模型可留空）').fill('synthetic-never-store');
  await page.getByRole('button',{name:'查看完整请求',exact:true}).click();
  await page.getByLabel('我已检查请求内容及端点，允许发送本次材料').check();
  await page.getByLabel('我已核对供应商计费，接受本次模型请求费用（未设置费用上限）',{exact:true}).check();
  await expect(page.getByRole('button',{name:'发送给模型',exact:true})).toBeEnabled();
}

test('visiting collision keeps backend access behind an explicit action',async({page})=>{
  const requests=[];page.on('request',request=>{if(request.url().includes('/api/'))requests.push(request.url())});
  await page.goto('/app/#collision');
  await expect(page.locator('h1')).toHaveCount(1);
  await expect(page.locator('#collision-backend')).not.toHaveAttribute('open','');
  await page.locator('#desktop-nav [data-nav="home"]').click();
  await page.locator('#desktop-nav [data-nav="collision"]').click();
  expect(requests).toEqual([]);
  await page.locator('#collision-backend > summary').click();
  await expect(page.locator('#fusion-status')).toContainText('本机服务已连接');
  expect(requests.some(url=>url.endsWith('/api/session'))).toBe(true);
});

test('selected Skill exploration accepts empty or whitespace preferences without model calls',async({page})=>{
  for(const preference of ['', ' \n\t']){
    await selected(page);const requests=[],collect=request=>{if(/\/api\/(documents|run|preflight)$/.test(request.url()))requests.push(request)};page.on('request',collect);
    const goal=page.locator('#fusion-goal');await goal.fill(preference);await expect(page.locator('#fusion-intent-mode')).toContainText('自由探索');
    if(!preference){
      for(const width of [593,320]){
        await page.setViewportSize({width,height:698});expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
        await page.locator('.fusion-field').filter({has:goal}).screenshot({path:path.resolve('.test-workspace',`exploration-preference-${width}.png`),animations:'disabled'});
      }
    }
    const responsePromise=page.waitForResponse(response=>response.url().endsWith('/api/documents'));
    await page.getByRole('button',{name:'读取所选 Skill 正文',exact:true}).click();
    const report=await (await responsePromise).json();expect(report.goal).toBe('');expect(report.intent_mode).toBe('explore');
    await expect(page.locator('#fusion-goal-error')).toBeHidden();await expect(goal).toHaveAttribute('aria-invalid','false');
    await expect(page.getByRole('heading',{name:'材料覆盖与发送选择'})).toBeVisible();expect(requests).toHaveLength(1);expect(requests[0].postDataJSON().goal).toBe(preference);
    await expect(page.getByRole('button',{name:'发送给模型',exact:true})).toHaveCount(0);page.off('request',collect);
  }
});

test('collision sends the two selected Skill snapshots to the local backend without model calls',async({page})=>{
  const calls=[];page.on('request',request=>{if(request.url().includes('/api/'))calls.push(request.url())});
  await selected(page);
  await expect(page.locator('#desktop-nav [data-nav="fusion"]')).toHaveCount(0);
  await expect(page.locator('#view-name')).toHaveText('碰撞台');
  const requestPromise=page.waitForRequest(request=>request.url().endsWith('/api/documents'));
  await page.getByRole('button',{name:'读取所选 Skill 正文',exact:true}).click();
  const body=(await requestPromise).postDataJSON();
  expect(body.documents).toEqual(Object.fromEntries(sources.slice(0,2).map((source,index)=>[index?'B':'A',{body:source.body,sha256:source.evidence.sha256}])));
  await expect(page.getByRole('heading',{name:'材料覆盖与发送选择'})).toBeVisible();
  await expect(page.locator('#fusion-workspace')).toContainText('不能视为完整 Skill 包');
  expect(calls.some(url=>/\/api\/(run|preflight)$/.test(url))).toBe(false);
  await expect(page.getByRole('button',{name:'发送给模型',exact:true})).toHaveCount(0);
});

test('backend candidates visibly explain direction, new mechanism, workflow and acceptance',async({page})=>{
  const errors=[];page.on('pageerror',error=>errors.push(error.message));
  await authorized(page);
  await page.getByRole('button',{name:'发送给模型',exact:true}).click();
  await expect(page.getByRole('heading',{name:'融合后的 Skill 方案 · 待验证'})).toBeVisible();
  await expect(page.locator('.fusion-candidate')).toHaveCount(3);
  const candidate=page.locator('.fusion-candidate').first();
  await expect(candidate).toContainText('增强 A 的原场景');
  for(const title of ['解决什么方向与问题','融合机制 · 为什么不是拼接','具体执行流程','新 Skill 要包含的内容','怎样确认真的有新增能力','移除 A 的反证检查','移除 B 的反证检查','继续之前必须补齐'])await expect(candidate.getByRole('heading',{name:title,exact:true})).toBeVisible();
  await expect(candidate.locator('.fusion-workflow li')).toHaveText(['Classify sourced errors','Choose diagram feedback','Retest']);
  await expect(candidate.locator('.fusion-artifacts')).toContainText('scripts/feedback.py');
  await expect(page.locator('#fusion-key')).toHaveValue('');
  const output=path.resolve(process.env.SPARK_COLLISION_EVIDENCE_DIR||'test-results/collision-evidence');fs.mkdirSync(output,{recursive:true});
  const bounds=await candidate.boundingBox();
  await page.setViewportSize({width:1440,height:Math.ceil(bounds.height)+180});
  await candidate.evaluate(element=>window.scrollTo({top:window.scrollY+element.getBoundingClientRect().top-96,behavior:'instant'}));
  await candidate.screenshot({path:path.join(output,'skill-plan-desktop.png'),animations:'disabled'});
  await page.setViewportSize({width:390,height:844});
  await candidate.evaluate(element=>window.scrollTo({top:window.scrollY+element.getBoundingClientRect().top-96,behavior:'instant'}));
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
  await page.screenshot({path:path.join(output,'skill-plan-mobile.png'),animations:'disabled'});
  fs.writeFileSync(path.join(output,'manifest.json'),JSON.stringify({content:'Synthetic Skill sources and loopback mock provider only; not real fusion value evidence',test:test.info().title,captured_at:new Date().toISOString(),screenshots:['skill-plan-desktop.png','skill-plan-mobile.png'].map(file=>({file,sha256:crypto.createHash('sha256').update(fs.readFileSync(path.join(output,file))).digest('hex')}))},null,2));
  await page.setViewportSize({width:1440,height:1000});
  const downloadPromise=page.waitForEvent('download');await page.getByRole('button',{name:'导出方案 JSON',exact:true}).click();
  const download=await downloadPromise,result=JSON.parse(fs.readFileSync(await download.path(),'utf8'));
  expect(result.executed).toBe(false);expect(result.value_verified).toBe(false);
  expect(result.result.profiles.every(profile=>profile.missing.some(gap=>gap.includes('不能视为完整 Skill 包')))).toBe(true);
  await page.getByRole('button',{name:'保存方案到成品库',exact:true}).click();
  await page.locator('#desktop-nav [data-nav="library"]').click();
  await expect(page.getByRole('button',{name:'Skill 融合 · A learning experiment',exact:true})).toBeVisible();
  expect(await page.evaluate(()=>localStorage.getItem('sparkroom-state-v1'))).not.toContain('synthetic-never-store');
  expect(errors).toEqual([]);
});

test('reselecting collision sources revokes old request, credentials and consent',async({page})=>{
  await authorized(page);
  await page.locator('#collision-other').selectOption('collision-c');
  await page.getByRole('button',{name:'碰一碰',exact:true}).click();
  await expect(page.locator('#fusion-workspace')).toContainText('synthetic-alternative');
  await expect(page.getByLabel('偏好或限制（选填）')).toHaveValue('');
  await expect(page.getByRole('button',{name:'发送给模型',exact:true})).toHaveCount(0);
  await expect(page.locator('#fusion-key')).toHaveCount(0);
  await expect(page.getByRole('heading',{name:'材料覆盖与发送选择'})).toHaveCount(0);
});

test('legacy fusion links open the same collision workspace and package input remains available',async({page})=>{
  await selected(page);
  await page.getByRole('button',{name:'改用完整 Skill 包',exact:true}).click();
  await expect(page.getByLabel('Skill A 路径',{exact:true})).toBeVisible();
  await expect(page.getByRole('heading',{name:'沿用碰撞台的两个 Skill'})).toHaveCount(0);
  await page.goto('/app/#fusion');
  await expect(page).toHaveURL(/#collision$/);
  await expect(page.locator('#collision-backend')).toHaveAttribute('open','');
  await expect(page.locator('#desktop-nav [aria-current="page"]')).toContainText('碰撞台');
});
