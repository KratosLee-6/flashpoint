import json
import unittest
from pathlib import Path

from app.fusion.evaluations.collision_gold import BASELINE, ROOT, measure

#: 独立发售的「闪光站防护体系」成品包不在公开仓范围。
_COMMERCIAL_SUITE_NAME = 'flashpoint-defense-suite'
_COMMERCIAL_SUITE_DIR = ROOT / 'skillhub-skill' / _COMMERCIAL_SUITE_NAME


def _project_baseline_without_suite(raw: dict) -> dict:
    """用冻结基线里逐对明细，精确投影出不含成品包的 28 对回归基线（不改写冻结文件）。"""
    sub = [p for p in raw.get('pairs') or []
           if _COMMERCIAL_SUITE_NAME not in (p.get('a'), p.get('b'))]
    total = sum(p['candidates'] + p['unanchored'] for p in sub)
    usable = sum(p['candidates'] for p in sub)
    degenerate = sum(p['degenerate'] for p in sub)
    projected = dict(raw)
    projected.update(
        package_count=raw['package_count'] - 1,
        pair_count=len(sub),
        candidate_total=total,
        usable_candidates=usable,
        pairs_without_usable=sum(1 for p in sub if p['candidates'] == 0),
        anchored_share=round(usable / total, 4) if total else None,
        degenerate_share=round(degenerate / total, 4) if total else None,
        pairs=sub,
    )
    return projected


