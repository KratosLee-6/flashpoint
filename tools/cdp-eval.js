// 对 Tauri 的 WebView2 做实机校验：通过 CDP 连上正在运行的桌面壳，
// 在真实渲染上下文里求值，检查 window.__TAURI__、界面状态与 SQLite 往返。
//   node tools/cdp-eval.js "<js 表达式>"
//   node tools/cdp-eval.js --file <js 文件>
import { readFileSync } from 'node:fs';

const targets = await (await fetch('http://127.0.0.1:9222/json')).json();
const page = targets.find(t => t.type === 'page' && t.webSocketDebuggerUrl);
if (!page) { console.error('找不到可调试的页面目标'); process.exit(2); }

const [, , mode, arg] = process.argv;
const expression = mode === '--file' ? readFileSync(arg, 'utf8') : arg ?? mode;

const socket = new WebSocket(page.webSocketDebuggerUrl);
const result = await new Promise((resolve, reject) => {
  const timer = setTimeout(() => reject(new Error('CDP 90s 无响应')), 90000);
  socket.addEventListener('open', () => {
    socket.send(JSON.stringify({
      id: 1,
      method: 'Runtime.evaluate',
      params: { expression, awaitPromise: true, returnByValue: true },
    }));
  });
  socket.addEventListener('message', event => {
    const payload = JSON.parse(event.data);
    if (payload.id !== 1) return;
    clearTimeout(timer);
    resolve(payload.result ?? payload);
  });
  socket.addEventListener('error', reject);
});
socket.close();

if (result.exceptionDetails) {
  console.error('页面内抛错：', result.exceptionDetails.exception?.description || result.exceptionDetails.text);
  process.exit(1);
}
console.log(typeof result.result.value === 'string' ? result.result.value : JSON.stringify(result.result.value, null, 2));
