// 融合工作台的 API 基址解析回归：桌面壳（Tauri）必须指向 sidecar 端口，
// 启动脚本浏览器保持同源，单文件离线版仍然明确拒绝。
// 这是纯函数层回归，不替代真机安装包验收。
const {test}=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs');

function harness({protocol='tauri:',hostname='localhost',invoke}={}){
  const calls=[];
  const context={
    console,JSON,URL,Blob,TextEncoder,Date,Intl,Map,Set,
    setTimeout(){},clearTimeout(){},
    location:{protocol,hostname},
    crypto:{randomUUID:()=>'00000000-0000-4000-8000-000000000000'},
  };
  if(invoke!==undefined)context.__TAURI__={core:{invoke(cmd){calls.push(cmd);return invoke(cmd)}}};
  context.window=context;context.globalThis=context;
  vm.createContext(context);
  vm.runInContext(fs.readFileSync(__dirname+'/fusion-ui.js','utf8'),context);
  return {resolve:context.window.SparkFusion.resolveApiBase,calls};
}

test('browser launched by 启动闪光点.cmd keeps the same-origin API base',async()=>{
  const h=harness({protocol:'http:',hostname:'127.0.0.1'});
  assert.equal(await h.resolve(),'');
  assert.equal(h.calls.length,0,'browser path must not depend on the shell command');
});

test('desktop shell resolves the sidecar base from the Rust port single source',async()=>{
  const h=harness({invoke:async()=>'http://127.0.0.1:4199'});
  assert.equal(await h.resolve(),'http://127.0.0.1:4199');
  assert.deepEqual(h.calls,['fusion_base_url']);
});

test('WebView2 http://tauri.localhost origin is treated as the desktop shell',async()=>{
  const h=harness({protocol:'http:',hostname:'tauri.localhost',invoke:async()=>'http://127.0.0.1:4199'});
  assert.equal(await h.resolve(),'http://127.0.0.1:4199');
});

test('a shell that returns a non-loopback base is refused',async()=>{
  const h=harness({invoke:async()=>'http://fusion.example.com'});
  await assert.rejects(h.resolve(),/桌面壳未返回本机融合服务地址/);
});

test('a shell without the port command fails closed instead of guessing a port',async()=>{
  const h=harness({invoke:async()=>{throw Error('command not found')}});
  await assert.rejects(h.resolve(),/桌面壳未返回本机融合服务地址/);
});

test('offline single-file build keeps the启动脚本 guidance and sends no request',async()=>{
  const h=harness({protocol:'file:',hostname:''});
  await assert.rejects(h.resolve(),/启动闪光点/);
  assert.equal(h.calls.length,0);
});

// ── 推理参数必须真的被发出去（2026-10-01）────────────────────────────
// 引擎层只测了一半：thinking_option() 造得出请求体，不代表界面这三个请求带了它。
// 漏带的症状极难查——用户选了「关闭推理」，模型照旧把预算烧在推理链上，
// 产品只报「输出被截断」，看起来像是模型弱。
//
// 未选择时必须是 null 而不是 ''：空串会被 thinking_option 判为非法值直接拒绝。
test('every model request carries the reasoning choice, and 未选择 means null',()=>{
  const source = fs.readFileSync(__dirname+'/fusion-ui.js','utf8');
  const routes = [
    ["api('preflight',{", "allow_billable_probe:true,thinking:state.form.thinking||null"],
    ["api('run',{", "api_key:key,thinking:state.form.thinking||null"],
    ["api('fill',{", "api_key:key,thinking:state.form.thinking||null"],
  ];
  for (const [call, tail] of routes) {
    const at = source.indexOf(call);
    assert.notEqual(at, -1, `fusion-ui.js 里找不到 ${call}`);
    const window = source.slice(at, at + 400);
    assert.ok(window.includes(tail), `${call} 必须带上 thinking，且未选择时为 null`);
  }
});

