// R2 performance sampling (35号文 M1-3)：完整数据量下的导航与碰撞长任务记录。
// 口径对齐 26 号文出口标准：>1,000 条资料、导航至第二个动画帧、碰撞路径长任务 <50ms。
// 本文件默认只记录不断言（CI 机器性能波动会 flaky）；硬门槛断言留给固定设备的正式记录。
const {test}=require('@playwright/test');
const S=require('../../core.js');
const {makeSkill}=require('../skill-fixtures.cjs');
const KEY='sparkroom-state-v1';

function bulk(n){
  const records=[];
  for(let i=0;i<n;i++){
    records.push(S.makeRecord({
      id:'perf-'+i,
      title:'性能样本 '+i+'：'+('合成标题内容，用于测量。').repeat(3),
      body:('# 合成文档\n\n这是一条用于性能采样的合成记录，正文长度接近真实会话摘要。\n').repeat(20),
      summary:'合成摘要 · 项目 '+(i%17)+' · 用于测量渲染与检索路径。',
      project:'P'+(i%17),kind:['session','document','note'][i%3],
      tags:['tag'+(i%9),'perf'],
    }));
  }
  return records;
}

test('navigation, offline collision and detail under full dataset: record long tasks',async({page})=>{
  // 数据：1,150 条合成资料 + 2 份合成 Skill（Skill 经导入流程进入库，供碰撞选择）
  const payload=JSON.stringify(S.initial({records:bulk(1150)}));
  await page.addInitScript(({key,value})=>{
    localStorage.setItem(key,value);
    window.__longtasks=[];
    try{new PerformanceObserver(list=>{for(const e of list.getEntries())window.__longtasks.push({start:Math.round(e.startTime),dur:Math.round(e.duration)})})
      .observe({entryTypes:['longtask']});}catch{}
  },{key:KEY,value:payload});
  const marks=[];
  const mark=async(op,fn)=>{const t0=Date.now();await fn();marks.push({op,ms:Date.now()-t0});await page.waitForTimeout(250)};
  await page.goto('/');
  await page.waitForTimeout(600);
  for(const nav of ['library','collision','library']){
    await mark('nav-'+nav,async()=>{
      await page.locator(`[data-nav="${nav}"]`).first().click();
      await page.waitForFunction(sel=>document.querySelector(sel),'.page');
    });
  }
  // 导入两份合成 Skill → 执行离线声明初检（26 号文记录 55ms 长任务的路径）
  await page.locator('[data-nav="collision"]').first().click();
  await page.waitForTimeout(300);
  const SKA=makeSkill('a','collect-evidence').body,SKB=makeSkill('b','write-report','evidence.json','report.md').body;
  for(const [side,body] of [['A',SKA],['B',SKB]]){
    await page.getByRole('button',{name:'导入 Skill '+side,exact:true}).click();
    await page.locator('#skill-text').fill(body);
    await page.getByRole('button',{name:'解析并预览'}).click();
    await page.locator('#skill-save').waitFor({state:'visible'});
    await page.waitForTimeout(200);
    await page.locator('#skill-save').click();
    await page.waitForTimeout(200);
  }
  await mark('offline-collide',async()=>{
    await page.locator('[data-action="collide"]').click();
    await page.waitForFunction(()=>document.querySelector('#collision-result')&&!document.querySelector('#collision-result .result-placeholder'));
  });
  await mark('open-detail',async()=>{
    await page.locator('.card-open,.result-open,[data-open]').first().click();
    await page.waitForFunction(()=>document.querySelector('#detail-dialog[open],#detail-content'));
  });
  const tasks=await page.evaluate(()=>window.__longtasks);
  const summary={marks,longtasks:tasks,longest:tasks.reduce((m,t)=>Math.max(m,t.dur),0)};
  console.log('[perf]',JSON.stringify(summary));
  // 宽松护栏（CI 噪声容忍 120ms）；固定设备正式记录另出（26 号文口径 <50ms）
  if(summary.longest>=120)throw new Error('long task '+summary.longest+'ms >= 120ms guard');
});

// 浏览器菜单 200% 缩放的等效检查（视口减半）：关键页面不得出现横向溢出。
test('200% zoom equivalent: no horizontal overflow on key pages',async({page})=>{
  await page.setViewportSize({width:683,height:384});
  for(const nav of ['library','collision','evolution']){
    await page.goto('/#'+nav);
    await page.waitForTimeout(500);
    const over=await page.evaluate(()=>document.documentElement.scrollWidth-document.documentElement.clientWidth);
    if(over>2)throw new Error(nav+' overflows by '+over+'px at 200% zoom equivalent');
  }
});
