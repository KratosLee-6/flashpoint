"""用 2026-10-21 MiniMax 那轮的**真实产物目录**离线验证完整性闸。

    python tools/_verify_integrity_on_real_run.py

不调模型：拿当时的真实落盘目录，跑新闸的判定，看它会不会正确地
把「交付不全」判成失败（而不是像当时那样报 completed）。

证据目录：app/.fusion-runs/materialize/06301cd86671c1f198145046/
当时声明 8 个产物、落盘 6 个（缺 schemas/evidence-ledger.json、
scripts/check_semantic_preservation.py、selftest.py）→ 链路报了 completed。
"""
import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.fusion.materialize import materialize_verdict  # noqa: E402

PKG = ROOT / 'app' / '.fusion-runs' / 'materialize' / '06301cd86671c1f198145046' / 'humanized-code-debugger'
REPORT = ROOT / 'Temp' / 'materialize-libai-dev-expert.json'

if not PKG.is_dir():
    print('证据目录不在：%s' % PKG)
    raise SystemExit(1)

declared = json.loads(REPORT.read_text(encoding='utf-8')).get('artifacts_planned') or []
on_disk = sorted(str(p.relative_to(PKG)).replace('\\', '/')
                  for p in PKG.rglob('*') if p.is_file())

# 报告里的路径带包名前缀（humanized-code-debugger/…），落盘目录是**包本身**——
# 比较前要把前缀去掉，否则会把存在的文件误报成缺失。
prefix = PKG.name + '/'
declared_rel = sorted(p[len(prefix):] if p.startswith(prefix) else p for p in declared)

required = sorted(set(declared_rel) | {'selftest.py'})
missing = [p for p in required if p not in on_disk]

print('声明产物 %d 个（已去掉包名前缀 %r）：' % (len(declared_rel), prefix))
for p in declared_rel:
    print('   %s %s' % ('✅' if p in on_disk else '❌', p))
print('+ selftest.py %s' % ('✅' if 'selftest.py' in on_disk else '❌'))
print()
print('实际落盘 %d 个：%s' % (len(on_disk), on_disk))
print('缺失 %d 个：%s' % (len(missing), missing))
print()

report = {'integrity_ok': not missing, 'artifacts_missing': missing}
status, error = materialize_verdict(report)
print('── 新闸判定 ──')
print('status =', status)
print('error  =', error)
print()
if status == 'failed' and error and '交付不全' in error:
    print('✅ 当时被报成 completed 的这一轮，新闸会判成 failed 并说清缺什么。')
    raise SystemExit(0)
print('❌ 新闸没拦住——闸有问题')
raise SystemExit(1)
