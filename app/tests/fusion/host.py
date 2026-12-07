"""Synthetic-only browser host. Uses the production API and a loopback mock provider."""
import json
from pathlib import Path
import shutil
import sys
import tempfile
import threading
import time
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

APP=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(APP.parent))
from app.fusion import server
from app.fusion.test_fusion import proposed
from app.fusion.test_deliverables import write_synthetic_deliverable
from app.fusion.test_reviews import write_synthetic_review
from app.fusion.deliverables import COMPARISON_ARMS

root=APP/'.test-workspace'/'fusion'
assets=root/'assets'
assets.mkdir(parents=True,exist_ok=True)
for name in server.ASSETS-{'seed.js'}:
    shutil.copyfile(APP/name,assets/name)
(assets/'seed.js').write_text('window.SPARK_SEED={records:[]};',encoding='utf-8')
for label in ['a','b']:
    path=root/label
    path.mkdir(exist_ok=True)
    (path/'SKILL.md').write_text('# Synthetic teaching practice\nSee [guide](shared/guide.md)\n',encoding='utf-8')
shared=root/'shared'
shared.mkdir(exist_ok=True)
(shared/'guide.md').write_text('# Synthetic feedback\nExplain practice errors with targeted feedback.\n',encoding='utf-8')
deliverables_temp=tempfile.TemporaryDirectory(prefix='spark-synthetic-deliverables-')
write_synthetic_deliverable(deliverables_temp.name,
    comparison=[{'arm': arm, 'passed': index, 'functional_total': index * 5, 'failures': 6 - index}
                for index, arm in enumerate(COMPARISON_ARMS)],
    title='Synthetic <img src=x onerror="window.deliverableXss=1"> Skill',
    mechanism='Synthetic comparison <script>window.deliverableXss=2</script>',
    workflow=['Synthetic <svg onload="window.deliverableXss=3"> source', 'Return a sourced observation'],
    limitations=['Synthetic <a href="javascript:alert(1)">limitation</a>; no human verification.'])
write_synthetic_deliverable(deliverables_temp.name, 'synthetic-no-evidence', report=False, status='reviewed_smoke_pass')
write_synthetic_deliverable(deliverables_temp.name, 'synthetic-invalid', value_verified=True)
review_experiments=write_synthetic_review(Path(deliverables_temp.name)/'frozen', deliverables_temp.name)
workspace=server.Workspace(deliverables_root=deliverables_temp.name, review_experiments=review_experiments)

class Model(BaseHTTPRequestHandler):
    def log_message(self,*_):pass
    def do_POST(self):
        body=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        model=body['model']
        # 探针按「固定 JSON 测试句」识别（engine.probe_model 的契约），不绑 max_tokens：
        # 2026-09-30 探针预算 32→256（小模型 32 连 {"ok":true} 都写不完），绑数字会让
        # mock 把探针当融合请求、回完整候选 → 29 个浏览器用例集体误报「连接失败」。
        if any(m.get('content') == 'Return exactly this JSON object: {"ok":true}'
               for m in body.get('messages', [])):
            data=json.dumps({'choices':[{'finish_reason':'stop','message':{'content':'{"ok":true}'}}]}).encode()
            self.send_response(200);self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data)
            return
        # 分段转正（426c932）后一次 run 串行发 7 个请求；sleep 若仍按单请求 2s/4s，
        # 'slow' 一次要 14s——超出用例等待窗（fusion.spec 10s），且服务端 running
        # 泄漏到下一用例（prepare 被"已有模型请求"挡住，连锁误报）。按 7 段等比缩到
        # 0.3s/0.6s，恢复"单请求 2s/4s"时代的总时序量级。
        if model=='slow':time.sleep(0.3)
        if model=='slow-recovery':time.sleep(0.6)
        if model=='failure':
            self.send_response(500);self.end_headers();return
        result=proposed(workspace.packet)
        for profile in result['profiles']:
            profile['missing'] += workspace.packet['known_gaps'][profile['parent']]
        if model=='invalid':result['candidates'][0]['contribution_a']['evidence'][0]['quote']='invented quote'
        data=json.dumps({'choices':[{'finish_reason':'stop','message':{'content':json.dumps(result)}}]}).encode()
        self.send_response(200);self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data)

provider=ThreadingHTTPServer(('127.0.0.1',4331),Model)
threading.Thread(target=provider.serve_forever,daemon=True).start()
large=root/'large'
large.mkdir(exist_ok=True)
(large/'SKILL.md').write_text('# Synthetic teaching\nSee [library](vendor.min.js)\nSee [missing](references/missing.md)\n',encoding='utf-8')
(large/'vendor.min.js').write_text('PRIVATE_SYNTHETIC_VENDOR_BODY;'*12000,encoding='utf-8')
(large/'notes.md').write_text('# Synthetic knowledge\nSource-constrained feedback example.\n',encoding='utf-8')
complete=root/'complete'
complete.mkdir(exist_ok=True)
package_files={'SKILL.md':'# Synthetic full skill\nSee [implementation](scripts/run.py), [knowledge](references/guide.md) and [missing](references/absent.md).\n',
    'scripts/run.py':'raise RuntimeError("SYNTHETIC_CODE_MUST_NOT_EXECUTE")\n',
    'references/guide.md':'# Synthetic knowledge\nUse observed error evidence for feedback.\n',
    'templates/card.html':'<p>Synthetic explanation template</p>',
    'tests/test_feedback.py':'assert False, "not an authorized test run"\n',
    'requirements.txt':'synthetic-dependency==0.0.0\n', '.env':'SYNTHETIC_PACKAGE_SECRET=never-send-to-model'}
for name, content in package_files.items():
    target=complete/name
    target.parent.mkdir(parents=True,exist_ok=True)
    target.write_text(content,encoding='utf-8')
archive=root/'complete.zip'
with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as output:
    for name, content in package_files.items():
        output.writestr('wrapped/'+name,content)
(root/'broken.zip').write_bytes(b'not a zip')
(assets/'fixture.json').write_text(json.dumps({'a':str(root/'a'),'b':str(root/'b'),'large':str(large),'shared':str(shared),'complete':str(complete),'zip':str(archive),'broken_zip':str(root/'broken.zip'),'endpoint':'http://127.0.0.1:4331/v1/chat/completions'}),encoding='utf-8')
server.APP=assets
server.ASSETS=server.ASSETS|{'fixture.json'}
with server.make_server(4330,workspace) as host:
    print('Synthetic fusion host ready',flush=True)
    host.serve_forever()
