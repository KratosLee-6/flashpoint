// DOM-adapter regression for delegated events. This does not replace real-browser layout tests.
// 39 号文迁移 A1：写入是异步的（桌面壳走 SQLite），所以断言前要把微任务队列排空。
const {test}=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs');
const flush=()=>new Promise(resolve=>setTimeout(resolve,0));
function harness(options={}){
  const handlers={},nodes=new Map(),timers=[],store=new Map(options.raw===undefined?[]:[["sparkroom-state-v1",options.raw]]);let writes=0,fail=false;
  function node(){return {innerHTML:'',textContent:'',dataset:{},disabled:false,open:false,classList:{toggle(){},add(){},remove(){}},setAttribute(){},addEventListener(){},close(){this.open=false},showModal(){this.open=true},focus(){}}}
  const document={hidden:false,body:{dataset:{}},querySelector(s){if(s==='dialog[open]')return null;if(!nodes.has(s))nodes.set(s,node());return nodes.get(s)},querySelectorAll(){return []},addEventListener(type,fn){(handlers[type]||=[]).push(fn)}};
  const context={document,console,Date,Intl,JSON,Map,Set,URL,Blob,TextEncoder,setTimeout(fn){timers.push(fn);return timers.length},clearTimeout(){},location:{hash:'#home',protocol:'file:'},history:{replaceState(){}},navigator:{},localStorage:{getItem:k=>store.get(k)||null,setItem(k,v){if(fail)throw Error('quota');writes++;store.set(k,v)},removeItem:k=>store.delete(k)}};
  context.window=context;context.globalThis=context;context.addEventListener=()=>{};context.matchMedia=()=>({matches:false,addEventListener(){}});context.scrollTo=()=>{};context.SPARK_SEED={records:[]};vm.createContext(context);
  for(const file of ['skills.js','core.js','storage.js','runtime.js','app.js'])vm.runInContext(fs.readFileSync(__dirname+'/'+file,'utf8'),context);
  function click(dataset){const el={dataset,disabled:false};for(const fn of handlers.click||[])fn({target:{closest:()=>el},preventDefault(){}})}
  return {raw:()=>store.get("sparkroom-state-v1"),click,handlers,nodes,writes:()=>writes,fail:()=>{fail=true},read:()=>JSON.parse(store.get('sparkroom-state-v1'))};
}
test('100 navigation renders retain a single delegated click handler and one write per toggle',async()=>{
  const h=harness();for(let i=0;i<100;i++)h.click({nav:i%2?'settings':'home'});
  await flush();
  assert.equal(h.handlers.click.length,1);assert.equal(h.writes(),0);
  h.click({action:'toggle-sound'});await flush();
  assert.equal(h.writes(),1);assert.equal(h.read().settings.sound,true);
  h.click({action:'toggle-sound'});await flush();
  assert.equal(h.writes(),2);assert.equal(h.read().settings.sound,false);
});
test('two toggles in a row both land instead of the second overwriting the first',async()=>{
  // 保存是异步的；若 save() 在调用时就抓取 data 快照，第二次会带着旧数据提交、
  // 把第一次整份盖掉。app.js 的做法是执行时才读 data，这里锁住该行为。
  const h=harness();
  h.click({action:'toggle-sound'});h.click({theme:'night'});
  await flush();
  const stored=h.read();
  assert.equal(stored.settings.sound,true);
  assert.equal(stored.settings.theme,'night');
});
test('failed preference persistence displays failure rather than success',async()=>{
  const h=harness();await flush();h.fail();h.click({action:'toggle-sound'});
  await flush();
  assert.equal(h.writes(),0);assert.match(h.nodes.get('#toast').textContent,/保存失败/);
});

test('damaged stored data is preserved when a preference is changed',async()=>{
  const h=harness({raw:'{damaged-backup'});
  await flush();h.click({action:'toggle-sound'});
  await flush();
  assert.equal(h.raw(),'{damaged-backup');
  assert.equal(h.writes(),0);
});

// Service Worker 预缓存资产必须全部能被浏览器测试服务器供应（2026-10-12）。
// spark-fx.js 进 sw.js ASSETS 时 server.cjs 白名单没跟上：SW install 撞 404 永不完成，
// serviceWorker.ready 挂死，recovery 全套 8 条静默超时。这类缺口要在 node 层守，
// 不能指望「跑一遍就知道」。
test('every precached asset is served by the browser test fixture',()=>{
  const sw=fs.readFileSync(__dirname+'/sw.js','utf8');
  const assets=JSON.parse(sw.match(/const ASSETS=(\[.*?\]);/s)[1]);
  const server=fs.readFileSync(__dirname+'/tests/ui/server.cjs','utf8');
  const served=server.match(/const assets=new Set\(\[([^\]]*)\]\)/)[1]
    .split(',').map(s=>s.trim().replace(/^'|'$/g,''));
  const special=['seed.js','sw.js']; // server.cjs 有专属分支，不在白名单集合里
  const missing=assets.filter(a=>a!=='./').map(a=>a.slice(2))
    .filter(name=>!special.includes(name)&&!served.includes(name));
  assert.deepEqual(missing,[],'SW 预缓存里有测试服务器 404 的文件——SW install 会挂死');
});
