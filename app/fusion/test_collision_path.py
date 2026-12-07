import unittest

from app.fusion.evaluations.collision_path import diagnose


class CollisionPathDiagnosisTests(unittest.TestCase):
    """**「失效面优先为何不触发」的分布诊断**（2026-10-04）。

    `collision_gold.py` 量出 `degenerate_share = 94.3%`——算法在真实材料上
    几乎只跑它自己称作**主路径**的那条路。那个数不解释「为什么」，
    本组守卫把断点分布钉住。

    ## 诊断结论（真实样本，零模型调用）

    | 断点 | 改前（句法抽取） | 改后（词表白名单，2026-10-04） |
    |---|---|---|
    | S1 `shared_axes` 为空（`collide()` 直接 return） | **0** | **0** |
    | S2 `gaps` 为空 → 退化路径接管 | **28** | **21** |
    | S3 `gaps` 非空但全无抓手 | **7** | **1** |
    | **走失效面路径且拿到抓手** | **1** | **14** |

    **第一个猜测被直接排除**：主路径不触发跟「两包没有共同轴」无关。

    改前的根因：判据窄到**只在一种书写风格下成立**——
    `_scenario_terms` 只从**引号字面量**或 **`==` 右值**里抽，于是

        if k not in ALLOWED_KEYS:            ← `not in` 不是 `==`
        if not g or g in [".", "..", "/"]:    ← 同上
        if env_var_name not in env:          ← 同上
        if scan["critical"]:                 ← 引号里的小写 → 降级成 weak
        「新模型一定更好」被当成事实写进报告      ← 中文自然语言，压根不是代码

    改成**词表白名单**之后：抽得出强场景词的包 **1 → 2**
    （`device-key-attestation` 的 `Windows`、`sandbox-design-discipline` 的 `macOS`），
    **主路径产出 1 → 14**。

    ## 顺带修掉一个**一直在说谎的守卫**（在 `test_collide.py` 里）

    `LAW_TEXT = '\n'.join(t for entries in ... for t, _ in entries)`——
    `items[*]` 里放的是 **dict 不是元组**，那行实际在**解包字典的键**，
    pool 恒等于 `{'text'}`。`test_every_anchor_can_be_found_in_a_parent`
    从写下来就**一个锚点都没验证过**：它一直绿是因为候选恰好为空、循环一次没跑。
    退化路径回落修好之后它才开始真正跑，立刻暴露。
    **空断言的绿灯比红灯更危险。**

    ## 这条诊断线**不**判断这是不是缺陷

    放宽抽取范围是一个可能的修法，但 `capability._scenario_terms` 写明
    「噪声比漏报更糟……`nonce`/`val`/`tid` 这类东西占满报告」。
    放宽会换来多少真信号、又会引入多少噪声，**必须先量**。
    修法与口径由机主定。
    """

    @classmethod
    def setUpClass(cls):
        cls.report = diagnose()

    def test_the_diagnosis_actually_covers_the_real_pairs(self):
        """基线不能建立在空数据上——否则下面的断言全是空转。"""
        self.assertGreater(self.report['pair_count'], 20)
        self.assertGreater(self.report['package_count'], 5)
        self.assertEqual(len(self.report['pairs']), self.report['pair_count'])

    def test_shared_axes_is_NOT_why_the_primary_path_is_skipped(self):
        """**S1 必须是 0。**

        这是本诊断第一个被推翻的猜测：直觉上「跨域对没有共同轴」最像原因，
        但实测 `shared_axes` 为空的**一对都没有**。留着这条断言，
        下次谁再提出这个解释，可以直接指出来。
        """
        self.assertEqual(self.report['stage_counts'].get('S1_shared_empty', 0), 0,
                         '出现了 shared_axes 为空的对——主路径不触发的原因可能换了，'
                         '本诊断的结论要重做')

    def test_the_real_breakpoint_is_the_scenario_term_extraction(self):
        """**多数对连强场景词都抽不出来**，所以根本走不到「是否被覆盖」那一步。"""
        zero_term = sum(1 for r in self.report['pairs'] if r['strong_terms_checked'] == 0)
        self.assertGreater(zero_term / self.report['pair_count'], 0.5,
                           '抽不出强场景词的对不再占多数——根因可能变了，诊断要重做')

    def test_the_breakpoint_distribution_is_pinned(self):
        """把当前分布钉住：**分布一变就红**，避免它悄悄漂移而没人知道。

        2026-10-04 词表放宽后，主路径产出 **1 → 14** 对。
        这里把**下限**钉住：跌回个位数就说明口径被改回去了，
        而那时没人会注意到「退化路径又接管了」。
        """
        counts = self.report['stage_counts']
        self.assertEqual(sum(counts.values()), self.report['pair_count'])
        self.assertIn('S2_no_gap_degenerate_took_over', counts)
        self.assertGreaterEqual(counts.get('primary_path_with_anchors', 0), 8,
                                '走主路径且拿到抓手的对跌到个位数了——'
                                '要么材料变了，要么词表被改回去，两种都要解释')
        # **S3（产出了却没抓手）必须很少。** 它多说明失效面在空转，
        # 而空转的失效面会挤掉退化路径的产出（2026-10-04 修过一个这样的回归）。
        self.assertLessEqual(counts.get('S3_gap_but_unanchored', 0), 3,
                             '产出了失效面却大多没抓手——退化路径会被这些空转结果挤掉')

    def test_strong_term_extraction_is_confined_to_a_handful_of_packages(self):
        """**9 个包里只有个位数抽得出强场景词**——这是整件事的要害。

        失效面能不能产出，取决于包的条件分支**恰好**写成 `X == "ProperNoun"`。
        换个书写风格（`not in`、中文、下标访问）就抽不出来。
        """
        with_strong = self.report['packages_with_strong_terms']
        self.assertLess(len(with_strong), self.report['package_count'] / 2,
                        '抽得出强场景词的包变多了——判据可能被放宽过，先确认来源')

    def test_every_package_profile_records_what_its_conditions_look_like(self):
        """诊断必须**能回到原文**。只给计数不给原文，等于让人重新去翻包。"""
        for name, profile in self.report['package_profiles'].items():
            with self.subTest(package=name):
                self.assertIn('condition_samples', profile)
                self.assertIn('strong_terms', profile)
                self.assertIn('weak_terms', profile)
                self.assertEqual(len(profile['condition_samples']),
                                 min(2, profile['conditions']),
                                 '有 conditions 的包必须给出样例原文')

    def test_weak_terms_are_never_treated_as_scenarios(self):
        """**弱词（小写局部变量名）永远不能变成 gap。**

        `nonce` / `val` / `tid` 变成场景词，是 `capability.py` 里写明踩过的坑。
        这条断言保证那次修复没有被回退。
        """
        from app.fusion.capability import _scenario_terms
        strong, weak = _scenario_terms('if any(n["val"] == nonce for n in self.seen[tid]):')
        self.assertEqual(strong, set(), '局部变量名被当成了强场景词')
        self.assertTrue(weak, '局部变量名应当被识别为弱词（只记数不报出）')
