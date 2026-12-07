# V1 第①对结果：consent-default-deny × package-permission-design（2026-11-12）

> 预注册见 [slice-v1-preregistration.md](slice-v1-preregistration.md)；判定口径以该文件为准，本文件只报告。

## 跑批参数

- 碰撞：v4-pro @ deepseek，107s，A 向「带内容哈希复签的人话确认与默认拒绝」
  （derived_from_parents；证据锚定 A 的 render_consent 代码 + B 的 12 字段表），
  留档 `collide-cdp-ppd-20261112/`
- 切片：manifest-consent-gate；判分器 sha256 `ef598424…`（冻结于跑臂前）
- 双向验证：空骨架 6/7 FAIL；照证据手写参考实现 7/7 PASS（`manifest-consent-gate-ref/`，
  兼任可执行门槛参照包）
- 跑臂：`five_arm.py --arms fusion,model_only -n 5`，v4-pro，json_mode=1，thinking=disabled，
  fix_rounds=grader_rounds=0；留档 `consent-default-deny--package-permission-design-v1/`

## 结果（只报告）

| 臂 | n | score | 判分器 check 通过形态（末次产物复核） |
|---|---|---|---|
| fusion（derived） | 5 | **全部 0.0** | PASS：unknown_field_flagged、default_deny、input_unchanged（3/7） |
| model_only | 5 | **全部 0.0** | PASS：default_deny、input_unchanged（2/7） |

## 判定（按预注册口径）

- **judgment A：本包对不判别**（score 层双臂全零）。
- **check 层补充观察**（不改判定，如实记录）：两臂的 3/7 vs 2/7 差异恰好集中在
  `unknown_field_flagged`——该 check 依赖父包 B 的 12 字段合法集合（只存在于证据引文），
  fusion 臂通过而 model_only 臂全灭；与泄漏面设计预期一致的方向性信号，但未达 score 层。
- 共同失败形态：人话行逐字标注（`[✓]` / `[✗] NOT … verified` / `[!] NOT … UNVERIFIED`）
  两臂均未复刻——格式逐字还原超出 v4-pro 当前采样内的行为，与 round-2h「单模型能力
  天花板」诊断一致。

## 计数

- 本对消耗：碰撞 1 + 双臂 10 = 11 次 v4-pro（fusion 臂单次 34–50s，全链远快于历史 594s
  ——切片任务材料量小于全量物化）
- MiniMax 对照列：进行中（`--tag v1mmx`）
