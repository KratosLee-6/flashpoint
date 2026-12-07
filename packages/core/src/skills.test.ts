/** skills 层对齐测试：与 app/skills.js 既有行为逐条对齐（含与官方 sha256 的位级一致）。 */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { parse, fingerprint, normalize, isSkillLike, SkillParseError, MAX_CHARS } from '../src/skills.ts';

const SAMPLE = `---
name: 示例技能
description: 用于对齐测试的合成 Skill。
---

# 示例技能

用于对齐测试的合成 Skill。

## 输入

- evidence.json
- \`reports/\` 目录

## 输出

- report.md

## 约束

- 只使用已核实的资料

## 步骤

1. 读取 evidence.json
2. 生成 report.md

## 依赖

- Node.js 20+
`;

test('fingerprint matches node:crypto SHA-256 bit-for-bit', () => {
  for (const text of [SAMPLE, '', '中文内容 ✨ unicode', 'x'.repeat(100_000)]) {
    assert.equal(fingerprint(text), createHash('sha256').update(text, 'utf8').digest('hex'));
  }
});

test('parse extracts frontmatter name/description and section declarations with line numbers', () => {
  const parsed = parse(SAMPLE);
  assert.equal(parsed.name, '示例技能');
  assert.equal(parsed.description, '用于对齐测试的合成 Skill。');
  assert.deepEqual(parsed.fields.inputs.map((d) => d.text), ['evidence.json', '`reports/` 目录']);
  assert.equal(parsed.fields.inputs[0]!.line, 12);
  assert.deepEqual(parsed.fields.outputs.map((d) => d.text), ['report.md']);
  assert.deepEqual(parsed.fields.constraints.map((d) => d.text), ['只使用已核实的资料']);
  assert.deepEqual(parsed.fields.dependencies.map((d) => d.text), ['Node.js 20+']);
  assert.equal(parsed.warnings.length, 0);
});

test('parse handles fenced code and heading aliases', () => {
  const doc = '# 工具\n\n## 步骤\n\n```md\n## 步骤\n- 不是声明，围栏内跳过\n```\n\n- 真实步骤\n';
  const parsed = parse(doc);
  assert.equal(parsed.fields.steps.length, 1, '围栏内标题不切换章节');
  assert.equal(parsed.fields.steps[0]!.text, '真实步骤');
});

test('parse warnings: missing declarations and external references', () => {
  const parsed = parse('# 空技能\n\n正文行。\n\n参见 [脚本](scripts/run.py)。\n');
  assert.ok(parsed.warnings.some((w) => w.includes('输入')));
  assert.ok(parsed.warnings.some((w) => w.includes('输出')));
  assert.ok(parsed.warnings.some((w) => w.includes('约束')));
  assert.ok(parsed.warnings.some((w) => w.includes('尚未导入')));
});

test('parse rejects empty, oversized, and corrupted input', () => {
  assert.throws(() => parse(''), SkillParseError);
  // 注意：'---\nname: x\n---\n' 的 name 合法（缺约束只是 warning），与原版行为一致——不抛
  const big = '# ' + 'x'.repeat(MAX_CHARS + 10);
  assert.throws(() => parse(big), /大小限制/);
  assert.throws(() => parse('\uFFFD'), /UTF-8/);
});

test('normalize: NFKC + backtick unwrap + whitespace collapse', () => {
  assert.equal(normalize('  `evidence.json`  '), 'evidence.json');
  assert.equal(normalize('ａｂｃ'), normalize('abc')); // 全角 → 半角
});

test('isSkillLike requires document kind + skill-source + schema 1', () => {
  assert.equal(isSkillLike({ kind: 'document', evidence: { type: 'skill-source', schema: 1 } }), true);
  assert.equal(isSkillLike({ kind: 'note', evidence: { type: 'skill-source', schema: 1 } }), false);
  assert.equal(isSkillLike({ kind: 'document', evidence: { type: 'skill-source' } }), false);
  assert.equal(isSkillLike(null), false);
});
