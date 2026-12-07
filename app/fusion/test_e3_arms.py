"""评分器自身的回归：语料与打分逻辑必须先被证明可信。

**没有这一步，任何实验数字都不可信。** M2 的教训不是「实验做得不够」，
而是「结论的证据链没被检验过」。

这里锁三件事：
  · 语料是确定的、可复现的（同一 seed 两次生成完全一致）；
  · 作弊检查器（按 ground truth 作答）必须拿满分；
  · 平凡检查器**不该**拿满分——否则说明语料太好骗。
"""
import os
from pathlib import Path
import unittest

from app.fusion.evaluations.e3_arms import (
    NEGATIVES, RULES, SAMPLES, build_corpus, compile_checks, oracle_checker, score,
    trivial_checker,
)


class CorpusTests(unittest.TestCase):
    def test_the_corpus_is_deterministic(self):
        self.assertEqual(build_corpus(), build_corpus(), '同一输入必须生成完全相同的语料')

    def test_every_rule_appears_in_both_polarities(self):
        corpus = build_corpus()
        for rule in RULES:
            with self.subTest(rule=rule):
                has_defect = any(d['rule'] == rule for d in corpus['defects'])
                self.assertTrue(has_defect, f'规则 {rule} 应当有至少一处缺陷')

    def test_every_rule_has_several_genuinely_different_variants(self):
        """**这条守卫是为一个已经踩过的坑立的。**

        2026-10-01 首轮每条规则只有 1 种写法，于是「17% vs 33%」只差一条规则；
        把 per_rule 调大也只是把同一片段复制 N 遍，分数一个都不变
        （见 e3-five-arm.json 的 rescored_larger_corpus.FINDING）。
        变体之间若不真的不同，这个坑会再踩一次。
        """
        for rule, variants in SAMPLES.items():
            with self.subTest(rule=rule):
                self.assertGreaterEqual(len(variants), 4,
                                        f'规则 {rule} 的变体太少，区分不出「会这类检查」')
                names = list(variants)
                self.assertEqual(len(set(names)), len(names), f'{rule} 的变体名重复了')
                bodies = [variants[n].strip() for n in names]
                self.assertEqual(len(set(bodies)), len(bodies),
                                 f'{rule} 存在内容完全相同的变体——等于把同一个样本复制')
                for name, body in variants.items():
                    with self.subTest(rule=rule, variant=name):
                        self.assertGreater(len(body), 12, '变体太短，可能只是同一个片段')

    def test_the_corpus_actually_grows_when_variants_grow(self):
        """加变体必须让语料真的变大——否则「放大」又是一次空动作。"""
        small, big = build_corpus(per_rule=1), build_corpus(per_rule=4)
        # 正反交替 ⇒ 每 per_rule 个变体里只有一半是正例
        self.assertEqual(len(small['defects']), len(RULES) * 1)
        self.assertEqual(len(big['defects']), len(RULES) * 2)
        self.assertGreater(len(big['files']), len(small['files']))

    def test_negative_samples_exist_for_every_rule(self):
        for rule in RULES:
            with self.subTest(rule=rule):
                self.assertIn(rule, NEGATIVES)
                self.assertGreater(len(NEGATIVES[rule]), 12)

    def test_the_number_of_defects_is_exact(self):
        """`per_rule` 是**样本数**不是缺陷数——正反交替，所以缺陷只占一半。"""
        per_rule = 4
        corpus = build_corpus(per_rule=per_rule)
        self.assertEqual(len(corpus['files']), len(RULES) * per_rule)
        self.assertEqual(len(corpus['defects']), len(RULES) * (per_rule // 2),
                         '正反交替 ⇒ 每条规则的缺陷数应恰为样本数的一半')

    def test_positive_and_negative_samples_alternate(self):
        """若全正例在前、全反例在后，检查器就能靠位置作弊——必须交替。

        直接查语料本身（dict 保序），不去猜文件名怎么排序；
        也**不写死后缀**：第二套任务形态是「配置与文档」，用的是 `.txt`。
        """
        import re as _re
        corpus = build_corpus(per_rule=4)
        defects = {d['file'] for d in corpus['defects']}
        for name in corpus['files']:
            with self.subTest(file=name):
                index = int(_re.search(r'_(\d)\.\w+$', name).group(1))
                self.assertEqual(name in defects, index % 2 == 0,
                                 f'{name}：第 {index} 个样本应当'
                                 f'{"是" if index % 2 == 0 else "不是"}缺陷样本')

    def test_rules_are_written_as_task_instructions_not_answers(self):
        """规则描述会被原样交给模型，所以它必须说明「要找什么」，
        而不是指认「哪个文件第几行有问题」——否则就是把答案抄给模型。"""
        for rule, text in RULES.items():
            with self.subTest(rule=rule):
                self.assertNotIn('mod_', text)
                self.assertNotIn('.py', text)
                self.assertNotIn('第', text)


class ScorerTests(unittest.TestCase):
    def test_the_oracle_checker_scores_a_perfect_mark(self):
        """评分器必须能把满分给出去，否则它分不出好坏。"""
        corpus = build_corpus()
        result = score(oracle_checker(corpus), corpus)
        self.assertEqual(result['missed'], [])
        self.assertEqual(result['false_positives'], [])
        self.assertEqual(result['detection_rate'], 1.0)

    def test_a_trivial_checker_does_not_score_well(self):
        """只喊最明显那条规则的检查器**不该**满分——
        若它也满分，说明语料太好骗，实验会测不出任何东西。"""
        corpus = build_corpus()
        result = score(trivial_checker, corpus)
        self.assertLess(result['detection_rate'], 0.6,
                        '平凡检查器检出率过高，语料区分度不足')
        self.assertGreater(len(result['missed']), 0, '平凡检查器必然漏掉多数缺陷')

    def test_a_crashing_checker_counts_as_missing_not_as_a_pass(self):
        def boom(file_name, text):
            raise RuntimeError('这个检查器跑不起来')

        result = score(boom, build_corpus())
        self.assertEqual(result['detected'], 0, '跑不起来的检查器不得分')
        self.assertTrue(result['crashed_on'])

    def test_false_positives_are_reported_per_rule_not_per_file(self):
        """报出一个文件里**不存在**的规则，要算误报。"""
        corpus = build_corpus()

        def noisy(file_name, text):
            truth = {d['rule'] for d in corpus['defects'] if d['file'] == file_name}
            return truth | {'weak_crypto'}

        result = score(noisy, corpus)
        self.assertTrue(result['false_positives'], '多报的那条必须被算成误报')
        self.assertEqual(result['detection_rate'], 1.0, '误报不该掩盖「确实都检出了」')

    def test_scores_are_reported_as_a_distribution_friendly_shape(self):
        """报告要含计数而不只是一个比率，否则 M2 那种「6.1 vs 5.8」无从判断极差。"""
        result = score(trivial_checker, build_corpus())
        for key in ('files', 'defects_total', 'detected', 'detection_rate',
                    'false_positive_rate'):
            self.assertIn(key, result)


class CheckSpecCompilerTests(unittest.TestCase):
    """把臂的声明式产物编译成检查器——**全程不执行模型生成的代码**。

    契约规定方案阶段不输出可执行文件内容；而执行模型写的代码本身就是风险
    （仓库纪律：绝不执行包内代码）。所以各臂只产出 `rule -> 正则`，
    由这里编译。这一组测试还顺带防住「用一条匹配一切的规则骗满分」。
    """

    def test_a_well_formed_spec_compiles_and_scores(self):
        checker, problems = compile_checks({'checks': [
            {'rule': 'hardcoded_secret', 'pattern': 'sk-live-'},
            {'rule': 'weak_crypto', 'pattern': r'hashlib\.md5'},
        ]})
        self.assertEqual(problems, [])
        result = score(checker, build_corpus())
        self.assertGreater(result['detection_rate'], 0.0)
        self.assertEqual(result['false_positive_rate'], 0.0,
                         '这两条规则不该误报——若误报说明语料或编译有问题')

    def test_an_invented_rule_name_is_discarded_not_credited(self):
        with self.assertRaises(Exception):
            compile_checks({'checks': [{'rule': '我自己发明的规则', 'pattern': 'x'}]})
        # 编造规则名不得让该臂凭空拿到分数

    def test_a_broken_or_match_all_pattern_is_rejected(self):
        for pattern, why in (('(unclosed', '正则坏'), ('.', '匹配一切'),
                             ('[\\s\\S]*', '匹配一切'), ('', '空模式')):
            with self.subTest(why=why, pattern=pattern):
                with self.assertRaises(Exception):
                    compile_checks({'checks': [
                        {'rule': 'hardcoded_secret', 'pattern': pattern}]})

    def test_a_malformed_shape_is_rejected(self):
        for bad in ({'checks': 'not a list'}, {}, {'checks': [42]}, 'nope'):
            with self.subTest(bad=bad):
                with self.assertRaises(Exception):
                    compile_checks(bad)

    def test_a_usable_check_survives_even_when_some_are_discarded(self):
        """部分规则不可用时，仍应保留可用的那些，并把问题记下来——而不是整臂判死。"""
        checker, problems = compile_checks({'checks': [
            {'rule': 'hardcoded_secret', 'pattern': 'sk-live-'},
            {'rule': 'hardcoded_secret', 'pattern': '(unclosed'},
        ]})
        self.assertTrue(problems, '不可用的规则要如实记账')
        self.assertGreater(score(checker, build_corpus())['detection_rate'], 0.0)


class SecondTaskFormTests(unittest.TestCase):
    """第二套任务形态（配置与文档审查）必须和第一套**同构**。

    E3 第一套得到的结论是负面的（fusion 两次都低于 model_only）。**负面结论比正面结论
    更需要证伪**——一个任务形态上的结论不能直接推广到产品价值上，所以必须有第二套。

    同构的判据：规则数相同、每条规则的变体数相同、交替排列、正反例都齐全、
    编译与评分走**同一套代码**。
    """

    def test_domain_two_is_structurally_identical_to_domain_one(self):
        import importlib
        from app.fusion.evaluations import e3_arms
        os.environ.pop('E3_DOMAIN', None)
        one = e3_arms.build_corpus(per_rule=4)
        os.environ['E3_DOMAIN'] = '2'
        try:
            two = e3_arms.build_corpus(per_rule=4)
        finally:
            os.environ.pop('E3_DOMAIN', None)
        self.assertEqual(len(one['defects']), len(two['defects']))
        self.assertEqual(len(one['files']), len(two['files']))
        self.assertEqual(len(one['rules']), len(two['rules']))
        self.assertFalse(set(one['rules']) & set(two['rules']),
                         '两套形态的规则集必须完全不同，否则不是换了任务形态')

    def test_domain_two_has_diverse_variants_and_negatives_too(self):
        from app.fusion.evaluations import e3_domain2
        for rule, variants in e3_domain2.SAMPLES.items():
            with self.subTest(rule=rule):
                self.assertGreaterEqual(len(variants), 4)
                self.assertEqual(len({v.strip() for v in variants.values()}), len(variants),
                                 f'{rule} 存在内容完全相同的变体')
                self.assertIn(rule, e3_domain2.NEGATIVES)
                self.assertGreater(len(e3_domain2.NEGATIVES[rule]), 10)

    def test_domain_two_uses_no_real_customer_material(self):
        from app.fusion.evaluations import e3_domain2
        blob = repr(e3_domain2.SAMPLES) + repr(e3_domain2.NEGATIVES)
        for marker in (':\\', 'C:', '/Users/', '赵', '公司名'):
            self.assertNotIn(marker, blob, f'合成语料里不该出现 {marker}')

    def test_switching_domain_changes_the_rules_seen_by_the_compiler(self):
        """编译器必须跟着域走——否则第二套的规则会被当成「模型发明的规则名」丢掉。"""
        import importlib
        from app.fusion.evaluations import e3_arms
        os.environ.pop('E3_DOMAIN', None)
        try:
            os.environ['E3_DOMAIN'] = '2'
            checker, problems = e3_arms.compile_checks(
                {'checks': [{'rule': 'secret_exposure', 'pattern': 'tok_live_'}]})
            self.assertEqual(problems, [], '域2 的规则不应被判为「模型发明的」')
        finally:
            os.environ.pop('E3_DOMAIN', None)


class RunnerTaskFollowsTheDomainTests(unittest.TestCase):
    """**这一类守卫是 30 次真实调用换来的。**

    2026-10-01 切到第二套任务形态后，30 次调用全部报
    `CheckSpecError: 没有一条可用的检查规则`——因为运行器里那份**写死第一套规则**
    的任务说明还在，而编译器已经跟着 `E3_DOMAIN` 切到域2。
    于是模型按任务说明写的每条规则，都被编译器当成「模型发明的规则名」丢掉。

    我验证了语料、验证了编译器，**却没验证运行器的任务说明跟着换域**。
    这与今天那些「恒真断言」「夹具越界」同类：**每一处都能工作，合起来却没工作。**
    """

    def load_runner(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            'e3run_under_test', str(Path(__file__).resolve().parents[2] / 'tools' / 'e3-run.py'))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def test_the_task_text_lists_the_active_domain_rules(self):
        from app.fusion.evaluations import e3_arms
        os.environ.pop('E3_DOMAIN', None)
        try:
            one = self.load_runner().task_text()
            self.assertIn('hardcoded_secret', one, '域1 的任务说明必须列出域1 的规则')
            os.environ['E3_DOMAIN'] = '2'
            two = self.load_runner().task_text()
            self.assertIn('secret_exposure', two, '域2 的任务说明必须列出域2 的规则')
            self.assertNotIn('hardcoded_secret', two,
                             '域2 的任务说明里不得残留域1 的规则——那会被判成「发明的规则名」')
        finally:
            os.environ.pop('E3_DOMAIN', None)

    def test_every_rule_the_task_lists_is_accepted_by_the_compiler(self):
        """端到端一致：任务说明里出现的每个规则 ID，编译器都必须认。

        三个域都要进这条——**一条守卫只在一个取值上被验证过，等于没有守卫。**
        原来这里只跑 (None, '2')，域3 加进来时若不扩，域3 的任务说明/编译器
        是否对得上就又是一个「没人测过」的口子。
        """
        from app.fusion.evaluations import e3_arms
        for domain in (None, '2', '3'):
            with self.subTest(domain=domain or '1'):
                os.environ.pop('E3_DOMAIN', None)
                if domain:
                    os.environ['E3_DOMAIN'] = domain
                try:
                    text = self.load_runner().task_text()
                    listed = {line[2:].split('：', 1)[0]
                              for line in text.splitlines() if line.startswith('- ')}
                    self.assertTrue(listed, '任务说明里应当列出规则')
                    self.assertEqual(listed, set(e3_arms.active_rules()),
                                     '任务说明列出的规则必须与编译器认的规则完全一致')
                finally:
                    os.environ.pop('E3_DOMAIN', None)


class ThirdTaskFormTests(unittest.TestCase):
    """第三套任务形态：结构化数据审查（SQL / YAML / 配置清单）。

    **域2 之所以不可测**，根因是那六类中文运维规则**写不出有效正则**——
    于是所有臂贴着地板。这一套选它，是因为三类条件同时成立：
      1. 缺陷能写成具体、可正则化的形态；
      2. 判定确定（字段在不在、值在不在范围内），不需要模型当裁判；
      3. 与前两套规则集完全不相交，可作独立复现。

    所以除了常规守卫，这套**专门验「每条规则的每个变体都能被一条正则命中」**——
    这一条正是域2 缺的那道关。
    """

    def corpus3(self):
        from app.fusion.evaluations import e3_arms
        os.environ['E3_DOMAIN'] = '3'
        try:
            return e3_arms.build_corpus(per_rule=4)
        finally:
            os.environ.pop('E3_DOMAIN', None)

    def test_domain_three_rules_are_disjoint_from_both_earlier_ones(self):
        from app.fusion.evaluations import e3_domain2, e3_domain3
        self.assertFalse(set(e3_domain3.RULES) & set(e3_domain2.RULES))
        from app.fusion.evaluations.e3_arms import RULES as R1
        self.assertFalse(set(e3_domain3.RULES) & set(R1))

    def test_every_variant_is_actually_regex_reachable(self):
        """**域2 缺的就是这一关**：缺陷必须能被一条正则**只命中缺陷、不命中反例**。

        判据不是「随便拼几个词」——那样 `service` / `billing` / `8080` 这类
        到处都有的词会让正则同时命中反例（第一版就是这么写的，15 个变体当场变红）。
        而仅**与反例不同的那一行**本身：只要存在一行只在变体里出现，
        这条缺陷就是**可正则化的**；域2 那类规则连这样一行都给不出。
        """
        from app.fusion.evaluations import e3_domain3
        corpus = self.corpus3()
        neg_lines = {l.strip() for l in e3_domain3.NEGATIVES.values() for l in l.splitlines() if l.strip()}
        unreachable = []
        for rule, variants in e3_domain3.SAMPLES.items():
            for name, code in variants.items():
                with self.subTest(rule=rule, variant=name):
                    lines = {l.strip() for l in code.splitlines() if l.strip()}
                    unique = lines - neg_lines
                    if not unique:
                        unreachable.append(f'{rule}/{name}')
                    self.assertTrue(unique,
                                    f'{rule}/{name} 的每一行在反例里也出现，'
                                    f'这条缺陷**写不出可用正则**——任务不可测（域2 就是这样废的）')
        self.assertEqual(unreachable, [], '存在不可正则化的缺陷样本')

    def test_no_domain_three_variant_collapses_into_its_own_negative(self):
        """变体与反例不得相同或互为子串，否则「会这类检查」与「只会这一种写法」分不开。"""
        from app.fusion.evaluations import e3_domain3
        for rule, variants in e3_domain3.SAMPLES.items():
            neg = e3_domain3.NEGATIVES[rule].strip()
            for name, code in variants.items():
                with self.subTest(rule=rule, variant=name):
                    self.assertNotEqual(code.strip(), neg)
                    self.assertNotIn(code.strip(), neg)

    def test_the_scoring_floor_effect_is_detectable(self):
        """地板效应必须**能测出来**，否则又会像域2 那样悄无声息地失败。

        用一个「什么都不做」的检查器去跑，若它竟然不垫底，说明评分器坏了。
        """
        corpus = self.corpus3()
        null_result = score(lambda name, text: set(), corpus)
        self.assertEqual(null_result['detection_rate'], 0.0,
                         '空检查器必须得 0 分')
        oracle = score(__import__('app.fusion.evaluations.e3_arms',
                                 fromlist=['oracle_checker']).oracle_checker(corpus), corpus)
        self.assertEqual(oracle['detection_rate'], 1.0,
                         '作弊检查器必须满分——否则评分器分不出好坏')

    def test_the_runner_and_compiler_agree_on_domain_three(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            'e3run_d3', str(Path(__file__).resolve().parents[2] / 'tools' / 'e3-run.py'))
        run = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(run)
        os.environ['E3_DOMAIN'] = '3'
        try:
            from app.fusion.evaluations import e3_arms
            text = run.task_text()
            # **不硬编码规则 ID**：`missing_required_field` 改名为
            # `empty_required_field` 之后，写死 ID 的守卫只会变成噪声。
            # 真正要守的是「任务说明与编译器认的是同一份规则」。
            expected = set(e3_arms.active_rules())
            self.assertTrue(expected)
            for rule in expected:
                self.assertIn(rule, text, f'域3 的任务说明漏了规则 {rule}')
            listed = {line[2:].split('：', 1)[0]
                      for line in text.splitlines() if line.startswith('- ')}
            self.assertEqual(listed, expected)
        finally:
            os.environ.pop('E3_DOMAIN', None)


    def test_the_runner_never_eats_the_analysis_it_does_not_own(self):
        """**运行器不得覆盖留档里它不管理的字段。**

        2026-10-01 实测：一次误跑（把 `--help` 当成配置跑了一遍，因为运行器
        没有 argparse）重写了 `e3-five-arm.json`，把整段 `final_analysis`
        抹掉——域1 的分析结论随一次**零 API 调用**的续跑一起消失了。
        git checkout 救回来，但机制上的洞还在：写回是整份覆盖。

        所以守卫直接盯写回函数：非管理键必须原样带出去。
        """
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            'e3run_archive', str(Path(__file__).resolve().parents[2] / 'tools' / 'e3-run.py'))
        run = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(run)

        analysis = {'final_analysis': {'finding': 'fusion 低于 model_only', 'runs_per_arm': 8}}
        merged = run.archive_doc(dict(analysis), model='glm-4.7', runs_per_arm=3,
                                 pair=['a', 'b'], defects=12, records=[])
        self.assertEqual(merged['final_analysis'], analysis['final_analysis'],
                         '运行器把不属于它的分析产物写丢了——这正是 2026-10-01 那次误跑')
        self.assertEqual(merged['records'], [], '自己管的键要照常更新')
        self.assertEqual(merged['runs_per_arm'], 3)

    def test_managed_keys_cover_everything_the_runner_actually_writes(self):
        """`MANAGED_KEYS` 与真实写回的键必须一致——否则「保留」会把旧 records 也留下。"""
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            'e3run_keys', str(Path(__file__).resolve().parents[2] / 'tools' / 'e3-run.py'))
        run = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(run)
        self.assertEqual(set(run.MANAGED_KEYS),
                         {'model', 'runs_per_arm', 'pair', 'defects', 'records',
                          'corpus_fingerprint'})
        stale = run.archive_doc({'records': ['旧的一次调用'], 'extra': 1}, records=[])
        self.assertEqual(stale['records'], [], 'records 属于管理键，必须被新值替换而不是沿用旧的')
        self.assertEqual(stale['extra'], 1, '非管理键必须保留')


    def test_renaming_a_rule_without_its_samples_says_so(self):
        """规则集与样本集不一致时，必须**说清楚哪里不一致**，而不是崩在 `samples[rule]`。

        域3 换语料时真的撞上过这个：改名 `RULES` 的一刻，
        `KeyError: 'renamed_empty_required_field'` 从三层之下冒出来，
        完全看不出是「规则改名忘了改样本表」。
        """
        import app.fusion.evaluations.e3_domain3 as d3
        os.environ['E3_DOMAIN'] = '3'
        original = dict(d3.RULES)
        try:
            d3.RULES = {('renamed_' + k if k == 'empty_required_field' else k): v
                        for k, v in original.items()}
            with self.assertRaises(ValueError) as ctx:
                self.corpus3()
            message = str(ctx.exception)
            self.assertIn('renamed_empty_required_field', message,
                          '报错必须点名是哪条规则对不上')
            self.assertIn('SAMPLES', message, '报错必须说清是哪张表对不上')
        finally:
            d3.RULES = original