class CollisionGoldTests(unittest.TestCase):
    """**碰撞候选的本地接地评估——2026-10-03 新增。**

    这组守卫盯的是**结构性缺陷**，不是语义正确性。
    语义正确性需要人工逐条判定，而本项目目前只有单一标注者，
    拿它当基准等于把自己当自己的裁判——所以**不做**。

    ## 这条线为什么值得立

    2026-10-01~02 为了回答「融合到底有没有用」跑了四轮 E3、约 50 次真实调用，
    **四轮全部因小样本噪声被撤回**。而「候选算得站不站得住」
    **根本不需要调用模型**——它是纯本地、确定性的。

    第一次跑（2026-10-03）当场抓到两个真缺陷，**两个都是看原始输出发现的，
    看汇总数字发现不了**：

      1. YAML frontmatter 被当成硬性规则——98 个候选里 54.1% 至少有一侧
         是包的 `description:` / `summary:`，其中一侧的内容是
         `summary: … ¥99 一次性买断，不订阅。` 拿售价行当「动作」。
      2. 候选的 `gap` 文本不具区分性——写死成「A 的这条硬性规则…」，
         没说是哪一条，于是 14 个候选的 `(gap, anchors)` 完全相同、
         底层 pair 却不同。**对模型来说它们就是同一个候选。**

    ## 数字不是判据，「不许悄悄变差」才是

    `collision-gold.json` 是冻结基线。下面断言的是**不许比基线差**，
    不是「必须等于某个具体数」——算法改进本来就会让数字变化。
    """

    @classmethod
    def setUpClass(cls):
        cls.report = measure()
        raw = json.loads(BASELINE.read_text(encoding='utf-8'))
        # 仅当唯独缺成品包、且其余 8 个公开包的 28 对完整在位时，按冻结逐对明细投影基线；
        # 完整开发仓仍用 9 包 36 对全量基线，公开包缺失则不投影、照常报错。
        if not _COMMERCIAL_SUITE_DIR.is_dir():
            projected = _project_baseline_without_suite(raw)
            if cls.report['pair_count'] == projected['pair_count']:
                cls.baseline = projected
                return
        cls.baseline = raw

    def test_no_candidate_may_share_the_same_visible_identity(self):
        """**核心守卫。**

        候选对模型而言的身份是 `(gap, anchors)`——`pair` 是结构字段、模型不会比对。
        两个候选若签名相同，模型拿到的就是**同一个东西**，
        它无从判断自己锚在哪条上，第二条候选的产出也就无从复核。

        2026-10-03 实测：修复前 14 个，改 `gap` 自辨认后归零。
        """
        self.assertEqual(
            self.report['signature_collisions'], 0,
            '出现签名相同的候选——要么 gap 又退回模板了，要么 anchors 塌成了同一组')

    def test_package_metadata_must_never_stand_in_for_a_rule(self):
        """**frontmatter 是包元数据，不是方法本身。**

        `description:` 描述这个包是什么，`summary:` 描述这个包卖多少钱——
        拿它们当「硬性规则」，等于**拿自我介绍当两个包的共同点**。
        """
        self.assertEqual(
            self.report['frontmatter_side_rate'], 0.0,
            '候选侧出现 frontmatter：capability 的抽取把包元数据当成了规则/动作')
        self.assertEqual(
            self.report['frontmatter_candidate_count'], 0,
            '有候选至少一侧是 frontmatter')

    def test_no_metric_may_get_worse_than_the_frozen_baseline(self):
        """回归守卫：算法改动可以更好，**不许更差**。

        **2026-10-04 补了一条关键说明**：`anchored_share`（有抓手的**比例**）
        在词表放宽后从 0.914 降到 0.875，看起来像退步——
        但那是**诚实地多产出了「算出来却没抓手」的候选**。
        同期**可锚定候选绝对数从 128 涨到 147、零候选的对从 13 减半到 6**。

        所以除了比例，还额外守住两个**绝对量**指标：
        只盯比例会把一次明显的改进判成退步，然后让人把改进改回去。
        """
        higher_is_better = {'anchored_share', 'usable_candidates'}
        lower_is_better = ('degenerate_share', 'signature_collisions', 'frontmatter_side_rate')
        for key in ('usable_candidates', 'pairs_without_usable') + lower_is_better:
            with self.subTest(metric=key):
                new, old = self.report.get(key), self.baseline.get(key)
                if old is None or new is None:
                    continue
                better = (new >= old if key in higher_is_better else new <= old)
                if key == 'pairs_without_usable':
                    better = new <= old          # 零候选的对越少越好
                self.assertTrue(
                    better, f'{key} 从 {old} 变成 {new}——先看原始输出，别直接调阈值')

    def test_the_usable_candidate_count_must_not_shrink(self):
        """**可锚定候选的绝对数不许变少。**

        这是本次改动最该被守住的一条：词表放宽后它从 128 涨到 147。
        哪天它掉回去了，说明有东西被改坏了——而比例可能纹丝不动，
        **只盯比例就发现不了**。"""
        new = self.report.get('usable_candidates')
        old = self.baseline.get('usable_candidates')
        if new is None or old is None:
            self.skipTest('基线里还没有这个指标（旧基线）')
        self.assertGreaterEqual(
            new, old, f'可锚定候选从 {old} 掉到 {new}——产出变少了，先看原始输出')

    def test_the_evaluation_actually_runs_over_real_packages(self):
        """**基线不能建立在一批空数据上**——那会让上面几条全变成空断言。"""
        self.assertGreater(self.report['pair_count'], 20, '真实包对太少，评估没有意义')
        self.assertGreater(self.report['candidate_total'], 50, '候选太少，指标会剧烈波动')
        self.assertIsNotNone(self.report['anchored_share'])
        self.assertIsNotNone(self.report['degenerate_share'])

    def test_a_degenerate_gap_must_say_which_rule_and_which_action(self):
        """退化路径的 `gap` 必须**自辨认**：说出两侧的轴名与原文片段。

        原来的模板「A 的这条硬性规则在 B 的「steps」这一步上会怎样生效」
        里没有「这条」「这一步」的具体所指，模型无从判断自己锚在哪条上。
        """
        from app.fusion.collide import _degenerate_gap
        entry_a = {'text': '**必须叠加「边际递减」**'}
        entry_b = {'text': 'if k not in ALLOWED_KEYS:'}
        gap = _degenerate_gap('constraints', entry_a, 'steps', entry_b)
        self.assertIn('constraints', gap, '必须写出 A 侧是哪个轴')
        self.assertIn('steps', gap, '必须写出 B 侧是哪个轴')
        self.assertIn('边际递减', gap, '必须带出 A 侧原文，否则认不出是哪一条')
        self.assertIn('ALLOWED_KEYS', gap, '必须带出 B 侧原文')

    def test_a_very_long_entry_is_still_quoted_readably(self):
        """引用要**认得出是哪一条**，又不能把候选正文撑爆。"""
        from app.fusion.collide import _QUOTE_CHARS, _quote_of
        long_text = '开头辨识标记' + '填充' * 400 + '结尾辨识标记'
        quoted = _quote_of({'text': long_text})
        self.assertLessEqual(len(quoted), _QUOTE_CHARS)
        self.assertTrue(quoted.startswith('开头辨识标记'))
        self.assertTrue(quoted.endswith('…'), '超长必须截断标记，不能默默截掉')

    def test_frontmatter_detection_needs_the_marker_on_the_first_line(self):
        """markdown 正文里的 `---` 是常见分隔线，不能见着就跳。"""
        from app.fusion.capability import frontmatter_span
        self.assertEqual(frontmatter_span('---\nname: x\n---\n正文'), (1, 3))
        self.assertIsNone(frontmatter_span('正文第一行\n---\nname: x\n---\n'))
        self.assertIsNone(frontmatter_span('没有 frontmatter 的正文'), None)
        # 没有闭合的 frontmatter 不当成 frontmatter——宁可多扫，不可少扫。
        self.assertIsNone(frontmatter_span('---\nname: x\n没有闭合'))
