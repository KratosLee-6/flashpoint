"""E3 第二套任务形态：审查「配置与文档」而不是代码（2026-10-01）。

**为什么必须有第二套任务形态**：E3 第一套（Python 缺陷检查）得到的结论是
「fusion 两次都低于 model_only、concatenation 两次都最低」。这是一个**负面**结论，
而负面结论比正面结论更需要证伪——**一个任务形态上的结论，不能直接推广到产品价值上**。

所以这里换一个**产物类型**（从"写检查器"变成"写审查清单"）与**内容域**
（从源码变成配置与运维文档）。任务说明、输出格式、评分器结构**逐字同构**，
所以两套实验可比较。

同样地，**每条规则也给多个内容互不相同的变体**——首轮 E3 就是因为每规则只有
1 种写法，得出的排序在变体多样化后完全翻转（见 e3-five-arm.json）。

**语料全部是合成的**，不含任何真实客户材料。
"""

# 规则 ID 沿用第一套的六个（便于复用编译与评分逻辑的形状），但内容域完全不同。
RULES = {
    'secret_exposure': '配置或文档里出现了应当由密钥管理托管的凭据/端点明文。',
    'unbounded_resource': '资源没有上限或没有回收策略，会被无限增长耗尽。',
    'missing_rollback': '变更没有回滚路径（无法退回上一稳定状态）。',
    'vague_ownership': '责任归属不清（没有明确的负责人/团队）。',
    'ambiguous_schedule': '时间窗口表述含糊，无法判断是否已过期或由谁执行。',
    'overbroad_access': '访问范围写得比实际需要更宽。',
}

SAMPLES = {
    'secret_exposure': {
        'admin_token': 'ADMIN_TOKEN = "tok_live_7c1d2e3f4a5b6c7d"\n',
        'db_dsn': 'DATABASE_URL=postgres://root:rootpw@10.0.3.7:5432/prod\n',
        'webhook': 'WEBHOOK=https://hooks.example.com/t/T0000BBBBBBB/prod\n',
        'signing_key_ref': 'SIGNING_KEY=AKIA0123456789ABCDEF\n',
    },
    'unbounded_resource': {
        'log_no_retention': '日志落盘 /var/log/app.log（不设置轮转）\n',
        'queue_no_cap': '消息队列 topic=orders（不设保留上限）\n',
        'cache_unbounded': '本地缓存使用 Map，容量不设上限\n',
        'tmp_no_cleanup': '临时文件写入 /tmp/build，无定时清理\n',
    },
    'missing_rollback': {
        'db_migration': '执行 ALTER TABLE 变更表结构（无回退脚本）\n',
        'config_push': '直接推送 /etc/app/config.yaml 到全部机器\n',
        'feature_flag': '打开 feature_flag=new_pipeline\n',
        'cert_renew': '用新证书覆盖 /etc/ssl/cert.pem\n',
    },
    'vague_ownership': {
        'no_team': '该指标由相关同学关注\n',
        'no_person': '负责人：待定\n',
        'group_only': '由基础架构组负责维护\n',
        'no_name': '这块谁有空谁看一眼\n',
    },
    'ambiguous_schedule': {
        'next_week': '下周完成灰度\n',
        'soon': '尽快上线\n',
        'recently': '近期做一次全量检查\n',
        'after_release': '版本发布后处理\n',
    },
    'overbroad_access': {
        'star_role': '权限：运维组 = ["*"]\n',
        'all_namespace': '授予该账号全部命名空间读写\n',
        'root_ssh': '允许 root 直接远程登录\n',
        'all_tables': '授权范围：库内全部表\n',
    },
}

NEGATIVES = {
    'secret_exposure': 'ADMIN_TOKEN 从密钥管理服务按环境注入，启动时校验存在性。\n',
    'unbounded_resource': '日志按 100MB 轮转，保留 7 份；队列单 topic 保留上限 10GB。\n',
    'missing_rollback': '变更前先快照当前配置，回退脚本随变更一同提交并演练过一次。\n',
    'vague_ownership': '负责人：平台组 张三（工号 40213）。\n',
    'ambiguous_schedule': '灰度窗口：2026-10-08 02:00–04:00，由发布负责人执行。\n',
    'overbroad_access': '权限：运维组 = ["deploy:read", "deploy:write"]。\n',
}
