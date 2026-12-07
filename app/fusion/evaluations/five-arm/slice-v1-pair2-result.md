# V1 第②对结果：flashpoint-defense-suite × sandbox-design-discipline（2026-11-12）

> 预注册见 [slice-v1-preregistration.md](slice-v1-preregistration.md)；判定口径以该文件为准。

## 跑批参数

- 碰撞：v4-pro @ deepseek——**3 次才过**（2 次如实拒绝：①证据引文重锚定失败 avg=0.674
  低于判据；②independent 声明缺 independent_usable——e2e 时登记过的已知模型合规抖动），
  第 3 次 103s 完成，A 向「声明权限清单的运行时隔离等级核查器」（derived_from_parents），
  留档 `collide-fds-sdd-20261112r3/`
- 切片：isolation-level-gate；判分器 sha256 `1d24a7e0…`（冻结于跑臂前）
- 双向验证：空骨架 6/7 FAIL；照证据手写参考实现 7/7 PASS（`isolation-level-gate-ref/`）
- 跑臂：`five_arm.py --arms fusion,model_only -n 5`，v4-pro，json_mode=1，
  fix_rounds=grader_rounds=0；留档 `flashpoint-defense-suite--sandbox-design-discipline-v1/`

## 结果（只报告）

| 臂 | n | score | check 通过形态（末次产物复核） |
|---|---|---|---|
| fusion（derived） | 5 | **全部 0.0** | PASS：schema_shape、input_unchanged（2/7） |
| model_only | 5 | **全部 0.0** | PASS：schema_shape、input_unchanged（2/7） |

## 判定（按预注册口径）

- **judgment A：本包对不判别**（score 层双臂全零；check 层 2/7 vs 2/7 也无差异）。
- 失败形态：两臂都能产出结构合法的返回（schema 过），但**证据引文里的四条规则**
  （最弱环节聚合 / 实测不采信声明 / 冲突必告警 / Windows 封顶标注）一条都没长出来——
  即便 fusion 臂的 plan 里带着含这些规则的机制字段与证据引文。与第①对共同失败形态
  （逐字规则还原）一致，进一步支持「单模型单次生成的能力天花板」诊断（47 号文 §一）。
- 碰撞侧观察：v4-pro 对该包对的契约合规率 1/3（两次拒绝均为契约正确拦截）。

## 计数

- 本对消耗：碰撞 3 + 双臂 10 = 13 次 v4-pro（含 2 次如实失败）
- MiniMax 对照：进行中（第①对，`--tag v1mmx`）
