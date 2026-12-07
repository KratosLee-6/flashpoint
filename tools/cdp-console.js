// 读取桌面壳页面的控制台输出与网络失败原因（诊断 WebView ↔ sidecar 连通性用）。
//   node tools/cdp-console.js [毫秒]
import { writeFileSync } from 'node:fs';

const window_ms = Number(process.argv[2] || 6000);
const targets = await (await fetch('http://127.0.0.1:9222/json')).json();
const page = targets.find(t => t.type === 'page' && t.webSocketDebuggerUrl);
const socket = new WebSocket(page.webSocketDebuggerUrl);
const lines = [];
await new Promise(resolve => socket.addEventListener('open', resolve));
socket.send(JSON.stringify({ id: 1, method: 'Runtime.enable' }));
socket.send(JSON.stringify({ id: 2, method: 'Log.enable' }));
socket.send(JSON.stringify({ id: 3, method: 'Network.enable' }));
socket.addEventListener('message', event => {
  const p = JSON.parse(event.data);
  if (p.method === 'Runtime.consoleAPICalled')
    lines.push(`[${p.params.type}] ` + p.params.args.map(a => a.value ?? a.description ?? '').join(' '));
  if (p.method === 'Runtime.exceptionThrown')
    lines.push('[exception] ' + (p.params.exceptionDetails.exception?.description || p.params.exceptionDetails.text));
  if (p.method === 'Log.entryAdded')
    lines.push(`[log:${p.params.entry.level}] ${p.params.entry.text}`);
  if (p.method === 'Network.loadingFailed')
    lines.push(`[net-failed] ${p.params.errorText} type=${p.params.type}`);
});
setTimeout(() => {
  console.log(lines.length ? lines.join('\n') : '（无控制台输出）');
  socket.close();
  process.exit(0);
}, window_ms);
