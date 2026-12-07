// 观察一次 activate() 是否真的发出了请求；以及 invoke 是否挂起。
//   node tools/cdp-net-watch.js
const requests = [];
const targets = await (await fetch('http://127.0.0.1:9222/json')).json();
const page = targets.find(t => t.type === 'page' && t.webSocketDebuggerUrl);
const socket = new WebSocket(page.webSocketDebuggerUrl);
const call = (id, method, params) => socket.send(JSON.stringify({ id, method, params }));
await new Promise(r => socket.addEventListener('open', r));
call(1, 'Network.enable');
socket.addEventListener('message', event => {
  const p = JSON.parse(event.data);
  if (p.method === 'Network.requestWillBeSent') requests.push('REQ ' + p.params.request.url);
  if (p.method === 'Network.loadingFailed') requests.push('FAIL ' + p.params.errorText);
  if (p.method === 'Network.responseReceived') requests.push('RES ' + p.params.response.status + ' ' + p.params.response.url);
  if (p.id === 2) {
    const value = p.result?.result?.value ?? p.result?.exceptionDetails?.text;
    requests.push('EVALUATE -> ' + value);
    setTimeout(() => {
      console.log(requests.join('\n') || '（无网络事件）');
      socket.close();
      process.exit(0);
    }, 4000);
  }
});
call(2, 'Runtime.evaluate', {
  expression: `(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
    const race=await Promise.race([window.__TAURI__.core.invoke('fusion_base_url').then(v=>'invoke:'+v), w(2500).then(()=>'invoke:HANG')]);
    window.SparkFusion.activate();
    await w(3000);
    return race;})()`,
  awaitPromise: true,
  returnByValue: true,
});
setTimeout(() => { console.log(requests.join('\n') || '（无网络事件）'); socket.close(); process.exit(0); }, 12000);
