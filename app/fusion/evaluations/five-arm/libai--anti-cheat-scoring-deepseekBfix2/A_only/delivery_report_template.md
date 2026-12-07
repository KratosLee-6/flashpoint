# 交付报告模板（qc_signal_ledger 配套）

> 本模板由 `qc_signal_ledger.py` 渲染。收到信号后按此格式产出交付报告，禁止在报告正文中混入未经验证的自我声明。

## 一、任务标识

- 任务编号：`{{task_id}}`
- 输入摘要：`{{input_summary}}`
- 交付模式：`{{delivery_mode}}`
- 生成时间：`{{generated_at}}`

## 二、质检信号账本

| 维度 | 信号等级 | 分值 | 证据 | 权重来源 |
|---|---|---|---|---|
{{#signals}}| {{dimension}} | {{grade}} | {{score}} | {{evidence}} | {{weight_source}} |
{{/signals}}

## 三、验收结论

- 结论等级：`{{conclusion_grade}}`
- 是否产生已达标结论：`{{has_passed}}`
- 未达标项：{{#failed_items}}`{{item}}` {{/failed_items}}
- 复跑取证记录：{{#rerun_records}}`{{record}}` {{/rerun_records}}

## 四、交付物洁净声明

- 产物洁净：`{{clean_output}}`
- 无残留标记：`{{no_residue}}`
- 证据齐全：`{{evidence_complete}}`
- 末段自查：`{{end_self_check}}`

## 五、未改断言

{{#unchanged_assertions}}- `{{assertion}}`
{{/unchanged_assertions}}

## 六、备注

`{{notes}}`