test('the reasoning selector offers intensity levels for always-thinking models',()=>{
  const source = fs.readFileSync(__dirname+'/fusion-ui.js','utf8');
  for (const level of ['disabled','enabled','low','high','max']) {
    assert.ok(source.includes(`value="${level}"`),
      `推理下拉必须提供 ${level}：glm-5.3 这类始终思考型模型只认强度，不认关闭`);
  }
  assert.ok(/始终思考型模型/.test(source),
    '界面上必须写明「始终思考型模型不能选关闭推理」，否则用户只会看到 400');
});

// 认领 ≠ 结论（2026-10-01 决定性负向证据）
//
// 换一对毫不相干的材料（consent-default-deny × outline-writer）重跑，
// 通过时的五类分布与原材料对**完全相同**：{beats_A:1, beats_B:1, independent_usable:1}。
// 契约强制「恰好 A/B/C 三个候选」，模型唯一的选择自由只是「哪个方向认领哪一类」，
// 而它每次都选同一个映射——**这组分布是契约结构的产物，不携带关于材料的信息**。
//
// 所以界面上「比 A 好」这类芯片旁边必须写清它是自认；否则用户会读成结论。
// 这条守卫就是为了防止那句话以后被改回"评估结果"的说法。
test('the five-class chips are labelled as a claim, not a verdict',()=>{
  const source = fs.readFileSync(__dirname+'/fusion-ui.js','utf8');
  assert.ok(/模型自认，不是结论/.test(source),
    '五类芯片旁必须写明「模型自认，不是结论」');
  assert.ok(/不携带关于材料的信息/.test(source),
    '必须写明认领不携带关于材料的信息——这是实测出来的，不是推测');
  assert.ok(/只有对照实验能回答/.test(source),
    '必须指向真正的证据来源：对照实验');
  assert.ok(/认领：/.test(source), '芯片前缀仍应保留「认领：」');
});

test('the class caveat is absent when no class was claimed',()=>{
  const source = fs.readFileSync(__dirname+'/fusion-ui.js','utf8');
  // 未认领类别时不该挂一段解释认领不可信的说明
  assert.ok(/const classCaveat = chips/.test(source),
    '说明应当条件显示：没有认领时不必解释认领为何不可信');
});

// 作用域守卫：fusion-ui.js 是一个 IIFE，内部没有 S 这个别名（那是 app.js 的）。
// 写成裸 `S.xxx` 只会在运行到那一行时抛 ReferenceError，表现为「连接不上本机服务」，
// 极难定位——所以在这里静态拦住。
test('cross-file globals are read through window.Spark, never through a bare alias',()=>{
  const source = require('node:fs').readFileSync(__dirname + '/fusion-ui.js', 'utf8');
  const bare = [...source.matchAll(/(?<![.\w])S\.[A-Za-z_$][\w$]*/g)].map(m => m[0]);
  assert.deepEqual([...new Set(bare)], [], 'fusion-ui.js 里不能出现裸 S.xxx（应写成 window.Spark.xxx）');
});
test('model access is read through the documented core interface',()=>{
  const S = require('./core.js');
  assert.equal(typeof S.modelAccess.read, 'function');
  assert.equal(typeof S.modelAccess.takeKey, 'function');
  const source = require('node:fs').readFileSync(__dirname + '/fusion-ui.js', 'utf8');
  assert.ok(source.includes('window.Spark.modelAccess'), '必须经由 core 的内存持有者取用密钥');
});

// Tauri 桥优先于 origin 形态：tauri dev 下页面 origin 是开发服务器，
// 若先判「回环浏览器」就会同源请求打到 dev server，融合服务连不上。
test('a Tauri bridge wins over a loopback dev-server origin',async()=>{
  const h=harness({protocol:'http:',hostname:'127.0.0.1',invoke:async()=>'http://127.0.0.1:4199'});
  assert.equal(await h.resolve(),'http://127.0.0.1:4199');
  assert.deepEqual(h.calls,['fusion_base_url']);
});
test('a loopback page without a Tauri bridge stays same-origin',async()=>{
  const h=harness({protocol:'http:',hostname:'127.0.0.1'});
  assert.equal(await h.resolve(),'');
  assert.deepEqual(h.calls,[]);
});

