// 39 号文迁移 A1：storage 的 interface 改为 Promise（桌面壳走 SQLite），
// 并新增「连续写入按序排队」的断言——否则两次保存会拿同一个 expected 去 CAS。
const {test}=require('node:test');
const assert=require('node:assert/strict');
const S=require('./core.js');
const {KEY,PREVIOUS,createWorkspace}=require('./storage.js');
function fixture(raw=null,{async=false,delay=0}={}){
 const values=new Map(raw===null?[]:[[KEY,raw]]);let failRead=false,failKey=null,failOnce=0,order=[];
 const wrap=fn=>async?new Promise((resolve,reject)=>setTimeout(()=>{try{resolve(fn())}catch(e){reject(e)}},delay)):Promise.resolve().then(fn);
 const store={
  getItem(k){order.push('get:'+k);if(failRead)throw Error('storage disabled');return wrap(()=>values.get(k)??null)},
  setItem(k,v){order.push('set:'+k);if(failOnce>0){failOnce--;throw Error('quota')}if(k===failKey)throw Error('quota');return wrap(()=>{values.set(k,v)})}
 };
 const initial=()=>S.initial({records:[S.makeRecord({id:'seed',title:'Synthetic seed'})]});
 const workspace=createWorkspace({storage:()=>store,initial,validate:S.validateState});
 return {workspace,values,initial,order,writeOrder:()=>order.filter(x=>x.startsWith('set:')),
  failRead:()=>{failRead=true},failWrite:k=>{failKey=k},failNextWrite:()=>{failOnce++}};
}
test('first run stays unwritten until an explicit save',async()=>{const f=fixture();await f.workspace.reload();assert.equal(f.workspace.snapshot().recovery,false);assert.equal(f.values.size,0);const next=f.workspace.snapshot().state;next.settings.sound=true;await f.workspace.commit(next);assert.equal(JSON.parse(f.values.get(KEY)).revision,1)});
test('a workspace that was never reloaded refuses to write',async()=>{const f=fixture();await assert.rejects(f.workspace.commit(f.initial()),/重试读取/);assert.equal(f.values.size,0)});
for(const raw of ['{broken','',JSON.stringify({version:99,records:[]})])test('invalid stored data is protected: '+raw,async()=>{const f=fixture(raw);await f.workspace.reload();assert.equal(f.workspace.snapshot().recovery,true);await assert.rejects(f.workspace.commit(f.initial()),/恢复保护/);assert.equal(f.values.get(KEY),raw)});
test('blocked storage access stays read-only and retryable',async()=>{const f=fixture();f.failRead();const state=await f.workspace.reload();assert.equal(state.readable,false);await assert.rejects(f.workspace.replace(f.initial(),state.raw),/重试读取/);assert.equal(f.values.size,0)});
test('restoring from damaged state saves exact original bytes before replacement',async()=>{const f=fixture('{broken');await f.workspace.reload();await f.workspace.replace(f.initial(),'{broken');assert.equal((await f.workspace.previous()).raw,'{broken');assert.equal(f.workspace.snapshot().recovery,false);assert.equal(JSON.parse(f.values.get(KEY)).records[0].id,'seed')});
for(const key of [KEY,PREVIOUS])test('restore quota failure retains main value: '+key,async()=>{const f=fixture('{broken');await f.workspace.reload();f.failWrite(key);await assert.rejects(f.workspace.replace(f.initial(),'{broken'),/quota/);assert.equal(f.values.get(KEY),'{broken');assert.equal(f.workspace.snapshot().recovery,true)});
test('failed normal commit preserves persisted and in-memory state',async()=>{const f=fixture();await f.workspace.reload();const before=f.workspace.snapshot();f.failWrite(KEY);const next=f.workspace.snapshot().state;next.settings.sound=true;await assert.rejects(f.workspace.commit(next),/保存失败/);assert.deepEqual(f.workspace.snapshot(),before);assert.equal(f.values.has(KEY),false)});
test('restore preview cannot replace a newer tab write',async()=>{const f=fixture();await f.workspace.reload();const newer=JSON.stringify(f.initial());f.values.set(KEY,newer);await assert.rejects(f.workspace.replace(f.initial(),null),/另一窗口/);assert.equal(f.values.get(KEY),newer);assert.equal(f.values.has(PREVIOUS),false)});
test('normal stale writes are rejected until reload',async()=>{const f=fixture();await f.workspace.reload();f.values.set(KEY,JSON.stringify(f.initial()));await assert.rejects(f.workspace.commit(f.initial()),/另一窗口/);await f.workspace.reload();await f.workspace.commit(f.workspace.snapshot().state)});

