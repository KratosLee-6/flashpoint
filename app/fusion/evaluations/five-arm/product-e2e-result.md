# 产品化端到端实跑：碰撞算法装进项目（2026-11-07）

## 这是什么

碰撞（融合）算法首次以**产品代码路径**完整跑通真实端到端：真实母包 → 只读快照
→ 真实模型碰撞（契约验收）→ 候选物化（selftest+修复回路）→ 交付物登记。
全程走 loopback 服务的 HTTP 路由（session/inventory/run/materialize/deliverables），
不经任何实验 runner。驱动：`app/fusion/evaluations/product-e2e.py`。

## 成功登记跑（tag 20261107d）

| 步骤 | 结果 |
|---|---|
| session | 令牌握手 ✓ |
| inventory（libai × anti-cheat-scoring，goal 引导，auto_select 30k） | packet `1d8a59fff4af…`，请求 99,285 字符 |
| run（DeepSeek v4-pro 真实碰撞，synthesize 全链 + 契约验收） | **completed**：A=润色交付的防刷验证分层 / B=信号防刷的过程可审计改写 / **C=发布说明的诚实性审查**（independent 形状正确） |
| materialize（C 向全量物化） | **runnable=True，selftest exit 0**，3 文件（claim_checklist.md / release_claim_review.md / selftest.py） |
| deliverables/stage | **`fusion-c-6ad0c2fc`**，integrity_checked=True，experimental_unverified，value_verified=False |
| 交付物库核验 | 在库 ✓（另有历史 electrician 包；invalid=0） |

transcript/result 留档：`evaluations/product-e2e-20261107d/`。
交付物本体在 `app/.fusion-runs/deliverables/`（gitignore 区）。

## 实跑抓到并修掉的产品问题（真实模型付的学费）

1. **契约提示词缺 relationship 语义**（run b）：模型把 C 标 `independent_new_skill`
   却引用父包证据 → 契约正确拒绝、整次碰撞 failed。修复：`relationship_required`
   不变量写硬「引用证据就禁止标 independent」并给出两翼完整形状清单（run d 起生效）。
2. **三个陈旧强制测试**（10-31 契约改造后没跟上，test_invariants 不在日常回归清单里被我漏跑）：
   gap_lock 正向用例、independent 两义用例、blocked+blockers 合法形状均按新契约更新；
   并补登 `relationship_required` 的强制测试（拒绝形状=这次真实碰撞抓到的形状）。
3. **交付登记只收切片**：`deliverables/stage` 原来拒绝无切片契约的全量物化。
   放开为全量也可登记（id=`fusion-<朝向>-<任务号8位>`，证据注记如实声明
   「无行为判分器、无切片契约」）。测试已补。
4. 驱动自身两处小 bug（ROOT 层级、GET/POST）修掉；最终核验直接对交付物库完成。

## 残余风险（如实登记）

- **模型合规非确定**：同参数重试（run e）再次挂在 `independent 必须配
  independent_usable`（run d 通过、run e 失败，1/2）。契约每次都判对——
  这是模型侧合规率问题；再失败重跑即可，暂不加机制。
- 全量物化无行为判分器（behavior=None）——交付物证据注记已如实声明；
  行为级验收走切片路径（既有能力）。
- 本链路证明「能跑、能交付」，`value_verified` 维持 False。

## 复跑命令

```bash
FLASHPOINT_ENDPOINT=https://api.deepseek.com/v1/chat/completions \
FLASHPOINT_MODEL=deepseek-v4-pro FLASHPOINT_KEY_FILE=... \
python app/fusion/evaluations/product-e2e.py --tag <新tag> \
  --a <母包A目录> --b <母包B目录> --goal "面向文本润色交付场景的防刷与审计能力"
```
