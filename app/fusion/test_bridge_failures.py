"""`bridge_failures()` 的守卫：机制级失效面必须是**可核的结构事实**。

## 这条算子为什么要有

`bridge()` 只回答「结构上有没有共同轴」，`surfaces` 也只是把
「A 的第一条 / B 的第一条」并排摆着——**它从不说「A 在 B 的哪个场景下没被覆盖」**。
而那才是跨包碰撞真正会发生的地方。

## 两次自己踩到的坑

1. **噪声**：`if any(n["val"] == nonce for n in self.seen[tid]):` 贡献了
   `nonce` 和 `val` 两个"场景词"，可那是 B 的**局部变量**，不是环境场景。
   三个 gap 里两个是噪声——**噪声比漏报更糟**，每个 gap 都要有人或模型去处理。
2. **非对称**：只查「B 的场景 A 没覆盖」时，把两个包对调就查出 0 个，
   像是"没有缺口"。真实的失效面是**双向**的。
"""
import unittest

from app.fusion.capability import bridge_failures


def _cap(conditions, constraints, label='X'):
    return {
        'label': label,
        'items': {'conditions': [{'text': t, 'evidence': {'quote': t}}
                                 for t in conditions],
                  'constraints': [{'text': t, 'evidence': {'quote': t}}
                                  for t in constraints]},
    }


class ScenarioTermTests(unittest.TestCase):
    def test_a_proper_noun_scenario_is_strong(self):
        from app.fusion.capability import _scenario_terms
        strong, weak = _scenario_terms('if platform.system() == "Windows":')
        self.assertIn('Windows', strong)
        self.assertNotIn('Windows', weak)

    def test_local_variable_names_are_not_scenarios(self):
        """`nonce` / `val` 是局部变量，**不是环境场景**——第一版把它们当场景了。"""
        from app.fusion.capability import _scenario_terms
        strong, weak = _scenario_terms('if any(n["val"] == nonce for n in self.seen[tid]):')
        self.assertEqual(strong, set(), '小写局部变量不该算环境场景')
        self.assertIn('nonce', weak)
        self.assertIn('val', weak)

    def test_encoding_spellings_are_never_scenarios(self):
        from app.fusion.capability import _scenario_terms
        strong, weak = _scenario_terms('open(image_path, "rb")')
        self.assertEqual(strong | weak, set())


class BridgeFailuresTests(unittest.TestCase):
    def test_an_uncovered_scenario_is_reported_with_its_source(self):
        a = _cap([], ['两引擎必须并存', '模块函数排在对象方法之前'])
        b = _cap(['if platform.system() == "Windows":'], [])
        f = bridge_failures(a, b)
        self.assertEqual(f['gap_count'], 1)
        gap = f['gaps'][0]
        self.assertEqual(gap['scenario_term'], 'Windows')
        self.assertEqual(gap['side'], 'B')
        self.assertIn('Windows', gap['from_side']['text'])
        self.assertTrue(gap['from_side']['evidence'], 'gap 必须带引文——它要能被核')

    def test_a_covered_scenario_is_not_reported(self):
        a = _cap([], ['Windows 上必须收紧权限'])
        b = _cap(['if platform.system() == "Windows":'], [])
        f = bridge_failures(a, b)
        self.assertEqual(f['gap_count'], 0, 'A 已经覆盖这个场景，不该报成缺口')
        self.assertEqual(f['covered'], 1)

    def test_the_backward_check_uses_bs_own_constraints(self):
        """**这条守卫是为一个真 bug 立的，而且第一版抓不住它。**

        双向检查里 backward 那一侧曾经误用了 **A 的 constraints**（应该是 B 的）。
        但第一版守卫构造的输入里，A、B 的 constraints **都不含那个场景词**，
        所以用哪一边结果都一样——**改坏了也全绿**。

        所以这里必须让**只有正确那一侧**含场景词：
          · A 自己覆盖了 Windows（写在自己的 constraints 里）
          · B 没提 Windows
        于是 backward（A 的场景 → B 的约束）必然是 1 个缺口；
        若代码误用 A 的 constraints，就会算成 0 而变红。
        """
        a = _cap(['if platform.system() == "Windows":'],
                 ['Windows 上必须收紧权限'])
        b = _cap([], ['两引擎必须并存'])
        f = bridge_failures(a, b)
        self.assertEqual(f['forward_gaps'], 0, 'B 没有条件分支，不该有 forward 缺口')
        self.assertEqual(f['backward_gaps'], 1,
                         'A 的 Windows 场景在 B 的约束里没被提到——这才是真缺口')
        self.assertEqual(f['gaps'][0]['side'], 'A')
        self.assertEqual(f['gaps'][0]['scenario_term'], 'Windows')

    def test_the_check_is_symmetric(self):
        """对调两个包，缺口要跟着换边。"""
        a = _cap(['if platform.system() == "Windows":'], [])
        b = _cap([], ['两引擎必须并存'])
        forward = bridge_failures(a, b)
        backward = bridge_failures(b, a)
        self.assertEqual(forward['gap_count'], 1)
        self.assertEqual(backward['gap_count'], 1)
        self.assertEqual(forward['gaps'][0]['side'], 'A')
        self.assertEqual(backward['gaps'][0]['side'], 'B',
                         '对调之后缺口必须换边，否则说明只查了固定一侧')

    def test_local_variables_are_counted_but_not_listed(self):
        a = _cap([], ['两引擎必须并存'])
        b = _cap(['if any(n["val"] == nonce for n in self.seen[tid]):'], [])
        f = bridge_failures(a, b)
        self.assertEqual(f['gap_count'], 0, '局部变量不该算缺口')
        self.assertGreaterEqual(f['weak_terms'], 2,
                                '但要记下来有几个被排除了——静默丢弃同样是骗人')

    def test_missing_inputs_are_reported_as_not_computable(self):
        f = bridge_failures(_cap([], []), _cap(['x'], ['y']))
        self.assertEqual(f['gap_count'], 0)
        self.assertIn('不等于', f['note'],
                      '算不出来必须说「算不出来」，不能让人以为「没有缺口」')

    def test_both_branches_return_the_same_keys(self):
        """**算不出来时崩掉，是最不该发生的事**——那正是材料不足的路径。

        早返回少给几个键，调用方就会 KeyError，而输出看起来只是「这次没结果」。
        """
        short = bridge_failures(_cap([], []), _cap([], []))
        full = bridge_failures(_cap(['if platform.system() == "Windows":'], []),
                                _cap(['x'], ['y']))
        self.assertEqual(set(short), set(full),
                         '两个分支返回的键必须一致，否则调用方只在某条路径上会崩')

    def test_it_claims_no_semantic_verification(self):
        """它是**结构事实**，不是语义理解——这条不许含糊。"""
        a = _cap([], ['两引擎必须并存'])
        b = _cap(['if platform.system() == "Windows":'], [])
        self.assertFalse(bridge_failures(a, b)['semantic_verified'])


