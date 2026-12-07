/** 校验层 —— app/core.js validateRecord/validateState 的 strict TS 移植（行为逐条对齐）。
 *  差异：Skills 依赖改为注入（SkillChecker），避免核心层反向依赖宿主。 */
import type { RecordKind, RecordStatus, SkillChecker, SparkRecord, SparkState } from './types.ts';

export const VERSION = 1 as const;

export class ValidationError extends Error {}

const plain = (s: unknown, max = 1000): s is string =>
  typeof s === 'string' && s.length <= max;

const FIELD_LIMITS: readonly (readonly [keyof SparkRecord, number])[] = [
  ['body', 200_000], ['summary', 4_000], ['project', 200],
  ['source', 500], ['created', 100], ['updated', 100],
];
const KINDS: readonly RecordKind[] = ['session', 'document', 'note', 'collision', 'file'];
const STATUSES: readonly RecordStatus[] = ['inbox', 'final', 'archived'];

export function validateRecord(
  input: unknown,
  skills?: SkillChecker,
): SparkRecord {
  const r = input as SparkRecord;
  if (!r || typeof r !== 'object' || !plain(r.id, 180) || !r.id
      || !plain(r.title, 300) || !r.title.trim()) {
    throw new ValidationError('资料缺少有效的编号或标题');
  }
  for (const [key, max] of FIELD_LIMITS) {
    if (!plain(r[key], max)) throw new ValidationError('资料字段不完整：' + key);
  }
  if (!plain(r.kind, 30) || !KINDS.includes(r.kind)) throw new ValidationError('资料类型不支持');
  if (!STATUSES.includes(r.status) || typeof r.favorite !== 'boolean') {
    throw new ValidationError('资料状态无效');
  }
  if (!Array.isArray(r.tags) || r.tags.length > 40 || !r.tags.every((t) => plain(t, 180))) {
    throw new ValidationError('标签格式无效');
  }
  if (!Array.isArray(r.parents) || r.parents.length > 10
      || !r.parents.every((t) => plain(t, 180))) {
    throw new ValidationError('来源关系无效');
  }
  if (r.score !== null && (!Number.isFinite(r.score) || r.score < 0 || r.score > 10)) {
    throw new ValidationError('归档分须为 0–10 或空值');
  }
  if (!r.evidence || typeof r.evidence !== 'object' || Array.isArray(r.evidence)
      || JSON.stringify(r.evidence).length > 30_000) {
    throw new ValidationError('来源依据无效');
  }
  const ev = r.evidence as { type?: string; method?: string; sha256?: string; executed?: unknown; sources?: unknown };
  if (ev.type === 'skill-source') {
    if (!skills) throw new ValidationError('Skill 来源记录需要 SkillChecker 才能校验');
    if (!skills.isSkill(r) || ev.sha256 !== skills.fingerprint(r.body)) {
      throw new ValidationError('Skill 来源内容与指纹不一致');
    }
    skills.parse(r.body);
  }
  if (ev.method === 'skill-declarations-v1') {
    const refs = ev.sources;
    if (r.kind !== 'collision' || r.parents.length !== 2
        || new Set(r.parents).size !== 2 || !Array.isArray(refs) || refs.length !== 2
        || ev.executed !== false
        || !refs.every((ref: unknown, i: number) => {
          const rr = ref as { id?: string; sha256?: string } | null;
          return rr && rr.id === r.parents[i] && /^[a-f0-9]{64}$/.test(rr.sha256 ?? '');
        })) {
      throw new ValidationError('双 Skill 来源记录不完整');
    }
  }
  return r;
}

export function validateState(input: unknown, skills?: SkillChecker): SparkState {
  const s = input as SparkState;
  if (!s || s.version !== VERSION || !Array.isArray(s.records) || s.records.length > 20_000) {
    throw new ValidationError('备份版本或资料列表不正确');
  }
  s.records.forEach((r) => validateRecord(r, skills));
  const ids = new Set(s.records.map((r) => r.id));
  if (ids.size !== s.records.length) throw new ValidationError('备份含重复资料编号');

  const visiting = new Set<string>();
  const done = new Set<string>();
  const records = new Map(s.records.map((r) => [r.id, r]));
  const visit = (id: string, depth = 0): void => {
    if (depth > 200) throw new ValidationError('来源关系层级过深');
    if (visiting.has(id)) throw new ValidationError('来源关系形成循环');
    if (done.has(id)) return;
    visiting.add(id);
    const rec = records.get(id);
    if (!rec) throw new ValidationError('备份缺少碰撞的原始资料');
    for (const p of rec.parents) {
      if (!ids.has(p)) throw new ValidationError('备份缺少碰撞的原始资料');
      visit(p, depth + 1);
    }
    visiting.delete(id);
    done.add(id);
  };
  ids.forEach((id) => visit(id));

  for (const record of s.records) {
    const ev = record.evidence as { method?: string; sources?: CollisionSourceRefLike[] } | undefined;
    if (ev?.method === 'skill-declarations-v1') {
      for (const ref of ev.sources ?? []) {
        const source = records.get(ref.id);
        if (!source || !skills || !skills.isSkill(source)
            || source.evidence.sha256 !== ref.sha256) {
          throw new ValidationError('组合草稿的来源版本不匹配');
        }
      }
    }
  }
  if (!Array.isArray(s.activity) || s.activity.length > 500
      || !s.activity.every((a) => a && plain(a.title, 500) && plain(a.at, 100))) {
    throw new ValidationError('活动记录无效');
  }
  if (!s.settings || !['paper', 'forest', 'night'].includes(s.settings.theme)
      || typeof s.settings.motion !== 'boolean'
      || typeof s.settings.sound !== 'boolean') {
    throw new ValidationError('偏好设置无效');
  }
  if (!Number.isInteger(s.revision) || s.revision < 0) throw new ValidationError('数据版本号无效');
  return s;
}

interface CollisionSourceRefLike {
  id: string;
  sha256: string;
}