// ── 45 号文批次 3c/3d：物化逐项展开 + SkillHub 在线搜索的诚实标注 ──
// 逐项结果来自 selftest 自报；SkillHub 块必须写明出网范围与「不发材料/不调模型/不产生费用」。
test('skillhub panel states the egress boundary and never hides the cost model',()=>{
  const source = require('node:fs').readFileSync(__dirname + '/fusion-ui.js', 'utf8');
  assert.ok(source.includes('只访问 api.skillhub.cn'), '必须写明唯一的出网主机');
  assert.ok(source.includes('不发送你的任何材料'), '必须写明不外发用户材料');
  assert.ok(source.includes('不产生费用'), '必须写明下载不产生模型费用');
  assert.ok(source.includes('只读取不执行'), '必须写明下载内容不执行');
});
test('selftest checks render per-item and degrade honestly without protocol lines',()=>{
  const source = require('node:fs').readFileSync(__dirname + '/fusion-ui.js', 'utf8');
  assert.ok(source.includes('fusion-selftest-checks'), '逐项列表必须有自己的渲染');
  assert.ok(source.includes('由 selftest 自报'), '逐项结果必须标明是自报，不是独立证明');
  assert.match(source,/checks\.length\?`/, '没有协议行时必须回退整体输出，不得画成全部通过');
});

// 实机验收发现（2026-10-12）：quick-run 在库存/发送阶段抛错时 pending 卡死，
// 表单整体禁用直到刷新。修复后 quick-run 与 run 共享同一恢复语义。
test('quick-run failures share the run recovery semantics (no stuck pending)',()=>{
  const source = require('node:fs').readFileSync(__dirname + '/fusion-ui.js', 'utf8');
  assert.match(source, /if\(name==='run'\|\|name==='quick-run'\)\{/,
    'quick-run 失败必须走与 run 相同的恢复分支');
});

test('api() bounds every request with a timeout so a dead socket cannot brick the form',()=>{
  const source = require('node:fs').readFileSync(__dirname + '/fusion-ui.js', 'utf8');
  assert.match(source, /AbortSignal\.timeout\(limits\[action\]\?\?20000\)/,
    'api() 必须带超时（ack 丢失时走 request_id 恢复，而不是永久等待）');
  assert.match(source, /run:30000/, 'run ack 单独给 30s');
  assert.match(source, /packages:60000/, '大包上传单独给 60s');
});

// ── Phase 3（2026-11-01）：切片物化入口的诚实标注与发送形状 ──
// 绑定身份由服务端计算，客户端只送 spec/夹具名；物化请求在已绑定时
// 才附带 slice_manifest/grader_src/slice_fixtures。
test('slice bind sends spec and fixture names only, never self-reported binding identity',()=>{
  const source = require('node:fs').readFileSync(__dirname + '/fusion-ui.js', 'utf8');
  assert.match(source, /api\('slice\/manifest',\{orientation,packet_sha256:[^}]*spec,fixture_names:fixtures\.map\(f=>f\.name\)\}\)/,
    '绑定请求只带 orientation/packet 指纹/spec/夹具名——packet+候选+标题由服务端计算');
  assert.ok(!/candidate_title:\s*/.test(source), '客户端不得自报候选标题等绑定身份');
});
test('materialize carries slice fields only when a slice is bound',()=>{
  const source = require('node:fs').readFileSync(__dirname + '/fusion-ui.js', 'utf8');
  assert.match(source, /slice&&slice\.manifest\?\{slice_manifest:slice\.manifest,grader_src/,
    '物化请求必须在已绑定切片时附带 manifest/判分器/夹具');
});
test('behavior verdict renders separately and is labeled as neither truth nor value',()=>{
  const source = require('node:fs').readFileSync(__dirname + '/fusion-ui.js', 'utf8');
  assert.match(source, /report\.behavior\?/, '物化报告必须渲染行为判分');
  assert.ok(source.includes('它不是独立真值，也不证明融合价值'),
    '行为判分必须标注：不是独立真值、不证明融合价值');
  assert.ok(source.includes('value_verified 恒为 false'), '切片入口必须写明价值边界');
});
