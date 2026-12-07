# 🔒 审批锁（2026-10-25 机主铁律）：本脚本是「机主审批通过后」的执行工具。
# 运行前必须已有机主对本次同步+推送的明确批准记录；未获批准不得运行，
# 更不得 commit/push 公开仓库。默认迭代一律在私有仓库完成。
# setup-public.ps1 v3 —— 主仓库已验证功能同步到公开仓库（45号文 §2）
# v3（2026-10-24）：源路径迁移 01_业务；fusion 全量（24 产品模块含 jev_agent + 36 产品面测试模块）；
# 实验面测试（test_e3_arms/test_reviews 等 9 个，测 evaluations/ 资产）按 45号文纪律不同步；
# 测试夹具（skillhub-skill / app/examples）与截图随行；本脚本只同步与展示，
# 不 commit 不 push（版本号 / CHANGELOG / tag 由机主明示后单独执行）。
$ErrorActionPreference = 'Continue'
$src = 'E:\工作\01_业务\【汐构科技】\客户跟进\AI闪光点'
$dst = 'E:\工作\01_业务\【汐构科技】\客户跟进\AI闪光点public'

# ── App frontend（sw.js ASSETS 同源清单 + 离线包 + 启动脚本）─────────
$appFiles = @('index.html','styles.css','core.js','skills.js','storage.js','runtime.js','spark-fx.js','fusion-ui.js','app.js','seed.js','manifest.webmanifest','icon.svg','icon-192.png','icon-512.png','icon.ico','sw.js','启动闪光点.cmd','启动闪光点.ps1','闪光点-离线版.html')
New-Item -ItemType Directory -Path "$dst\app" -Force | Out-Null
foreach ($f in $appFiles) {
  $s = Join-Path "$src\app" $f
  if (Test-Path $s) { Copy-Item -LiteralPath $s -Destination (Join-Path "$dst\app" $f) -Force }
}

# ── Fusion 引擎全量 + CI 44 测试模块 ────────────────────────────────
$products = @('__init__.py','__main__.py','capability.py','collide.py','contract.py','context.py','directions.py','engine.py','evidence_reanchor.py','fill.py','json_repair.py','materialize.py','packages.py','providers.py','reviews.py','segments.py','server.py','skeleton.py','spark.py','artifact_names.py','deliverables.py','completeness.py','skillhub.py','jev_agent.py')
$tests = @('test_artifact_names','test_capability','test_claims','test_collide','test_collision','test_collision_distance','test_completeness','test_contract_diag','test_context','test_deliverables','test_directions','test_engine_reanchor','test_environment_lexicon','test_evidence_reanchor','test_false_error_regressions','test_fill','test_fill_route','test_fusion','test_invariants','test_json_repair','test_json_schema','test_launcher','test_materialize_route','test_probe','test_providers','test_quick_mode','test_relocate','test_segments','test_server','test_skillhub','test_skeleton','test_spark','test_tool_carrier','test_uploads','test_wire_schema')
New-Item -ItemType Directory -Path "$dst\app\fusion" -Force | Out-Null
foreach ($f in ($products + ($tests | ForEach-Object { "$_.py" }))) {
  $s = Join-Path "$src\app\fusion" $f
  if (Test-Path $s) { Copy-Item -LiteralPath $s -Destination (Join-Path "$dst\app\fusion" $f) -Force }
}

# ── 测试夹具（自制合成 Skill 包；测试可自证的必要条件）───────────────
foreach ($d in @('skillhub-skill', 'app\examples')) {
  $s = Join-Path $src $d
  if (Test-Path $s) {
    $t = Join-Path $dst $d
    if (Test-Path $t) { Remove-Item -Recurse -Force $t }
    Copy-Item -Recurse -Path $s -Destination $t -Force
  }
}

# ── 截图（产品证据，合成内容）────────────────────────────────────────
$ssDir = Join-Path $src 'app\docs\screenshots'
if (Test-Path $ssDir) {
  New-Item -ItemType Directory -Path "$dst\screenshots" -Force | Out-Null
  Copy-Item -Path "$ssDir\*.png" -Destination "$dst\screenshots" -Force
}

# ── Docs（仅对外说明类）──────────────────────────────────────────────
New-Item -ItemType Directory -Path "$dst\docs" -Force | Out-Null
foreach ($d in @('05_建设规划\44-Spark核心黑盒与快速碰撞.md',
                 '07_代码审查\2026-10-11-设计排查-impeccable与shaders对照.md')) {
  $s = Join-Path $src $d
  if (Test-Path $s) { Copy-Item -LiteralPath $s -Destination "$dst\docs" -Force }
}

Write-Host '同步完成。git 状态（不 commit 不 push）：'
git -C $dst status --short
Write-Host ''
Write-Host '不进公开仓库：evaluations/、开发日志、内部规划、Temp/、密钥类文件。'
