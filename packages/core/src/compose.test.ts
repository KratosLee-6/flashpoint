/** compose + collision 的行为对齐测试。 */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { compose, augment } from './compose.ts';
import { fingerprint, parse } from './skills.ts';
import { createCollision } from './collision.ts';
import { makeRecord } from './domain.ts';
import type { SkillChecker, SparkRecord } from './types.ts';

const SKILL_A_BODY = `---
name: 采集证据
description: 从 evidence.json 读取证据。
---

# 采集证据

## 输入

- evidence.json

## 输出

- evidence-summary.md

## 约束

- 只读不写
`;

const SKILL_B_BODY = `---
name: 撰写报告
description: 从证据摘要生成报告。
---

# 撰写报告

## 输入

- evidence-summary.md
- style-guide.md

## 输出

- report.md

## 步骤

1. 汇总
2. 成稿
`;

function stub(): SkillChecker {
  return { isSkill: () => true, fingerprint: (body) => fingerprint(body), parse: () => null };
}

function skillRecord(id: string, body: string): SparkRecord {
  return makeRecord({
    id, title: id, body, kind: 'document',
    evidence: { type: 'skill-source', schema: 1, sha256: fingerprint(body) },
  }, stub());
}

test('compose chains A output → B input and lists missing inputs', () => {
  const a = skillRecord('skill-a', SKILL_A_BODY);
  const b = skillRecord('skill-b', SKILL_B_BODY);
  const result = compose(a, b, stub());
  assert.equal(result.method, 'skill-declarations-v1');
  assert.deepEqual(result.parents, ['skill-a', 'skill-b']);
  assert.ok(result.copy.includes('1 组同名'), 'evidence-summary.md 应匹配为衔接点');
  assert.ok(result.body.includes('style-guide.md'), '缺失输入应列出');
  assert.ok(result.body.includes('未调用模型'), '诚实边界声明在正文');
});

test('compose rejects same body / fingerprint mismatch / non-skill', () => {
  const a = skillRecord('skill-a', SKILL_A_BODY);
  const clone = { ...a, id: 'clone' };
  const checker = stub();
  assert.throws(() => compose(a, clone, checker), /内容不同/);
  const tampered = { ...skillRecord('skill-a', SKILL_A_BODY), evidence: { type: 'skill-source', schema: 1, sha256: 'f'.repeat(64) } };
  assert.throws(() => compose(tampered, skillRecord('skill-b', SKILL_B_BODY), checker), /指纹不一致/);
  assert.throws(() => compose(makeRecord({ id: 'n' }), a, checker), /已导入/);
});

test('augment appends human notes and reparses; oversized rejected', () => {
  const out = augment(SKILL_A_BODY, { constraints: '补充约束一\n- 补充约束二' });
  assert.ok(out.includes('## 约束（人工补充）'));
  assert.ok(out.includes('- 补充约束二'));
  assert.ok(parse(out).fields.constraints.length >= 3);
  assert.throws(() => augment(SKILL_A_BODY, { inputs: 'x'.repeat(1601) }), /1,600/);
});

test('createCollision: start/cancel generation prevents late finish; save guards phase', async () => {
  type Snap = { phase: string; result: string | null };
  const events: Snap[] = [];
  let realTimer: ReturnType<typeof setTimeout> | null = null;
  const job = createCollision<string>({
    changed: (s) => events.push({ phase: s.phase, result: s.result }),
    setTimer: ((fn: () => void, _ms: number) => {
      // 手动控制触发时机
      realTimer = setTimeout(fn, 5);
      return realTimer;
    }) as never,
  });
  assert.equal(job.start('结果', 5), true);
  job.cancel();                                    // 取消 → 迟到的 finish 必须失效
  await new Promise((r) => setTimeout(r, 20));
  assert.equal(job.snapshot().phase, 'ready');
  assert.equal(job.snapshot().result, null);
  assert.ok(realTimer !== null);

  assert.equal(job.start('结果2', 0), true);       // duration=0 立即完成
  assert.equal(job.snapshot().phase, 'result');
  assert.equal(job.snapshot().result, '结果2');
  const saved: string[] = [];
  assert.equal(job.save((v) => saved.push(v)), true);
  assert.equal(job.snapshot().phase, 'saved');
  assert.deepEqual(saved, ['结果2']);
  assert.equal(job.save(() => {}), false, 'saved 阶段不能再 save');
});
