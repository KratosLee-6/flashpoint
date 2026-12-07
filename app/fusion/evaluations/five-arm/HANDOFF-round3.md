# 2026-10-26 · 交接卡：承载分流 round-3（醒来从这里推进）

> 状态：全部工作已提交（7ee1fc8），工作树 CLEAN，无后台任务在跑。
> 本卡是唯一需要的上下文——按「复活命令」一节逐条执行即可，无需回读对话。

## 一、这轮干了什么（全部已入库）

1. **泛用性根因确认（决定性证据）**：产物生成的死区 = **裸文本哨兵传输**，
   非模型智力。对照实验：glm-5.3-flash 同任务裸文本 5/5 超时空转（600-1187s），
   JSON 承载（json_object 约束解码）**24 秒稳定出全内容**。
2. **承载分流落地**（7ee1fc8）：
   - `materialize.parse_json_file`：解析 `{"path": "...", "content": "..."}`；
   - `repair_round` / `generate_files` 双点「JSON 优先、哨兵回退」（v4-pro 的
     RAW 通道兼容保留）；
   - 提示词三处 JSON 化（file_prompt + repair 两个 ask）；
   - materialize 12/12 回归过（mock 哨兵走回退、真实 JSON 走优先，均覆盖）。
3. **泛用性影响**：产物生成从「v4-pro 独占」变为「所有支持 json_object 的模型」
   理论可用——flash 融合链已证明它吃 json_object。

## 二、卡在哪（为什么要停）

- round-3 首跑 A_only 超时一次（1116s）。**注意这是间歇性服务端行为**：
  同参数此前 543s 过、今天 1825s 挂——flash 服务端今天状态差，不是代码问题。
- 执行载体纠缠太久，按机主指示先停、记录、醒来再推。

## 三、复活命令（醒来逐条执行）

```cmd
cd /d "E:\工作\01_业务\【汐构科技】\客户跟进\AI闪光点"

:: 1) 配额探针（应 200 OK；429 则等 5 小时窗口）
python -c "import json,urllib.request;from pathlib import Path;k=(Path.home()/'AppData/Local/flashpoint/api-key-zcode-plan').read_text().strip();r=urllib.request.Request('https://open.bigmodel.cn/api/coding/paas/v4/chat/completions',data=json.dumps({'model':'glm-5.3-flash','max_tokens':8,'messages':[{'role':'user','content':'hi'}]}).encode(),headers={'Authorization':'Bearer '+k,'Content-Type':'application/json'});print(urllib.request.urlopen(r,timeout=60).status)"

:: 2) round-3 全量（flash 订阅；断点续跑已就绪；预计 2-5 小时）
set FLASHPOINT_API_KEY=<同上密钥>
set FLASHPOINT_ENDPOINT=https://open.bigmodel.cn/api/coding/paas/v4/chat/completions
set FLASHPOINT_MODEL=glm-5.3-flash
set FLASHPOINT_THINKING=low
set FLASHPOINT_MAX_TOKENS=32768
set FLASHPOINT_TIMEOUT=890
python tools/five_arm.py --result app/fusion/evaluations/glm53flash-fullchain.json --orientation B --pair libai,anti-cheat-scoring --stage 1 --resume --fix-rounds 2 --grader-rounds 2 --tag flashhint2
```

（密钥也可 `set FLASHPOINT_API_KEY=` 后从 `%LOCALAPPDATA%\flashpoint\api-key-zcode-plan` 复制；
不要把密钥写进任何文件。）

## 四、判定预告（跑完照此读数，不事后改口径）

- **任一臂非零分** → 五臂首次区分度，按 46 号文 §六 主判定读数；
- **仍全零但 FAIL detail 持续演进** → 「契约回喂有效性」单列成立（工程收益），
  行为能力不足如实报；
- **与 round-2g 读数相同** → 承载分流对产物质量无影响，如实报。
- 参考列：v4-pro 部分档在 `_v4pro-partial-reference/`（跨模型不可比）。

## 五、风险与预案

| 风险 | 预案 |
|---|---|
| flash 间歇超时（今天频发） | 守卫双层在位（超时/配额不落污染档）；断点 `--resume` 续跑；或等服务端状态好的一天 |
| 5 小时滚动配额中途 429 | 同上，守卫拦截 + 续跑 |
| 电脑要关 | 直接关——断点续跑零损失（臂档逐个落盘） |