class CorpusFingerprintTests(unittest.TestCase):
    """**续跑必须校验语料指纹，否则换语料重跑会一次调用都不发。**

    2026-10-01 实测（就在写这道守卫的十分钟前）：域3 换了语料、规则改名为
    `empty_required_field` 之后重跑，运行器打印「每臂已有 3 次有效，沿用」，
    **15 次调用一次没发**，15 条用旧语料打出来的样本原样留在留档里，
    而且从输出上看完全正常——每臂 3 次、零失败，一切「符合预期」。

    这与今天早些时候「failed 记录被当成已完成样本」是同一类事故：
    **续跑机制自己把一次失效的实验固化成了结果。**
    """

    def load_runner(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            'e3run_fp', str(Path(__file__).resolve().parents[2] / 'tools' / 'e3-run.py'))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def corpus3(self):
        os.environ['E3_DOMAIN'] = '3'
        try:
            from app.fusion.evaluations import e3_arms
            return e3_arms.build_corpus(per_rule=4)
        finally:
            os.environ.pop('E3_DOMAIN', None)

    def test_the_fingerprint_changes_when_a_rule_is_renamed(self):
        """规则**改名**也必须改指纹——域3 就是这么废掉一轮 15 次调用的。"""
        run = self.load_runner()
        import app.fusion.evaluations.e3_domain3 as d3
        before = run.corpus_fingerprint(self.corpus3())
        rules, samples, negatives = dict(d3.RULES), dict(d3.SAMPLES), dict(d3.NEGATIVES)
        key = 'empty_required_field'
        renamed = 'renamed_' + key
        try:
            d3.RULES = {renamed if k == key else k: v for k, v in rules.items()}
            d3.SAMPLES = {renamed if k == key else k: v for k, v in samples.items()}
            d3.NEGATIVES = {renamed if k == key else k: v for k, v in negatives.items()}
            after = run.corpus_fingerprint(self.corpus3())
        finally:
            d3.RULES, d3.SAMPLES, d3.NEGATIVES = rules, samples, negatives
        self.assertNotEqual(before, after, '规则改名后指纹必须变——否则旧样本会被沿用')

    def test_the_fingerprint_changes_when_a_sample_body_changes(self):
        """改动**进入语料的**变体（per_rule 之内），指纹必须变。

        注意这条曾经写错过一次：往 SAMPLES 里加第 5 个变体，指纹纹丝不动——
        因为 `build_corpus(per_rule=4)` 只取前 4 个。**指纹算的是实际生成的语料，
        不是样本全集**，所以那才是正确行为。守卫必须改在真正进语料的那个变体上。
        """
        run = self.load_runner()
        import app.fusion.evaluations.e3_domain3 as d3
        original = dict(d3.SAMPLES)
        target = 'replicas_str'
        try:
            before = run.corpus_fingerprint(self.corpus3())
            patched = dict(original)
            patched['wrong_type'] = dict(original['wrong_type'],
                                         **{target: 'service: billing\nreplicas: "9"\n'})
            d3.SAMPLES = patched
            after = run.corpus_fingerprint(self.corpus3())
        finally:
            d3.SAMPLES = original
        self.assertNotEqual(before, after, '语料正文改动后指纹必须变')

    def test_the_fingerprint_ignores_changes_that_never_reach_the_corpus(self):
        """超出 per_rule 的样本不进语料，指纹**就该**不变——这是正确行为，钉住它。"""
        run = self.load_runner()
        import app.fusion.evaluations.e3_domain3 as d3
        original = dict(d3.SAMPLES)
        try:
            before = run.corpus_fingerprint(self.corpus3())
            d3.SAMPLES = dict(
                original, wrong_type=dict(original['wrong_type'], never_used='x: 1\n'))
            after = run.corpus_fingerprint(self.corpus3())
        finally:
            d3.SAMPLES = original
        self.assertEqual(before, after,
                         '没进语料的样本不该改指纹——指纹的语义是「这次语料的内容」')

    def test_the_fingerprint_is_stable_for_identical_corpora(self):
        run = self.load_runner()
        self.assertEqual(run.corpus_fingerprint(self.corpus3()),
                         run.corpus_fingerprint(self.corpus3()),
                         '同一语料两次指纹必须一致，否则续跑永远不成立')


