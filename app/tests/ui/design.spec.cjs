const {test,expect}=require('@playwright/test');
const S=require('../../core.js');
const {makeSkill}=require('../skill-fixtures.cjs');
const path=require('node:path');
const KEY='sparkroom-state-v1';
const titles=['把一次实践，变成可复用的能力','让散落的会话重新连接','一份更清晰的产品说明','从问题到第一个可验证的动作','保留每一次创作的来源','在离线空间里，慢慢生长'];
async function seed(page,{theme='paper',motion=true,empty=false}={}) {
 const data=S.initial({records:empty?[]:titles.map((title,i)=>S.makeRecord({id:'design-'+i,title,summary:'这是一份用于界面验收的合成资料。收好过程中的线索，让下一次创造有据可循。',body:'Synthetic design acceptance only.',kind:i%2?'note':'document',project:i%2?'灵感练习':'产品实验',tags:['合成验收','待验证'],updated:'2026-09-20T00:00:00Z'}))});
 if(!empty)for(let i=0;i<3;i++)data.records[i]=makeSkill('design-'+i,titles[i],i?'evidence.json':'brief.md',i?'report.md':'evidence.json');
 data.settings={theme,motion,sound:false};data.records.forEach((r,i)=>{r.status=i%2?'inbox':'final';r.favorite=i===0});
 await page.addInitScript(({key,data})=>{if(!sessionStorage.getItem('design-seeded')){localStorage.setItem(key,JSON.stringify(data));sessionStorage.setItem('design-seeded','true')}},{key:KEY,data});
}
async function route(page,name){await page.locator('[data-nav="'+name+'"]').filter({visible:true}).first().click()}
async function noOverflow(page){expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true)}
test.beforeEach(async({request})=>{await request.post('/__test/control',{data:{version:1,failInstall:false}})});

for(const width of [390,820,1440])test('three principal screens fit '+width+'px and stay silent',async({page})=>{
 const errors=[];page.on('pageerror',e=>errors.push(e.message));
 await page.addInitScript(()=>{window.audioAllocations=0;window.AudioContext=class{constructor(){window.audioAllocations++}}});
 await seed(page);await page.setViewportSize({width,height:1000});await page.goto('/');
 for(const name of ['home','library','collision']){
  if(name!=='home')await route(page,name);
  await noOverflow(page);
  await expect(page.locator('h1')).toBeVisible();
  await page.evaluate(()=>window.scrollTo(0,0));await page.screenshot({path:path.resolve('docs/screenshots/r3-'+name+'-'+width+'.png'),fullPage:true});
 }
 await expect(page.locator('[data-action="collide"]')).toBeEnabled();
 expect(await page.evaluate(()=>window.audioAllocations)).toBe(0);expect(errors).toEqual([]);
});

test('library supports keyboard cards, independent favorites, filters and empty recovery',async({page})=>{
 await seed(page);await page.goto('/#library');
 const opener=page.locator('.card-open').first();await opener.focus();await page.keyboard.press('Enter');await expect(page.locator('#detail-dialog')).toBeVisible();
 await page.keyboard.press('Escape');await expect(opener).toBeFocused();
 const fav=page.locator('.spark-card .favorite').first();await fav.focus();await page.keyboard.press('Space');await expect(fav).toHaveAttribute('aria-pressed','false');await expect(page.locator('#detail-dialog')).not.toBeVisible();
 const filter=page.locator('[data-filter="status"][data-value="final"]');await filter.click();await expect(filter).toBeFocused();await expect(filter).toHaveAttribute('aria-pressed','true');await expect(page.locator('.spark-card')).toHaveCount(3);
 const search=page.getByRole('textbox',{name:'搜索资料'});await search.fill('不存在的测试');await expect(page.locator('.empty-state')).toContainText('没有找到匹配资料');await expect(search).toBeFocused();
 await page.evaluate(()=>window.scrollTo(0,0));await page.screenshot({path:path.resolve('docs/screenshots/r3-library-empty.png'),fullPage:true});
 await page.getByRole('button',{name:'清除全部筛选'}).click();await expect(search).toBeFocused();await expect(search).toHaveValue('');await expect(page.locator('.spark-card')).toHaveCount(6);
});

