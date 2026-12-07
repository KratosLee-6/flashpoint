#!/usr/bin/env python3
"""所有 GitHub Actions 工作流必须是**合法 YAML**。

2026-10-01 我用正则往 `app.yml` 的步骤里插内容，把两行缩进写坏
（一步的 `run:` 变成 4 空格、步骤项变成 2 空格），**而且把它提交了**——
没跑真实 CI，所以没人发现。同一天我还在 `bundle-desktop.yml` 上犯过一次。

教训和别的完全一样：**写下来的东西不等于会拦住错误的真东西**。
所以：所有 workflow 文件都要能被 YAML 解析器读懂，否则这里红。

    python tools/check-workflows.py
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / '.github' / 'workflows'


def main() -> int:
    try:
        import yaml
    except ImportError:
        print('没有 PyYAML，跳过（CI 镜像里通常有）')
        return 0

    files = sorted(WORKFLOWS.glob('*.yml')) + sorted(WORKFLOWS.glob('*.yaml'))
    if not files:
        print('找不到任何 workflow 文件')
        return 1

    bad = []
    for path in files:
        try:
            data = yaml.safe_load(path.read_text(encoding='utf-8'))
        except Exception as exc:
            bad.append((path.name, str(exc).splitlines()[0]))
            continue
        if not isinstance(data, dict) or 'jobs' not in data:
            bad.append((path.name, '缺少顶层 jobs 映射'))
            continue
        for job_name, job in (data.get('jobs') or {}).items():
            steps = job.get('steps') if isinstance(job, dict) else None
            if not steps:
                bad.append((path.name, f'job {job_name} 没有 steps'))

    if bad:
        print('**以下 workflow 非法，CI 会直接失败：**')
        for name, why in bad:
            print(f'  · {name}：{why}')
        return 1
    print(f'{len(files)} 个 workflow 全部合法。')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
