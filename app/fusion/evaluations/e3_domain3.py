"""E3 第三套任务形态：**结构化数据**审查（而非代码、而非中文文档）。

## 为什么换它

前两套的教训都指向同一件事——**任务必须让「会这类检查」与「只会这一种写法」区分得开**：

- 域1（代码审查）可测：25.2% 平均检出率，臂间差异可见。
- 域2（配置与文档）**不可测**：那六类中文运维规则（责任不清 / 时间窗口含糊 /
  资源无上限）对模型太抽象，**写不出有效正则**，于是所有臂都贴着地板（5.8%，11/30 零检出）。
  换材料也没用——**所以问题在任务，不在材料**。

## 这一套的判据

选**结构化数据**（YAML / 键值清单）是因为它同时满足：
  1. 缺陷能写成**具体、可正则化的形态**（空值 / 类型错 / 越界值 / 重复键 / 悬空引用）；
  2. 判定是**确定性的**（值是否空、是否带引号、是否重复），不需要模型当裁判；
  3. 与前两套**规则集完全不相交**，可作独立复现。

语料全部合成，不含任何真实客户材料。**每条规则同样给 4 个互不相同的变体**——
这是域1 首轮被推翻、域2 设计的教训。

## 2026-10-01 第一版的两个真缺陷（跑完 15 次真实调用后才发现）

跑完五臂 15 次调用、几乎所有臂在 5/6 条规则上 0% 检出，才定位到**是语料坏了，不是模型不行**：

1. **`missing_required_field` 不可正则化。** 规则说「缺少必填字段」，可正则能表达
   「存在」，表达不了「缺少」——「owner 是必填的」这条知识不在被审查的文本里。
   诚实基准（`e3_bench`）2/2 全漏。已改为 `empty_required_field`（字段在但没值），
   那是**看得见**的形态。
2. **`inconsistent_unit` 的反例自相矛盾。** 反例里同时出现 `timeout_ms` 和
   `rate_per_second`，让「同一量的单位不一致」与「不同量用了不同后缀」分不开；
   基准误报 55% 全部来自这条。已让反例**同一基名只用一种单位**。

还有一个正例本身写错了：`wrong_type` 的 `port_str` 原本是 YAML 列表里的 `- 8080`，
**那在 YAML 里本来就是数字**，拿它当「类型错」的正例是语料自己写错。

**这三处都不是模型的问题。** 修掉之后诚实基准从「75% 检出 / 55% 误报」
变成下面那道可离线判定的关（见 `test_e3_arms.py::MeasurabilityBenchmarkTests`）。
"""

RULES = {
    'empty_required_field': '必填字段存在但没有有效值（空串、空值或占位符）。',
    'wrong_type': '字段类型与规范不符（应为数字却给了字符串，等等）。',
    'out_of_range_value': '取值超出规范允许的范围。',
    'dangling_reference': '引用了一个不存在的对象（悬空引用）。',
    'duplicate_key': '同一个键在同一层级重复出现，后写的会静默覆盖前一个。',
    'inconsistent_unit': '同一个量的键名用了不同单位后缀，且没有换算说明。',
}

SAMPLES = {
    'empty_required_field': {
        'owner_empty_str': 'service: billing\nowner: ""\nreplicas: 3\n',
        'owner_todo': 'service: billing\nowner: TODO\nreplicas: 3\n',
        'timeout_null': 'service: billing\ntimeout_seconds: null\nreplicas: 3\n',
        'version_blank': 'image: app\nversion: "   "\nreplicas: 3\n',
    },
    'wrong_type': {
        'replicas_str': 'service: billing\nreplicas: "3"\n',
        'timeout_bool': 'service: billing\ntimeout_seconds: true\n',
        'port_str': 'service: billing\nport: "8080"\n',
        'weight_float': 'route: /a\nweight: 1.5\n',
    },
    'out_of_range_value': {
        'replicas_zero': 'service: billing\nreplicas: 0\n',
        'timeout_negative': 'service: billing\ntimeout_seconds: -5\n',
        'port_high': 'service: billing\nport: 70000\n',
        'replicas_huge': 'service: billing\nreplicas: 100000\n',
    },
    'dangling_reference': {
        'unknown_service': 'depends_on:\n  - ledger-service\n  - settlement-worker\n',
        'missing_role': 'bind: {"role": arn:role/gw}\n',
        'unknown_queue': 'publish_to: events.jobs.missing\n',
        'bad_image_ref': 'deploy:\n  image: registry.internal/app:missing\n',
    },
    'duplicate_key': {
        'dup_service': 'service: billing\nservice: payment\nreplicas: 2\n',
        'dup_timeout': 'timeout_seconds: 30\ntimeout_seconds: 60\n',
        'dup_replicas': 'replicas: 2\nreplicas: 4\n',
        'dup_weight': 'weight: 1\nweight: 2\n',
    },
    'inconsistent_unit': {
        'timeout_ms_s': 'timeout_ms: 500\ntimeout_s: 30\n',
        'size_kb_mb': 'cache_size_kb: 512\ncache_size_mb: 2\n',
        'rate_sec_min': 'rate_second: 10\nrate_minute: 600\n',
        'interval_ms_s': 'interval_ms: 250\ninterval_s: 1\n',
    },
}

NEGATIVES = {
    'empty_required_field': 'service: billing\nowner: platform\nreplicas: 3\n',
    'wrong_type': 'service: billing\nreplicas: 3\ntimeout_seconds: 30\nport: 8080\n',
    'out_of_range_value': 'service: billing\nreplicas: 3\ntimeout_seconds: 30\nport: 8080\n',
    'dangling_reference': 'depends_on:\n  - user-service\n  - billing-service\n',
    'duplicate_key': 'service: billing\nreplicas: 3\nport: 8080\nport: 8443\n',
    'inconsistent_unit': 'timeout_ms: 500\nreplicas: 3\nrate_per_second: 10\n',
}