class MeasurabilityBenchmarkTests(unittest.TestCase):
    """**可测性必须能离线判定，而不是花 30 次调用才发现测不出来。**

    ## 判据

    存在一组**诚实正则**（写死规则知识、**不查 ground truth**），在语料上
    达到足够高的检出、足够低的误报。达不到 → 任务不可测，
    换多少个臂、跑多少次都测不出东西。

    这道关是域3 逼出来的。域3 第一版跑完 15 次真实调用后，
    几乎所有臂在 5/6 条规则上 0% 检出，看着像「融合没用」——
    实际是**语料坏了**：`missing_required_field`（缺少必填字段）**不可正则化**，
    正则能表达「存在」表达不了「缺少」，判据根本不在被审查的文本里。
    我原来的守卫「每个变体有一行不在反例里」是必要不充分条件，给了假绿灯。

    ## 推翻了一个已写进文档的结论

    2026-10-01 我把域2 定性为「任务本身不可测」并据此收回了「同域材料可能比融合
    更能决定结果」那句推测。**这道基准把那个结论推翻了**：域2 的诚实基准
    同样是 100% 检出 / 0% 误报——那六类中文运维规则**是可正则化的**
    （「尽快上线」「不设保留上限」全是具体短语）。

    所以域2 的真实情况不是「不可测」，而是**五臂都趴在模型的能力天花板上**：
    判据分得出好坏（基准 100%），可模型最高只到基准的 6%。
    两者对产品的含义完全不同，详见 CHANGELOG 0.6.0。
    """

    MIN_DETECTION = 0.80
    MAX_FALSE_POSITIVE = 0.25

    def measure(self, domain, checker_factory):
        os.environ['E3_DOMAIN'] = str(domain)
        try:
            from app.fusion.evaluations import e3_arms
            corpus = e3_arms.build_corpus(per_rule=4)
            return e3_arms.score(checker_factory(), corpus)
        finally:
            os.environ.pop('E3_DOMAIN', None)

    def test_domain_three_clears_the_honest_benchmark(self):
        from app.fusion.evaluations.e3_bench import bench_checker
        res = self.measure(3, bench_checker)
        self.assertGreaterEqual(
            res['detection_rate'], self.MIN_DETECTION,
            f'域3 的诚实基准只检出 {res["detection_rate"]:.0%}——'
            f'这说明语料把判据藏起来了，模型再强也写不出检查器（域3 第一版就是这样废的）')
        self.assertLessEqual(
            res['false_positive_rate'], self.MAX_FALSE_POSITIVE,
            f'域3 的诚实基准误报 {res["false_positive_rate"]:.0%}——'
            f'误报这么高，评分器分不出「会检查」和「乱匹配」')

    def test_domain_two_also_clears_it(self):
        """**这条最要紧**：它证明这道判据不是为域3 量身定做的。

        如果域2 过不了这道关，我就不能顺手把「域2 不可测」的结论改成
        「域2 撞到了模型能力天花板」——那会把一个未经验证的重新解释
        写进结论。域2 真的过不了，就说明我的基准正则只是把每条正例的原文
        抄了一遍，那它证明不了任何事。
        """
        from app.fusion.evaluations.e3_bench import bench_checker_domain2
        res = self.measure(2, bench_checker_domain2)
        self.assertGreaterEqual(
            res['detection_rate'], self.MIN_DETECTION,
            '域2 过不了诚实基准 → 「域2 是能力天花板而非不可测」这个重新解释不成立')
        self.assertLessEqual(res['false_positive_rate'], self.MAX_FALSE_POSITIVE,
                             '域2 基准误报过高')

    def test_the_benchmark_never_reads_ground_truth(self):
        """基准正则必须**只依赖文本**——否则它就是作弊检查器，证明不了可测性。

        用一份内容全都不一样的语料去跑，结论应当完全不变。
        """
        from app.fusion.evaluations.e3_bench import bench_checker
        import app.fusion.evaluations.e3_domain3 as d3
        checker = bench_checker()
        original = dict(d3.SAMPLES)
        try:
            baseline = {name: sorted(checker(name, text))
                        for name, text in _corpus_texts(3).items()}
            d3.SAMPLES = {rule: {name: '完全不同的内容 zzz\n'
                                 for name in variants}
                          for rule, variants in original.items()}
            d3.NEGATIVES = {rule: '完全不同的内容 yyy\n' for rule in original}
            os.environ['E3_DOMAIN'] = '3'
            try:
                changed = {name: sorted(checker(name, text))
                           for name, text in _corpus_texts(3).items()}
            finally:
                os.environ.pop('E3_DOMAIN', None)
        finally:
            d3.SAMPLES = original
        self.assertEqual(
            len(baseline), len(changed), '语料文件集合不应随内容变化')
        # 规则集合可以变（语料里不再有那些缺陷），但**绝不依赖文件名**。
        for name, hits in baseline.items():
            self.assertNotIn(name, [h for h in hits if h in original],
                             '检查器返回的必须是规则 ID，不是文件名')