test('collision cancellation invalidates delayed result and restores keyboard focus',async({page})=>{
 await seed(page);await page.goto('/#collision');
 const trigger=page.getByRole('button',{name:'声明初检（离线）',exact:true});
 await trigger.click();await expect(page.locator('.collision-stage')).toHaveAttribute('aria-busy','true');await expect(page.getByRole('button',{name:'取消',exact:true})).toBeFocused();
 await page.keyboard.press('Escape');await expect(trigger).toBeFocused();
 await page.waitForTimeout(950);await expect(page.locator('.collision-result')).toHaveCount(0);await expect(page.locator('.collision-stage')).toHaveAttribute('data-phase','ready');
 await trigger.click();await expect(page.locator('.collision-result')).toBeVisible();await expect(page.locator('.collision-steps [aria-current]')).toHaveAttribute('data-step','result');
 await page.evaluate(()=>window.scrollTo(0,0));await page.screenshot({path:path.resolve('docs/screenshots/r3-collision-result.png'),fullPage:true});
 await page.getByRole('button',{name:'保存组合草稿'}).click();await expect(page.locator('#view-name')).toHaveText('成品库');
 const records=await page.evaluate(key=>JSON.parse(localStorage.getItem(key)).records,KEY);expect(records.filter(r=>r.kind==='collision')).toHaveLength(1);expect(records.find(r=>r.kind==='collision').evidence.method).toBe('skill-declarations-v1');
});

for(const systemReduced of [true,false])test('collision has no animation when '+(systemReduced?'system reduces motion':'app motion is off'),async({page})=>{
 await page.emulateMedia({reducedMotion:systemReduced?'reduce':'no-preference'});await seed(page,{motion:systemReduced});await page.goto('/#collision');
 await page.getByRole('button',{name:'声明初检（离线）',exact:true}).click();await expect(page.locator('.collision-stage')).toHaveAttribute('data-phase','result');
 expect(await page.locator('.collision-stage').evaluate(el=>el.getAnimations({subtree:true}).length)).toBe(0);
});

test('dark theme and 200 percent content scale retain readable controls',async({page})=>{
 await seed(page,{theme:'night'});await page.goto('/#collision');await page.getByRole('button',{name:'声明初检（离线）',exact:true}).click();await expect(page.locator('.collision-result')).toBeVisible();
 await page.evaluate(()=>window.scrollTo(0,0));await page.screenshot({path:path.resolve('docs/screenshots/r3-collision-night.png'),fullPage:true});
 // CSS zoom verifies 2x content scaling; viewport cases separately verify reflow.
 await page.addStyleTag({content:'html { zoom: 2; }'});await noOverflow(page);await expect(page.locator('#collision-other')).toBeVisible();
 expect(await page.locator('.versus-card').first().evaluate(el=>el.getBoundingClientRect().width)).toBeGreaterThan(360);
 expect(await page.locator('.collision-result').evaluate(el=>el.getBoundingClientRect().width)).toBeGreaterThan(360);
 await page.evaluate(()=>window.scrollTo(0,0));await page.screenshot({path:path.resolve('docs/screenshots/r3-collision-scale-200.png'),fullPage:true});
});

test('empty workspace cannot start a collision, including after Escape',async({page})=>{
 await seed(page,{empty:true});await page.goto('/#collision');await expect(page.getByRole('button',{name:'声明初检（离线）',exact:true})).toBeDisabled();await page.keyboard.press('Escape');await expect(page.getByRole('button',{name:'声明初检（离线）',exact:true})).toBeDisabled();await noOverflow(page);
});

