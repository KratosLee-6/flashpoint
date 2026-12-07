"""把 P3 那一栏替换成「已量出地基曲线」的版本。

    python tools/_patch-p3.py

为什么用脚本：27 号文是 CRLF 行尾，文本编辑的逐行精确匹配会落空
（why-unrepaired.txt 那次已经栽过一次）。
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')
DOC = Path(r'E:\工作\01_业务\【汐构科技】\客户跟进\AI闪光点\05_建设规划\27-下一步方案规划.md')

NEW = '''### P3 · 按候选条目切分 + 本地拼装 —— 📊 **已量出地基曲线（`evaluations/size-break-curve.txt`）**

| 项 | 内容 |
|---|---|
| **为什么它从「赌博」变成「有地基」** | 2026-10-06 实测「单次输出尺寸 vs 断裂率」曲线（4 档 × n=5，`full` 档复用 16 份基线）：`one_candidate(1条)` 中位 **7305** 字 **4/5 合法** → `profiles(2条)` 13596 字 3/5 → `two_candidates(2条)` 12881 字 3/5 → `candidates(3条)` 22590 字 **1/5** → `full` 24700 字 **0/16**。 |
| **最重要的一条：两条轴一起涨** | 每档的「合法」与「达档」几乎重合：4/5 vs 3/5、3/5 vs 3/5、1/5 vs 1/5、3/5 vs 3/5。<br>对比 P0-C：**语法 0/16 → 0/8 而完整率 1/8 原地不动**——那才是「把失败搬了个地方」。<br>这次不是。**压小输出是真的在降断裂率**，不是搬家。 |
| **n=5 只能支持到哪一步** | ✅ 站得住：压小输出显著降断裂率（`0/16` vs `4/5`，差得太远）。<br>❌ 站不住：`one(4/5) > profiles(3/5) > two(3/5)` 的排序——4/5 与 3/5 只差**一个样本**，**别拿它做设计决策**。<br>⚠️ 拐点落在 **7k～22k 字之间**，具体位置还要更多样本。 |
| **落地形态** | `full` 的 24700 字一次调用 → 拆成 **~5 次 × ~7k**：`candidates` 逐条 3 次 + `profiles` 逐个 2 次 + 本地按 `orientation`/`id` 拼装。**契约不变**——拼装后仍是同一个 `RESULT_SCHEMA`，`validate_result` 照旧全量校验。开关默认 off。 |
| **成本** | 延迟 113s → 约 375s（**3.3 倍**）。用时间换通过率，**必须在 A/B 报告里显式列出**。 |
| **风险（会误杀什么）** | ① **候选之间的相互一致性会塌掉**——三条独立生成看不到彼此，可能产出互相重复或矛盾的候选，而**所有契约检查都会通过**（契约只查形状和可核验性，不查重复）；② 部分失败时的「拿到 2/3 条」是个**全新的结果状态**，极易被写成一个看起来像成功的东西；③ 引文更容易被复用成同一批，**退化（vacuous）风险上升**（见 P4）。 |
| **两个判据缺陷（已记，别忘）** | ① 本次「达档」判据是 `got >= want`，所以 `two_candidates` 第 5 次写了 **4 条**（要 2 条）也算 ✓——**超额生产穿过了这道门**。本实验量断裂率不是契约合规，所以不致命，但判据要记住。<br>② `one_candidate` 第 3 次是**合法 JSON 但 `candidates=0`**——「合法但空」。**合法 ≠ 有内容** 在每个档位都成立。 |
| **如何证伪（还没做）** | 本曲线只量了「单次受限任务是否合法」，**没量「拼装后能否过契约」**。真 A/B 要同时报：① 拼装后 `accepted` ② 候选间重复率（上升即失败）③ 每条候选引文条数分布（明显变少 = 模型在偷懒）④ 成本。**四项一起报。** |
| **前置条件** | P0-A 归因链（✅ 已就位）。**先跑「5×7k 真实拼装」验证，不要直接改默认路径。** |
'''


def main() -> int:
    text = DOC.read_text(encoding='utf-8')
    eol = '\r\n' if '\r\n' in text else '\n'
    block = NEW.replace('\n', eol)
    pat = re.compile(r'### P3[^\n]*\n(?:[^\n]*\n)*?\| \*\*前置条件\*\*[^\n]*\n', re.M)
    m = pat.search(text)
    if not m:
        print('没找到 P3 那一栏，正则没匹配上')
        return 1
    old = m.group(0)
    if '地基曲线' in old:
        print('已经是新版了，不重复写')
        return 0
    text = text[:m.start()] + block + text[m.end():]
    DOC.write_text(text, encoding='utf-8')
    print('已替换 P3 栏：旧 %d 字符 → 新 %d 字符（行尾 %s）'
          % (len(old), len(block), 'CRLF' if eol == '\r\n' else 'LF'))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
