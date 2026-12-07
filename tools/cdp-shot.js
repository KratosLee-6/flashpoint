// 截取 Tauri 窗口当前画面，用于视觉自查。
//   node tools/cdp-shot.js <输出 png 路径>
import { writeFileSync } from 'node:fs';

const [, , out] = process.argv;
const targets = await (await fetch('http://127.0.0.1:9222/json')).json();
const page = targets.find(t => t.type === 'page' && t.webSocketDebuggerUrl);
if (!page) { console.error('找不到可调试的页面目标'); process.exit(2); }

const socket = new WebSocket(page.webSocketDebuggerUrl);
const call = (id, method, params) => new Promise((resolve, reject) => {
  const timer = setTimeout(() => reject(new Error(method + ' 15s 无响应')), 15000);
  const listener = event => {
    const payload = JSON.parse(event.data);
    if (payload.id !== id) return;
    clearTimeout(timer);
    socket.removeEventListener('message', listener);
    payload.error ? reject(new Error(JSON.stringify(payload.error))) : resolve(payload.result);
  };
  socket.addEventListener('message', listener);
  socket.send(JSON.stringify({ id, method, params }));
});

await new Promise(resolve => socket.addEventListener('open', resolve));
const shot = await call(1, 'Page.captureScreenshot', { format: 'png' });
writeFileSync(out, Buffer.from(shot.data, 'base64'));
socket.close();
console.log(out);