test('collision input and route changes invalidate pending work',async({page})=>{
 await seed(page);await page.goto('/#collision');
 await page.getByRole('button',{name:'声明初检（离线）',exact:true}).click();await page.locator('#collision-other').selectOption('design-2');await expect(page.locator('#collision-other')).toBeFocused();
 await page.waitForTimeout(900);await expect(page.locator('.collision-result')).toHaveCount(0);
 await page.getByRole('button',{name:'声明初检（离线）',exact:true}).click();await route(page,'home');await page.waitForTimeout(900);await route(page,'collision');await expect(page.locator('.collision-result')).toHaveCount(0);
});

for(const theme of ['paper','night'])test('key text and action contrast in '+theme,async({page})=>{
 await seed(page,{theme});await page.goto('/#collision');
 const ratios=await page.evaluate(()=>{
  const luminance=color=>{const rgb=color.match(/[\d.]+/g).slice(0,3).map(Number).map(v=>{v/=255;return v<=.04045?v/12.92:((v+.055)/1.055)**2.4});return rgb[0]*.2126+rgb[1]*.7152+rgb[2]*.0722};
  return ['.page-heading h1','.page-heading p','.collision-button','.versus-card p','#collision-status'].map(selector=>{
   const el=document.querySelector(selector);let parent=el,bg;while(parent){bg=getComputedStyle(parent).backgroundColor;if(bg!=='rgba(0, 0, 0, 0)'&&bg!=='transparent')break;parent=parent.parentElement}
   const a=luminance(getComputedStyle(el).color),b=luminance(bg);return {selector,ratio:(Math.max(a,b)+.05)/(Math.min(a,b)+.05)};
  });
 });
 for(const {selector,ratio} of ratios)expect(ratio,selector).toBeGreaterThanOrEqual(4.5);
});

test('bounded motion performance sample and no lingering animations',async({page},testInfo)=>{
 await seed(page);await page.goto('/');
 const navigation=await page.evaluate(async()=>{
  const samples=[];
  for(let i=0;i<20;i++){const start=performance.now();document.querySelector('[data-nav="'+(i%2?'home':'library')+'"]').click();await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));samples.push(performance.now()-start)}
  return samples;
 });
 await route(page,'collision');
 const motion=await page.evaluate(async()=>{
  const frames=[],longTasks=[];let previous=performance.now(),active=true;
  const observer=new PerformanceObserver(list=>longTasks.push(...list.getEntries().map(e=>({start:e.startTime,duration:e.duration}))));observer.observe({type:'longtask'});
  function frame(now){frames.push(now-previous);previous=now;if(active)requestAnimationFrame(frame)}requestAnimationFrame(frame);
  const start=performance.now();document.querySelector('[data-action="collide"]').click();
  await new Promise(resolve=>setTimeout(resolve,1200));active=false;observer.disconnect();
  return {elapsedMs:performance.now()-start,framesMs:frames,longTasks,remainingAnimations:document.querySelector('.collision-stage').getAnimations({subtree:true}).length};
 });
 expect(motion.remainingAnimations).toBe(0);
 const sorted=[...navigation].sort((a,b)=>a-b);
 const report={environment:await page.evaluate(()=>({userAgent:navigator.userAgent,hardwareConcurrency:navigator.hardwareConcurrency,viewport:[innerWidth,innerHeight],dpr:devicePixelRatio})),fixture:'6 synthetic records; sample only, not a device-wide performance guarantee',navigation:{samplesMs:navigation,p95Ms:sorted[Math.ceil(sorted.length*.95)-1]},motion};
 await testInfo.attach('r3-performance',{body:JSON.stringify(report,null,2),contentType:'application/json'});
 if(process.env.SPARK_BROWSER_CHANNEL==='msedge')require('node:fs').writeFileSync(path.resolve('docs/r3-performance-local.json'),JSON.stringify(report,null,2)+'\n');
});