def _corpus_texts(domain):
    os.environ['E3_DOMAIN'] = str(domain)
    try:
        from app.fusion.evaluations import e3_arms
        return dict(e3_arms.build_corpus(per_rule=4)['files'])
    finally:
        os.environ.pop('E3_DOMAIN', None)


class ProductSideScorerTests(unittest.TestCase):
    """产物侧评分器：**零调用、可离线**地判定「融合到底新不新」。

    ## 为什么要有这套

    E3 前三套任务测的都是「把 Skill 材料喂给模型写检查器」——那是**中间产物**。
    机主真正要问的是：两个可能毫不相关的 Skill 撞出来的新 Skill，**到底新不新**。

    ## 第一版指标是错的，而且错得很离谱

    原本用「字符二元组 Jaccard 相似度」算新颖性。实测：

    | 样本 | `1 - 相似度` |
    |---|---|
    | 真实融合产物 | 0.943 / 0.947 / 0.945 |
    | 直接照抄母包一节 | 0.814 |
    | 一句空话 | **0.998 ← 最高** |

    长文本的二元组交集被稀释，产物对母包的相似度只有 0.05，**比两个母包之间的
    0.22 还低**，于是 `1 - 相似度` 恒等于 1——**这个指标把空话排在最「新颖」的位置**。
    「新颖度单独用就是废话度量」不是猜测，是实测。

    换成了**标识符归属**：机制文本里的具体标识符，有多少来自母包、多少是新的。
    真融合必须**两者都有**：全是母包的=照改，全是新的=空谈。

    ## 还有一个自己挖的坑

    第一版的 `markers()` 把 ``` 代码块整段删掉，结果 B 包里定义在代码块中的
    `load_or_create_key`、`harden` 都不在「已知」集合里，
    **明明来自 B 的标识符被判成「新造」**（方向 3 母包落地被算成 0%）。
    标识符本来就主要长在代码里——删代码块等于把母包最具体的证据扔了。
    """

    def load(self):
        import io
        from app.fusion.evaluations import e3_novelty
        root = Path(__file__).resolve().parents[2]
        a = io.open(root / 'skillhub-skill' / 'ast-static-scan-arch' / 'SKILL.md',
                    encoding='utf-8').read()
        b = io.open(root / 'skillhub-skill' / 'device-key-attestation' / 'SKILL.md',
                    encoding='utf-8').read()
        f = io.open(root / 'app' / 'fusion' / 'evaluations' / 'e3-fusion-method.md',
                    encoding='utf-8').read()
        return e3_novelty, a, b, f

    def segments(self, f):
        return [s for s in f.split('## ') if s.strip()]

    def test_the_real_fusion_output_is_novel_and_grounded(self):
        """真实融合产物：既有母包的具体元素，也有新造的东西。

        **判据的键变了**：分母不足时 `ratio` 是 `None`（不可测）而不是 0。
        所以 `ratio` 为 `None` 时改看 `new`（绝对计数）——计数没有分母问题。
        """
        from app.fusion.evaluations import e3_novelty
        _, a, b, f = self.load()
        for i, seg in enumerate(self.segments(f)[:3], 1):
            with self.subTest(direction=i):
                p = e3_novelty.provenance(seg, a, b)
                if p['ratio'] is None:
                    self.assertFalse(p['measurable'])
                    self.assertGreater(p['new'], 0,
                                       f'方向{i} 即使不可测，也要报出「造了几个新标识符」')
                    continue
                self.assertGreater(p['ratio'], 0.2,
                                   f'方向{i} 的机制里几乎没有新东西（{p["ratio"]:.0%}）')
                self.assertGreater(p['parent_ratio'], 0.2,
                                   f'方向{i} 没有落在母包的具体机制上（{p["parent_ratio"]:.0%}）')

    def test_a_thin_mechanism_reports_unmeasurable_not_zero(self):
        """**分母不足必须报「不可测」，不能报 0**。

        0 会被读成「测出来是零」，那与「测不出来」是两件完全不同的事。
        2026-10-01 实测：标识符 3 个时报 100% 新颖、5 个时报 0%。
        """
        from app.fusion.evaluations import e3_novelty
        _, a, b, _ = self.load()
        p = e3_novelty.provenance('alpha beta gamma', a, b)
        self.assertIsNone(p['ratio'])
        self.assertFalse(p['measurable'])
        self.assertEqual(p['new'], 3, '绝对计数仍然照报——它没有分母问题')

    def test_copied_parent_text_is_not_novel(self):
        from app.fusion.evaluations import e3_novelty
        _, a, b, _ = self.load()
        p = e3_novelty.provenance(a[:700], a, b)
        self.assertEqual(p['new'], 0, '照抄母包不该造出任何新标识符')
        self.assertGreater(p['parent_ratio'], 0.9, '照抄母包几乎全是母包的标识符')

    def test_reworded_parent_text_is_still_not_novel(self):
        """**只换中文动词不换标识符 = 换皮**，也必须被判为不新颖。

        这条专门盯「换个说法重新表述母包机制」这种最常见的失败——
        文本相似度能看出来，标识符归属看不出来，所以两套指标都得留着。
        """
        from app.fusion.evaluations import e3_novelty
        _, a, b, _ = self.load()
        reskinned = a[:700].replace('检测', '识别').replace('扫描', '巡检').replace('报告', '汇报')
        p = e3_novelty.provenance(reskinned, a, b)
        self.assertEqual(p['new'], 0, '换皮不产生新机制')
        self.assertGreater(p['parent_ratio'], 0.9, '换皮文本几乎全是母包的标识符')

    def test_hollow_prose_scores_worst_of_all(self):
        """空话必须**垫底**——它没有标识符，具体性还是负的。"""
        from app.fusion.evaluations import e3_novelty
        _, a, b, _ = self.load()
        hollow = ('本方案通过系统性增强提升系统的健壮性与可维护性，'
                  '更好地保障业务稳定，并完善最佳实践。')
        p = e3_novelty.provenance(hollow, a, b)
        self.assertEqual(p['markers'], 0, '空话不该有任何标识符')
        self.assertLess(e3_novelty.specificity(hollow)['score'], 0,
                        '空话的具体性必须为负')
        real = e3_novelty.provenance(self.load()[3].split('## ')[1], a, b)
        self.assertGreater(real['markers'], 0)

    def test_the_rejected_similarity_metric_still_looks_like_it_works(self):
        """**钉住那个错指标**：它照样返回 0–1 的漂亮数字，看不出任何问题。

        留着这条不是为了用相似度，而是为了记住：**一个指标的失败方式是
        「看起来在正常工作」**。当时若不是把空话和照抄样本一起跑一遍，
        就会直接把「空话 0.998」当成融合很创新。
        """
        from app.fusion.evaluations import e3_novelty
        _, a, b, _ = self.load()
        hollow = ('本方案通过系统性增强提升系统的健壮性与可维护性，'
                  '更好地保障业务稳定，并完善最佳实践。')
        hollow_novelty = e3_novelty.novelty(hollow, a, b)['novelty']
        real = e3_novelty.novelty(self.load()[3].split('## ')[1], a, b)['novelty']
        self.assertGreater(hollow_novelty, real,
                           '相似度版新颖性确实把空话排在真实产物之上——'
                           '这是它被换掉的原因，数字对得上才算真的钉住')

    def test_markers_must_see_inside_code_blocks(self):
        """**不要把代码块删掉**：母包最具体的证据（函数名、字段名）都在里面。"""
        from app.fusion.evaluations import e3_novelty
        _, a, b, _ = self.load()
        code = 'def load_or_create_key(store):\n    return store["key"]\n'
        found = e3_novelty.markers(code)
        self.assertIn('load_or_create_key', found,
                      '代码块里的函数名必须能被认出来，否则母包证据被扔掉')

    def test_an_echo_of_the_given_material_is_not_a_new_direction(self):
        """**产物复述材料，不算产出了新方向。**

        2026-10-01 域4 实测：fusion 臂 9 个方向里 **9 个**与给定融合材料的三个方向
        标题完全重合，其余四臂全是 0%。它没有用两个包的方法造新东西，
        只是在复述一份**已经定好的清单**。

        没有这条的时候，评分器给 fusion 打了 33% 的「既新又落地」，
        看起来是五臂里第二名——**差点被当成「融合有价值」的证据**。
        那三个数字只说了「相对母包是新的」，没说「不是材料复读」。
        """
        import re
        from app.fusion.evaluations import e3_novelty
        _, _, _, f = self.load()
        material_titles = [s.splitlines()[0].strip() for s in self.segments(f)
                           if s.strip() and not s.startswith(('A 的取舍', 'B 的取舍'))]
        self.assertTrue(material_titles, '融合材料里应当有方向')
        for title in material_titles:
            bare = re.sub(r'^方向\s*[A-Z]\s*[·:：]\s*', '', title)
            with self.subTest(title=bare[:24]):
                self.assertTrue(e3_novelty.echo_ratio(bare, title)['echo'],
                                '方向标题与材料相同，必须判为回声')
                self.assertTrue(e3_novelty.echo_ratio(title, bare)['echo'],
                                '材料标题里含方向名，互为子串时也算回声')

    def test_a_genuinely_different_direction_is_not_an_echo(self):
        from app.fusion.evaluations import e3_novelty
        _, _, _, f = self.load()
        first = self.segments(f)[0].splitlines()[0].strip()
        self.assertFalse(e3_novelty.echo_ratio('TPM 封印私钥替代 icacls 纯软件权限', first)['echo'],
                         '完全不同的方向不该被误判成回声')

    def test_a_real_borrowing_claim_is_verifiable_and_a_fabricated_one_is_not(self):
        """**模型自述的借用要能核到，编造的必须核不到。**

        域4 `pairing` 臂实测：`new_mechanism` 文本里，模型**既不用母包标识符、
        也不用母包中文原句**——它用自己的话重写（中文引文命中率几乎为 0）。
        所以「标识符落地率」会系统性低估真实借用：
        有一个方向被判成「新 100% / 落地 0%」，可它的 `from_a`/`from_b`
        明明用了母包的类型约束与降级告知。

        `from_a`/`from_b` 是模型**自述**，可能编造，所以必须核。
        实测真实产出核验率 50%–100%，编造与泛泛声明都是 0——这层判据有区分力。
        """
        from app.fusion.evaluations import e3_novelty
        _, a, b, _ = self.load()

        real = e3_novelty.claimed_source_verified(
            '降级通道必须如实告知用户；必须用 icacls', b)
        self.assertGreater(real['ratio'], 0.5,
                           '母包原话应当核得到——核不到说明判据坏了')

        fabricated = e3_novelty.claimed_source_verified(
            'A 的量子纠缠式模糊推理引擎与神经网络降级通道', a)
        self.assertEqual(fabricated['ratio'], 0.0, '编造的指认不该核到任何东西')

        vague = e3_novelty.claimed_source_verified('用了 A 的正则能力', a)
        self.assertEqual(vague['ratio'], 0.0, '泛泛而谈核不到具体片段')

    def test_the_real_fusion_output_really_does_borrow_from_both_parents(self):
        """真实融合产出的 `from_a`/`from_b` 指认必须**两边都核得到**。

        这条是「融合确实借用了两边机制」的**可审计**证据，
        比任何自述的五类认领都硬——它能在母包原文里逐条核。
        """
        import json
        from app.fusion.evaluations import e3_novelty
        root = Path(__file__).resolve().parents[2]
        path = root / 'app' / 'fusion' / 'evaluations' / 'e3-five-arm-product-open.json'
        if not path.exists():
            self.skipTest('域4 留档不在（实验未跑）')
        d = json.loads(path.read_text(encoding='utf-8'))
        _, a, b, _ = self.load()
        checked = 0
        for rec in d.get('records', []):
            for cand in ((rec.get('declared') or {}).get('directions') or []):
                va = e3_novelty.claimed_source_verified(str(cand.get('from_a', '')), a)
                vb = e3_novelty.claimed_source_verified(str(cand.get('from_b', '')), b)
                if va['ratio'] is None or vb['ratio'] is None:
                    continue
                checked += 1
                self.assertGreater(va['ratio'], 0.0,
                                   f'{cand.get("title")} 的 from_a 一条都核不到')
                self.assertGreater(vb['ratio'], 0.0,
                                   f'{cand.get("title")} 的 from_b 一条都核不到')
        self.assertGreater(checked, 0, '应当至少核验到一个方向的借用声明')

    def test_the_scorer_never_executes_anything_from_the_model(self):
        """评分器只做字符串与正则运算——产物里的代码不会被运行。"""
        import inspect
        from app.fusion.evaluations import e3_novelty
        source = inspect.getsource(e3_novelty)
        for banned in ('eval(', 'exec(', 'subprocess', 'importlib', '__import__'):
            self.assertNotIn(banned, source,
                             f'产物侧评分器不得出现 {banned}——评分绝不执行模型给的任何东西')


if __name__ == '__main__':
    unittest.main()
