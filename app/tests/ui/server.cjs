// Loopback-only test fixture. It never serves the private bundled seed.
const http=require('node:http'),fs=require('node:fs'),path=require('node:path');
const root=path.resolve(__dirname,'../..');
const S=require('../../core.js');
const seed={records:[S.makeRecord({id:'fixture-note',title:'验收资料',body:'Only synthetic evidence.',project:'Synthetic',created:'2026-09-20T00:00:00Z',updated:'2026-09-20T00:00:00Z'})]};
const seedSource='window.SPARK_SEED = '+JSON.stringify(seed)+';\n';
const work=path.join(root,'.test-workspace');fs.mkdirSync(work,{recursive:true});
const oldSeed=fs.readFileSync(path.join(root,'seed.js'),'utf8').replaceAll('</script','<\\/script');
const standalone=fs.readFileSync(path.join(root,'闪光点-离线版.html'),'utf8');
if(!standalone.includes(oldSeed))throw Error('Rebuild the standalone before browser tests');
fs.writeFileSync(path.join(work,'standalone.html'),standalone.replace(oldSeed,seedSource));
let version=1,failInstall=false;
const assets=new Set(['index.html','skills.js','core.js','storage.js','runtime.js','spark-fx.js','fusion-ui.js','app.js','styles.css','manifest.webmanifest','icon.svg','icon-192.png','icon-512.png']);
const types={'.js':'text/javascript','.html':'text/html; charset=utf-8','.css':'text/css','.svg':'image/svg+xml','.png':'image/png','.webmanifest':'application/manifest+json'};
http.createServer(async(req,res)=>{
 const url=new URL(req.url,'http://127.0.0.1:4329');
 if(url.pathname==='/__test/control'&&req.method==='POST'){
  let input='';for await(const chunk of req)input+=chunk;
  const data=JSON.parse(input);version=data.version;failInstall=Boolean(data.failInstall);res.end('ok');return;
 }
 const name=decodeURIComponent(url.pathname).replace(/^\//,'')||'index.html';
 res.setHeader('Cache-Control','no-store');
 res.setHeader('Content-Type',types[path.extname(name)]||'text/plain');
 if(name==='seed.js'){res.end(seedSource);return}
 if(name==='sw.js'){
  const source=fs.readFileSync(path.join(root,'sw.js'),'utf8').replace(/const CACHE='[^']+'/,"const CACHE='sparkroom-test-"+version+"'");res.end(source);return;
 }
 if(name==='storage.js'&&failInstall){res.writeHead(503);res.end('Synthetic installation failure');return}
 if(!assets.has(name)){res.writeHead(404);res.end();return}
 res.end(fs.readFileSync(path.join(root,name)));
}).listen(4329,'127.0.0.1');