test('rapid successive saves all land instead of tripping the stale-write guard',async()=>{
 // 真机上手连点收藏/切换偏好会连着调 save()；若写入并发，后一次会拿旧的 expected 去 CAS，
 // 被误判成「另一窗口已更新」。写队列必须让它们按序完成（后写覆盖先写）。
 const f=fixture(null,{async:true,delay:2});
 await f.workspace.reload();
 const first=f.workspace.snapshot().state;first.settings.sound=true;
 const second=f.workspace.snapshot().state;second.settings.theme='night';
 const third=f.workspace.snapshot().state;third.records.unshift(S.makeRecord({id:'new',title:'新记录'}));
 await Promise.all([f.workspace.commit(first),f.workspace.commit(second),f.workspace.commit(third)]);
 const stored=JSON.parse(f.values.get(KEY));
 // 三个候选都取自同一份内存快照（storage 层不知道调用方的意图），所以是后写覆盖先写：
 // 最终落盘 = 第三个候选。真正要证明的是三次写入都发生了、且没有任何一次被误判为陈旧。
 assert.equal(stored.records[0].id,'new');
 assert.equal(stored.settings.theme,'paper');
 // revision 来自调用方候选（每个候选都取自同一份 revision=0 快照），
 // 并发保护靠的是 CAS 比对 raw 字符串，不是 revision——所以这里是 1 而非 3。
 assert.equal(stored.revision,1);
 assert.deepEqual(f.writeOrder(),['set:'+KEY,'set:'+KEY,'set:'+KEY]);
});
test('a failed save does not block the saves queued behind it',async()=>{
 const f=fixture(null,{async:true,delay:1});
 await f.workspace.reload();
 f.failNextWrite();
 const broken=f.workspace.snapshot().state;broken.settings.sound=true;
 const after=f.workspace.snapshot().state;after.settings.theme='night';
 const first=f.workspace.commit(broken);
 const second=f.workspace.commit(after);
 await assert.rejects(first,/保存失败/);
 await second;
 assert.equal(JSON.parse(f.values.get(KEY)).settings.theme,'night');
});
test('export/import retains all contracts and lineage',()=>{const state=fixture().initial();state.records.push(S.makeRecord({id:'child',parents:['seed'],title:'Derived',body:'line 1\nline 2'}));assert.deepEqual(S.readBackup(JSON.stringify(S.exportPayload(state))),state)});
for(const [name,change] of [
 ['duplicate IDs',s=>s.records.push({...s.records[0]})],
 ['missing parent',s=>s.records[0].parents=['missing']],
 ['cycle',s=>s.records[0].parents=['seed']],
 ['unsupported version',s=>s.version=2],
 ['invalid settings',s=>s.settings.sound='yes']
])test('invalid backup leaves workspace intact: '+name,()=>{const f=fixture();const state=f.initial();change(state);assert.throws(()=>S.readBackup(JSON.stringify({format:'sparkroom-backup',state})));assert.equal(f.values.size,0)});
for(const input of ['null','{broken','{}'])test('invalid backup envelope: '+input,()=>assert.throws(()=>S.readBackup(input)));
test('backup limit uses UTF-8 bytes',()=>assert.throws(()=>S.readBackup('中'.repeat(14000000)),/40 MB/));
