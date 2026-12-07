// 在装好的应用里跑跨域碰撞全流程（真实点击）。
const ROOT = 'E:\\工作\\【汐构科技】\\客户跟进\\AI闪光点\\skillhub-skill\\';
const targets = await (await fetch('http://127.0.0.1:9222/json')).json();
const page = targets.find(t => t.type === 'page' && t.webSocketDebuggerUrl);
const socket = new WebSocket(page.webSocketDebuggerUrl);
let nextId = 1;
const pending = new Map();
socket.addEventListener('message', e => {
  const m = JSON.parse(e.data);
  if (m.id && pending.has(m.id)) { pending.get(m.id).resolve(m); pending.delete(m.id); }
});
await new Promise(r => socket.addEventListener('open', r));
const send = (method, params) => new Promise(resolve => {
  const id = nextId++;
  pending.set(id, { resolve });
  socket.send(JSON.stringify({ id, method, params }));
});
await send('Runtime.enable', {});
const evaluate = async expression => {
  const r = await send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true });
  if (r.result?.exceptionDetails) throw new Error(r.result.exceptionDetails.exception?.description || 'eval failed');
  return r.result?.result?.value;
};
const wait = ms => new Promise(r => setTimeout(r, ms));
const log = [];

await evaluate("document.querySelector('#collision-backend').open=true");
await evaluate("window.SparkFusion.activate()");
await wait(4000);
log.push('连接: ' + await evaluate("(document.querySelector('#fusion-status')||{}).textContent"));
log.push('API 基址: ' + await evaluate("window.SparkFusion.resolveApiBase()"));

const A = JSON.stringify(ROOT + 'ast-static-scan-arch');
const B = JSON.stringify(ROOT + 'device-key-attestation');
await evaluate(`(()=>{const s=(id,v)=>{const e=document.querySelector('#'+id);e.value=v;e.dispatchEvent(new Event('input',{bubbles:true}));};
  s('fusion-a',${A});s('fusion-b',${B});s('fusion-goal','把静态分析里的证据链方法用到设备密钥证明上');return 1})()`);
await wait(500);
await evaluate("document.querySelector('[data-fusion=\"prepare\"]').click()");
for (let i = 0; i < 30 && !await evaluate("!!document.querySelector('[data-fusion=\"context\"]')"); i++) await wait(1000);
log.push('上下文按钮: ' + await evaluate("!!document.querySelector('[data-fusion=\"context\"]')"));
await evaluate("document.querySelector('[data-fusion=\"context\"]').click()");
for (let i = 0; i < 30 && !await evaluate("document.querySelector('#view').textContent.includes('结构落点')"); i++) await wait(1000);
log.push('结果: ' + await evaluate(`(()=>{const p=[...document.querySelectorAll('.fusion-panel')].find(x=>x.textContent.includes('结构落点'));
  if(!p)return '结构落点区块未出现';
  return JSON.stringify({verdict:((p.textContent.match(/判定：[^·]*·[^·]*·[^·]*/)||[''])[0]).trim(),
    ruleEmpty:document.querySelector('#view').textContent.includes('规则没有匹配方向'),
    surfaces:[...p.querySelectorAll('.fusion-hint p')].map(e=>e.textContent.slice(0,70))});})()`));
console.log(JSON.stringify({ log }, null, 1));
socket.close();
