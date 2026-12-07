/** 共享核心一致性测试：TS 移植必须与 app/core.js 既有行为逐条对齐（M3-2 验收）。 */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  validateRecord, validateState, ValidationError, makeRecord, initial,
  select, stats, exportPayload, readBackup, markdown, escape,
} from '../src/index.ts';

test('makeRecord fills defaults and passes validation', () => {
  const r = makeRecord({ title: '测试记录' });
  assert.equal(r.kind, 'note');
  assert.equal(r.status, 'inbox');
  assert.equal(r.favorite, false);
  assert.ok(r.id.startsWith('spark-'));
});

test('validateRecord rejects bad kind/status/score (parity with core.js)', () => {
  assert.throws(() => validateRecord(makeRecord({ kind: 'evil' as never })), ValidationError);
  assert.throws(() => validateRecord(makeRecord({ status: 'gone' as never })), ValidationError);
  assert.throws(() => validateRecord(makeRecord({ score: 11 })), /归档分/);
  assert.throws(() => validateRecord(makeRecord({ title: '  ' })), /编号或标题/);
});

test('validateState: duplicate ids and cycles rejected', () => {
  const a = makeRecord({ id: 'a' });
  const b = makeRecord({ id: 'b', parents: ['a'] });
  const c = makeRecord({ id: 'c', parents: ['b'] });
  const state = initial({ records: [a, b, c] });
  assert.doesNotThrow(() => validateState(state));
  // 循环
  (state.records.find((r) => r.id === 'a') as typeof a).parents = ['c'];
  assert.throws(() => validateState(state), /循环/);
});

test('collision evidence requires exactly two distinct parents + declared refs', () => {
  // skill-source 证据需要 SkillChecker；用桩提供指纹能力（指纹规则本身由 skills 层测）
  const stub = { isSkill: () => true, fingerprint: () => 'a'.repeat(64), parse: () => null };
  const sha = 'a'.repeat(64);
  const pa = makeRecord({ id: 'pa', title: 'PA', evidence: { type: 'skill-source', sha256: sha } }, stub);
  const pb = makeRecord({ id: 'pb', title: 'PB', evidence: { type: 'skill-source', sha256: sha } }, stub);
  const state = initial({ records: [pa, pb] });
  const mkCollision = (sources: unknown[]) => makeRecord({
    kind: 'collision', parents: ['pa', 'pb'],
    evidence: { method: 'skill-declarations-v1', executed: false, sources },
  }, stub);
  const good = mkCollision([
    { id: 'pa', sha256: sha }, { id: 'pb', sha256: sha },
  ]);
  assert.doesNotThrow(() => validateState({ ...state, records: [...state.records, good] }, stub));
  // 缺一条来源 / 单 parent —— 都必须拒。
  // 注意：非法记录不能经 makeRecord 构造（它自身会先抛），直接组装原始对象。
  const raw = (over: Record<string, unknown>) => ({
    id: 'cx', title: 'CX', body: '', summary: '', kind: 'collision',
    project: '', source: 'test', created: '2026-01-01', updated: '2026-01-01',
    status: 'inbox', favorite: false, tags: [], parents: ['pa', 'pb'],
    score: null, evidence: {}, ...over,
  });
  assert.doesNotThrow(() => validateState({
    ...state,
    records: [...state.records, raw({ evidence: { method: 'skill-declarations-v1', executed: false, sources: [{ id: 'pa', sha256: sha }, { id: 'pb', sha256: sha }] } })],
  }, stub));
  assert.throws(() => validateState({
    ...state,
    records: [...state.records, raw({ evidence: { method: 'skill-declarations-v1', executed: false, sources: [{ id: 'pa', sha256: sha }] } })],
  }, stub), /双 Skill 来源/);
  const soloParent = raw({ evidence: { method: 'skill-declarations-v1', executed: false, sources: [] }, parents: ['pa'] });
  assert.throws(() => validateState(
    { ...state, records: [...state.records, soloParent as never] }, stub,
  ), /双 Skill 来源/);
});

test('select honors status/kind/favorites and search terms', () => {
  const recs = [
    makeRecord({ id: '1', title: '架构笔记', kind: 'note', tags: ['tag1'] }),
    makeRecord({ id: '2', title: '会话记录', kind: 'session' }),
    makeRecord({ id: '3', title: '旧存档', status: 'archived' }),
    makeRecord({ id: '4', title: '已定稿', status: 'final', favorite: true }),
  ];
  assert.equal(select(recs, { query: '架构' }).length, 1);
  assert.equal(select(recs, { status: 'archived' })[0]?.id, '3');
  assert.equal(select(recs, { status: 'favorites' })[0]?.id, '4');
  assert.equal(select(recs, { kind: 'session' })[0]?.id, '2');
});

test('stats counts live records only', () => {
  const s = stats([
    makeRecord({ kind: 'session' }), makeRecord({ kind: 'document' }),
    makeRecord({ status: 'archived' }),
  ]);
  assert.equal(s.total, 2);
  assert.equal(s.sessions, 1);
  assert.equal(s.documents, 1);
});

test('exportPayload/readBackup roundtrip and format guard', () => {
  const state = initial({ records: [makeRecord()] });
  const payload = exportPayload(state);
  assert.equal(payload.format, 'sparkroom-backup');
  const restored = readBackup(JSON.stringify(payload));
  assert.deepEqual(restored.records, state.records);
  assert.throws(() => readBackup('{"format":"other"}'), /完整备份/);
  assert.throws(() => readBackup('not json'), /JSON/);
});

test('markdown escapes html and renders fenced code as text', () => {
  const html = markdown('# 标题\n\n```py\n<img onerror=x>\n```\n\n**bold**');
  assert.ok(html.includes('<h2>标题</h2>'));
  assert.ok(html.includes('&lt;img onerror=x&gt;'), '代码块内容必须转义');
  assert.ok(html.includes('<strong>bold</strong>'));
  assert.ok(!html.includes('<img'), '不允许 raw HTML 通过');
});

test('escape covers the five dangerous chars', () => {
  assert.equal(escape(`<>&"'`), '&lt;&gt;&amp;&quot;&#39;');
});
