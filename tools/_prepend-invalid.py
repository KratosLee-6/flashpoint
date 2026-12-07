"""给旧报告加显式失效标注——保留原内容，只在顶部插入。

    python tools/_prepend-invalid.py

为什么用脚本而不是编辑器：文件是 CRLF，文本编辑的精确匹配会因行尾不同而落空。
"""
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')

BANNER = """################################################################################################
【已作废 · 2026-10-05】这份记录的形态分类是错的，不要再引用它的结论。
------------------------------------------------------------------------------------------------
错因：下面每一份的「长度」和上下文都来自 `tools/capture-defects.py`（`CTX = 260`）
      存下的**断点前后各 260 字切片**，不是模型输出全文。
      r01 这里写「长度 13213」，真文档是 25908 字符——后面还有 12695 字符没被存下来。
      于是「切片右边缘 = 文档末尾」被当成了事实，把 r01/r02/r06 误判成「写到一半」。
正确结论见  mechanism-final.txt ；全文数据见  defect-captures.json 。
本文件按惯例保留原样，不做改写。
################################################################################################
"""

path = Path(r'E:\工作\01_业务\【汐构科技】\客户跟进\AI闪光点\app\fusion\evaluations\why-unrepaired.txt')
raw = path.read_bytes().decode('utf-8')
if '【已作废' in raw:
    print('已经有失效标注了，不重复插入')
    raise SystemExit(0)

eol = '\r\n' if '\r\n' in raw else '\n'
banner = BANNER.replace('\n', eol)
path.write_bytes((banner + raw).encode('utf-8'))
print('已在 %s 顶部插入 %d 字符的失效标注（行尾 %s）'
      % (path.name, len(banner), 'CRLF' if eol == '\r\n' else 'LF'))
