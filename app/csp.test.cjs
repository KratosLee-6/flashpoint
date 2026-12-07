// CSP 回归：页面自带一条 meta CSP，它与 Tauri 注入的 CSP **叠加**生效。
// 2026-09-30 实测踩过这个坑——index.html 里写的是 connect-src 'self'，
// 于是桌面壳既发不出本机融合服务请求，Tauri IPC 也只能用自定义协议那条路，
// 一旦 WebView 退回 postMessage 通路就全线断掉。壳内功能必须能连回环。
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');

const html=fs.readFileSync(path.resolve(__dirname,'index.html'),'utf8');
const csp=/<meta http-equiv="Content-Security-Policy" content="([^"]+)"/.exec(html);
const connect=/connect-src ([^;]+)/.exec(csp?csp[1]:'');

test('the page declares a Content-Security-Policy at all',()=>{
  assert.ok(csp,'index.html 必须自带 CSP');
});

test('connect-src permits the loopback fusion service',()=>{
  assert.ok(connect,'CSP 必须声明 connect-src');
  assert.match(connect[1],/http:\/\/127\.0\.0\.1:\*/,'本机融合服务在回环端口上');
  assert.match(connect[1],/http:\/\/localhost:\*/);
});

test('connect-src permits the Tauri IPC fallback host',()=>{
  assert.ok(connect);
  assert.match(connect[1],/ipc:/,'Tauri IPC 回退到 postMessage 时走 ipc://localhost');
  assert.match(connect[1],/http:\/\/ipc\.localhost/);
});

test('connect-src still refuses arbitrary remote origins',()=>{
  assert.ok(connect);
  assert.ok(!/https?:\/\*/.test(connect[1]),'不得用通配主机放开任意外联');
  assert.ok(!/connect-src[^;]*\*/.test(csp[1].replace(/http:\/\/127\.0\.0\.1:\*/g,'').replace(/http:\/\/localhost:\*/g,'')),
            '除回环外不得有通配来源');
});

test('the offline single-file build carries the same policy',()=>{
  const standalone=fs.readFileSync(path.resolve(__dirname,'闪光点-离线版.html'),'utf8');
  assert.ok(standalone.includes('http://127.0.0.1:*'),'单文件离线版必须带同一条 CSP，否则两处分叉');
});
