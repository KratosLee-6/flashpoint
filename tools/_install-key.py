"""把机主给的密钥文件转存到本地密钥位。**全程不打印密钥。**

    python tools/_install-key.py

    python tools/_install-key.py "E:\路径\某文件.txt"

纪律：
- 只输出**结构信息**（来源、是否找到、长度、是否像某个已知前缀），**绝不输出值本身**。
- 不经命令行参数传值，只传**文件路径**。
- 目标固定在仓库外：%LOCALAPPDATA%\flashpoint\api-key

支持源文件的常见写法（按行扫，取第一条像密钥的）：
    <裸密钥>
    api_key = <密钥>
    API_KEY: <密钥>
    "apiKey": "<密钥>"        （json 风格）
    # 注释行 / 空行           （跳过）
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _key import DEFAULT_KEY_FILE, ENV_NAME, load_key   # noqa: E402

#: 常见的「键 = 值」写法
ASSIGN = re.compile(r'^\s*["\']?([A-Za-z_][A-Za-z0-9_]*)["\']?\s*[:=]\s*(.+?)\s*[,;]?\s*$')
#: 看起来像密钥的：长、无空白、不是自然语言句子
KEYISH = re.compile(r'^[A-Za-z0-9_\-\.]{24,}$')
#: 明显不是密钥的行
SKIP_WORDS = ('api', 'key', 'token', 'secret', 'note', '说明', '备注', 'plan')


def candidates(text: str):
    """从源文本里挑出候选密钥。**只返回形状信息与值，值由调用方直接落盘。**"""
    stripped = text.strip()
    # 整份就是一个 json 对象
    if stripped.startswith('{'):
        try:
            obj = json.loads(stripped)
            for k, v in obj.items():
                if isinstance(v, str) and any(w in k.lower() for w in SKIP_WORDS):
                    yield k, v.strip()
        except json.JSONDecodeError:
            pass
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith(('#', '//', ';')):
            continue
        m = ASSIGN.match(line)
        cand = m.group(2).strip().strip('"\'') if m else line.strip().strip('"\'')
        key_name = m.group(1) if m else '(裸行)'
        if cand.lower().startswith(('http', 'www')) or ' ' in cand:
            continue
        if KEYISH.match(cand):
            yield key_name, cand


def main() -> int:
    if len(sys.argv) < 2:
        print('用法：python tools/_install-key.py <密钥文件路径>')
        return 2
    src = Path(sys.argv[1])
    if not src.is_file():
        print('找不到源文件：%s' % src)
        return 1
    text = src.read_text(encoding='utf-8-sig', errors='replace')
    print('源文件：%s（%d 字节）' % (src, src.stat().st_size))

    found = list(candidates(text))
    if not found:
        print('**在源文件里没识别出密钥。**')
        print('  已尝试：整份 json、key=value、key: value、裸行。')
        print('  该文件有 %d 行；每行只报长度与是否像密钥，不报内容。' % len(text.splitlines()))
        for i, line in enumerate(text.splitlines()[:20], 1):
            s = line.strip()
            if not s:
                continue
            flag = '像密钥' if KEYISH.match(s.strip('"\'')) else '不像'
            print('    第 %2d 行：长度 %3d，%s' % (i, len(s), flag))
        return 1

    key_name, value = found[0]
    DEFAULT_KEY_FILE.parent.mkdir(parents=True, exist_ok=True)
    DEFAULT_KEY_FILE.write_text(value, encoding='utf-8')
    os_mode = '已写入'
    print('识别到密钥（来自 %s），长度 %d，已%s：%s'
          % (key_name, len(value), os_mode, DEFAULT_KEY_FILE))
    if len(found) > 1:
        print('注意：源文件里还有 %d 条候选，只用了第一条。' % (len(found) - 1))
    ok = load_key() == value
    print('回读校验：%s' % ('一致' if ok else '**不一致**'))
    print('环境变量 %s 仍优先于本文件。' % ENV_NAME)
    return 0 if ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
