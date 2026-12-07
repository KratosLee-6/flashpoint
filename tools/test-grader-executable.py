"""判分器**可执行门槛**的强制测试 —— 46 号文 round-2g 新增，零模型调用。

    python tools/test-grader-executable.py

## 守什么

2026-10-20 接手时发现的真事故：round-1 的判分器用 `importlib` 动态加载被测包，
但**没把模块注册进 `sys.modules`**。`@dataclass` 装饰器要取
`sys.modules.get(cls.__module__)`，拿不到就是 None → 判分器在**第一条 check
就崩**。而 `main` 把异常原样当失败原因打印，于是 5 条 check 全部输出同一个
`'NoneType' object has no attribute '__dict__'`——**第 2~5 条根本没跑**。

round-1 的「可证伪性检查」抓不到它：空骨架包在第 1 行就崩，退出码也是 1，
一样「可证伪」。**会拒 ≠ 会测。** round-1/2/2f 的判分器层读数因此全部作废。

本文件守住 `executable_on_real_package` 这道新门槛：

- 真实可运行包上**至少一条 check 真的执行过** → 放行；
- 全部 check 以**同一条异常**失败（= 判分器自己崩了）→ **拒绝**；
- 没有任何输出（checks 为空）→ 拒绝；
- 没给参照包 → 拒绝（没有参照就不能证明它会测）；
- 失败项各不相同（真实的语义失败）→ 放行（那是包的行为不达标，不是判分器崩了）。

## 反向验证

把门槛里的「同一条异常」判据去掉（改成只要有 checks 就放行），
`test_all_same_exception_is_rejected` 会变红。
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tools'))

from tools.five_arm import executable_on_real_package  # noqa: E402


# 一份「只会崩」的判分器：每条 check 都因同一个异常失败（复刻 round-1 的 bug）
CRASHING_GRADER = '''
import sys
from pathlib import Path

def load_module_from_path(name, path):
    import importlib.util
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)          # ← 没有 sys.modules[name] = mod
    return mod

def check_one(pkg_dir):
    ledger = load_module_from_path("qc_signal_ledger", pkg_dir / "qc_signal_ledger.py")
    return True

def check_two(pkg_dir):
    ledger = load_module_from_path("qc_signal_ledger", pkg_dir / "qc_signal_ledger.py")
    return True

def main():
    pkg = Path(sys.argv[1]).resolve()
    checks = [("one", check_one), ("two", check_two)]
    all_pass = True
    for name, fn in checks:
        try:
            fn(pkg)
            print(f"[CHECK] PASS {name}")
        except Exception as e:
            print(f"[CHECK] FAIL {name} - {e}")
            all_pass = False
    sys.exit(0 if all_pass else 1)

main()
'''

# 一份「真的会测」的判分器：第一条真的执行（PASS），第二条给语义失败
WORKING_GRADER = '''
import sys
from pathlib import Path

def check_one(pkg_dir):
    # 真的读包里的文件 → 真的执行了
    src = (pkg_dir / "qc_signal_ledger.py").read_text(encoding="utf-8")
    if "def " not in src:
        raise RuntimeError("no functions")
    return True

def check_two(pkg_dir):
    raise RuntimeError("No usable ledger API found; cannot perform check")

def main():
    pkg = Path(sys.argv[1]).resolve()
    checks = [("one", check_one), ("two", check_two)]
    all_pass = True
    for name, fn in checks:
        try:
            fn(pkg)
            print(f"[CHECK] PASS {name}")
        except Exception as e:
            print(f"[CHECK] FAIL {name} - {e}")
            all_pass = False
    sys.exit(0 if all_pass else 1)

main()
'''

# 一份「全部以同一条异常失败」的判分器（模拟判分器自己崩了，但崩在 check 内部
# 而不是加载阶段）——两条 check 抛**同一条**异常，模拟「判分器某个共同前置崩了」。
ALL_SAME_EXCEPTION_GRADER = '''
import sys
from pathlib import Path

def check_one(pkg_dir):
    raise RuntimeError("boom")

def check_two(pkg_dir):
    raise RuntimeError("boom")

def main():
    pkg = Path(sys.argv[1]).resolve()
    checks = [("one", check_one), ("two", check_two)]
    all_pass = True
    for name, fn in checks:
        try:
            fn(pkg)
            print(f"[CHECK] PASS {name}")
        except Exception as e:
            print(f"[CHECK] FAIL {name} - {e}")
            all_pass = False
    sys.exit(0 if all_pass else 1)

main()
'''


def _real_pkg(root: Path) -> Path:
    """造一个「真实可运行」的包：里面有一个**触发 round-1 崩溃**的 dataclass。

    触发条件（三者缺一不可，实测）：
      ① `from __future__ import annotations` —— 注解变字符串，
         dataclasses 必须解析真实类型；
      ② `@dataclass`；
      ③ 字段带 `field(default_factory=...)`（让解析路径走到 `_is_type` 的
         `KW_ONLY` 分支 → 取 `sys.modules.get(cls.__module__).__dict__`）。

    模块**没注册进 `sys.modules`** 时 → `AttributeError: 'NoneType' object has no
    attribute '__dict__'`——这正是 round-1 判分器在真实包上的崩法。
    """
    pkg = root / 'realpkg'
    pkg.mkdir(parents=True, exist_ok=True)
    (pkg / 'qc_signal_ledger.py').write_text(
        'from __future__ import annotations\n'
        '\n'
        'import time\n'
        'from dataclasses import dataclass, field\n'
        'from typing import Any, Dict, Optional\n'
        '\n'
        '@dataclass\n'
        'class Signal:\n'
        '    name: str\n'
        '    weight: Optional[float] = None\n'
        '    timestamp: float = field(default_factory=lambda: time.time())\n'
        '    meta: Dict[str, Any] = field(default_factory=dict)\n'
        '\n'
        'def record(sig):\n'
        '    return Signal(name=sig.get("name", ""))\n',
        encoding='utf-8')
    return pkg


class ExecutableGateTests(unittest.TestCase):
    def test_crashy_grader_is_rejected_on_real_package(self):
        """round-1 的原 bug：判分器在真实包上崩 → 必须被拒。"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pkg = _real_pkg(root)
            res = executable_on_real_package(CRASHING_GRADER, root, pkg)
            self.assertFalse(res['ok'])
            self.assertIn('崩', res['reason'] + res.get('verdict', {}).get('detail', ''))

    def test_all_same_exception_is_rejected(self):
        """全部 check 以同一条异常失败 = 判分器自己崩了 → 拒绝。"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pkg = _real_pkg(root)
            res = executable_on_real_package(ALL_SAME_EXCEPTION_GRADER, root, pkg)
            self.assertFalse(res['ok'])
            self.assertIn('同一条异常', res['reason'])

    def test_working_grader_passes(self):
        """真的会测的判分器 → 放行，并报出有几条真的执行过。"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pkg = _real_pkg(root)
            res = executable_on_real_package(WORKING_GRADER, root, pkg)
            self.assertTrue(res['ok'], res.get('reason'))
            self.assertEqual(res['passed'], 1)
            self.assertEqual(res['total'], 2)

    def test_no_real_package_is_rejected(self):
        """没给参照包 → 拒绝（没有参照就不能证明它会测）。"""
        with tempfile.TemporaryDirectory() as tmp:
            res = executable_on_real_package(WORKING_GRADER, Path(tmp), None)
            self.assertFalse(res['ok'])
            self.assertIn('参照包', res['reason'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
