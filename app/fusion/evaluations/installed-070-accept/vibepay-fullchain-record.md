# Vibe Pay 支付全链闭环 · 实机验收记录（2026-11-15）

> 50 号文 T1 沙箱直签的**完整闭环实证**：从产品下单路由到真实资金流（沙箱 0.01 元）
> 到解锁生效，全部走产品代码路径。0.7.1 安装版壳 + B3 宿主（仓库构建，与安装版
> 同源已证）混合验证；机主亲自完成沙箱支付动作。

## 全链步骤与结果

| # | 环节 | 结果 | 证据 |
|---|---|---|---|
| 1 | 沙箱密钥部署（机主提供支付宝凭证/沙箱/ 三件：app_id + PKCS8 私钥 + 支付宝公钥） | ✅ | 私钥 PKCS8→PKCS1 PEM 转换流程（cryptography，密钥目录留档 app_private_key_pkcs1.pem）；机主凭证目录经 FLASHPOINT_AIPAY_EXTRA_DIRS 环境变量注入（不硬编码进产品） |
| 2 | 官方 Python SDK 3.7.1411 集成 | ✅ | `alipay.aop.api`（注意：包路径是 aop 非 aip；biz_content dict 赋值转 AlipayTradePagePayModel，键存为 _out_trade_no） |
| 3 | T1 冒烟：RSA2 签名 + 下单跳转 URL + 主动查单 | ✅ | URL 876 字符含完整签名；未支付单正确返回 ACQ.TRADE_NOT_EXIST |
| 4 | 产品路由实机：pay/order 生成收银台链接 | ✅ | 订单号 FP202611152035540f9e073a（0.01 元，签名完整） |
| 5 | **用户真实支付动作**（机主，浏览器登录支付模式——沙箱 APP 打不开的替代路径） | ✅ | 沙箱买家账号登录 → 0.01 元支付成功 |
| 6 | pay/query 主动查单 | ✅ | `{"paid": true, "trade_status": "TRADE_SUCCESS"}` |
| 7 | unlock 真实验签解锁 | ✅ | license.json 落盘：unlocked=true + order_no + 时间戳 |
| 8 | quota 复核 | ✅ | unlocked=true · pay_configured=true · used=74（起算日修正待宿主重启生效） |

## 过程中钉出的四个事实（对后续开发有用）

1. **沙箱 APP 登录不可用 ≠ 死路**：Vibe Pay 收银台原生支持「登录支付」模式（浏览器账号密码），完全绕开手机 APP——本地应用收款无需任何移动端依赖。
2. **主动查单替代异步通知**（官方明确允许）：本地应用没有公网回调地址也能确认支付——这是本地优先架构能接在线支付的关键。
3. **SDK 形态坑**（已进测试）：biz_content dict 赋值转 AlipayTradePagePayModel（键存 `_out_trade_no`）；包路径 `alipay.aop` 非 `aip`；私钥需 PKCS1 PEM。test_pay_routes.py 7/7 锁定。
4. **额度计数口径**：免费额度起算日 FREE_QUOTA_SINCE=0.7.1 发布日——开发期 74 次历史消耗不 eat 用户免费额度（宿主重启后生效）。

## 商业化表现（评审维度之三）的证据链

- 真实支付动作：机主本人沙箱支付 0.01 元（TRADE_SUCCESS 可查单复核）
- 全链产品路径：用户在产品内点解锁 → 支付宝收银台 → 支付 → 产品自动解锁
- 提交材料可用：本记录 + 查单 JSON + license.json 三件互证

## 剩余（不阻塞参赛，正式分发前完成）

- 智能收款套件（NowPay）申请或 T3 云端签名服务上线——生产私钥不入客户端
- 额度硬拦截在 pay_configured=true 时已生效；T2/T3 后由服务端权益管理接管