class RealPackageTests(unittest.TestCase):
    """用仓库里真实的两包跑一遍——守卫不能只在玩具输入上成立。"""

    def layer(self):
        from app.fusion.engine import inspect_packages
        p = inspect_packages('skillhub-skill/ast-static-scan-arch',
                             'skillhub-skill/device-key-attestation',
                             goal='把静态分析里的证据链方法用到设备密钥证明上')
        return p['capability']['A'], p['capability']['B']

    def test_the_real_pair_produces_the_windows_gap(self):
        a, b = self.layer()
        f = bridge_failures(a, b)
        terms = {g['scenario_term'] for g in f['gaps']}
        self.assertIn('Windows', terms,
                      '真实两包之间，A 的约束确实一次都没提 Windows——这是可核的事实')
        self.assertGreater(f['checked'], 0)

    def test_the_result_is_deterministic(self):
        a, b = self.layer()
        self.assertEqual(bridge_failures(a, b), bridge_failures(a, b),
                         '同一个输入两次必须完全一致——它要进 packet 的可复现路径')


class AnalysisMedianTests(unittest.TestCase):
    """**中位数函数自己会有偏差，而输出看起来完全正常。**

    三个分析工具早期都写成 `xs[len(xs) // 2]`——对**偶数**长度那是排好序后的
    第 4 个（0 基），即**偏大的那个**。于是 6 个方向里 3 个达标时报「50%」
    而不是 33%，所有中位数系统性偏乐观，而表里看不出任何异常。

    这是第十四次「看起来做了其实没有」，也是最难自己发现的一类：
    **偏差在测量工具里，不在被测对象里。**
    """

    def load_median(self, filename):
        import importlib.util
        from pathlib import Path
        name = 'median_probe_' + filename.replace('-', '_').replace('.py', '')
        spec = importlib.util.spec_from_file_location(
            name, str(Path(__file__).resolve().parents[2] / 'tools' / filename))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module.med

    def test_even_length_takes_the_average_not_the_upper_middle(self):
        for filename in ('e3-rescore-product.py', 'e3-product-analyze.py'):
            with self.subTest(tool=filename):
                med = self.load_median(filename)
                six = [0.0, 0.0, 0.0, 1.0, 1.0, 1.0]
                self.assertEqual(med(six), 0.5,
                                 f'{filename} 对 6 个元素取了偏大的那个（应为 0.5）')
                self.assertEqual(med([0.0, 0.0, 1.0]), 0.0,
                                 f'{filename} 奇数长度必须取正中间')

    def test_the_third_tool_uses_a_correct_median_too(self):
        """`e3-analyze.py` 的中位数原来是**内联**的（不在 `med()` 里），
        所以上面那条覆盖不到它。已经抽成模块级 `median()`，这里一并盯住。"""
        from app.fusion.evaluations.e3_arms import median
        self.assertEqual(median([0.0, 0.0, 0.0, 1.0, 1.0, 1.0]), 0.5)
        self.assertEqual(median([0.0, 0.0, 1.0]), 0.0)
        self.assertEqual(median([]), 0.0)

    def test_arm_sample_sizes_are_visible_before_comparing(self):
        """**臂间比较的样本量必须对等，而且必须一眼看得见。**

        同一个臂可能同时存在于多个留档里（旧的五臂那次 + 后来单独放大的那次）。
        重评工具早期无脑合并，于是 `b_only` 变成 11 次而 `both_bridge` 只有 8 次——
        **拿不等样本比中位数**。差一个数量级看不出来，表却和以前一模一样。

        所以重评工具必须：① 能指定读哪些留档（`--only=`）；
        ② 在表里直接打出每个臂的样本量。
        """
        import importlib.util
        from pathlib import Path
        src = Path(__file__).resolve().parents[2] / 'tools' / 'e3-rescore-product.py'
        text = src.read_text(encoding='utf-8')
        self.assertIn('--only=', text, '重评工具必须能指定读哪些留档')
        spec = importlib.util.spec_from_file_location('rs', str(src))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.assertIn('e3-five-arm-product-bonly.json', module.ARCHIVES,
                      '单独放大的 b_only 留档必须在默认集合里')
        # 表头里必须出现样本量列
        self.assertIn('方向', text, '表头保留')
        self.assertTrue('runs' in text or 'n=' in text,
                        '表里必须打出每个臂的运行次数')

    def test_a_small_denominator_is_reported_as_unmeasurable_not_as_zero(self):
        """**分母不足必须说「测不出来」，不能给一个比率。**

        2026-10-01 分组统计：分母<8 的方向标准差 26.5%，分母>=8 的只有 15.2%。
        实测同一个产出方向，标识符只有 3 个时报 100% 新颖、5 个时报 0%——
        **比率在小分母上根本不可用**。

        更危险的是把不可测当 0：`0%` 会被读成「测出来了，是零」，
        而「测不出来」是完全不同的结论。
        """
        from app.fusion.evaluations import e3_novelty
        a, b = 'replicas: 3\nowner: platform\n', 'timeout_seconds: 30\n'
        # 只有 3 个标识符的机制
        thin = {'title': 't', 'new_mechanism': 'alpha beta gamma',
                'from_a': '', 'from_b': '', 'steps': ['s'], 'artifacts': []}
        s = e3_novelty.score_direction_v2(thin, a, b)
        self.assertLess(s['marker_count'], e3_novelty.MIN_DENOMINATOR)
        self.assertFalse(s['measurable'])
        self.assertIsNone(s['novelty_v2'],
                          '分母不足时必须是 None（不可测），不是 0.0（测出来是零）')
        self.assertIsNotNone(s['novelty_raw'], '旧口径原样保留作对照')
        self.assertFalse(s['novel_and_grounded_v2'],
                         '不可测的方向不能算「既新又落地」')

    def test_absolute_counts_survive_a_thin_denominator(self):
        """**计数没有分母问题**——分母 3 时「新造了 2 个」仍然是事实，
        而 2/3=67% 听起来像个结论其实不可信。"""
        from app.fusion.evaluations import e3_novelty
        thin = {'title': 't', 'new_mechanism': 'alpha beta gamma',
                'from_a': '', 'from_b': '', 'steps': ['s'], 'artifacts': []}
        s = e3_novelty.score_direction_v2(thin, 'replicas: 3\n', 'owner: platform\n')
        self.assertEqual(s['new_marker_count'], 3, '三个都不在母包里 → 新造 3 个')
        self.assertEqual(s['marker_count'], 3)
        self.assertIsNone(s['novelty_v2'], '比率仍应报不可测')

    def test_a_wide_denominator_is_measured_normally(self):
        from app.fusion.evaluations import e3_novelty
        wide = {'title': 't',
                'new_mechanism': ' '.join('tok%d' % i for i in range(12)),
                'from_a': '', 'from_b': '', 'steps': ['s'], 'artifacts': []}
        s = e3_novelty.score_direction_v2(wide, 'replicas: 3\n', 'owner: platform\n')
        self.assertTrue(s['measurable'])
        self.assertIsNotNone(s['novelty_v2'], '分母达标时必须给比率')

    def test_the_min_denominator_is_derived_not_guessed(self):
        """门槛是量出来的（分母<8 标准差 26.5% vs 分母>=8 的 15.2%），
        所以它不许被随手调小来「让数据变好看」。"""
        from app.fusion.evaluations import e3_novelty
        self.assertEqual(e3_novelty.MIN_DENOMINATOR, 8,
                         '改了门槛就必须同时给出新的分组统计来支撑')

    def test_odd_length_is_unaffected(self):
        med = self.load_median('e3-rescore-product.py')
        self.assertEqual(med([0.0, 1.0, 1.0]), 1.0)
        self.assertEqual(med([0.0, 0.0, 1.0]), 0.0)


if __name__ == '__main__':
    unittest.main()
