/** 领域操作 —— makeRecord/initial/select/stats/exportPayload/readBackup 移植。 */
import type { BackupPayload, SelectFilters, SkillChecker, SparkRecord, SparkState } from './types.ts';
import { VERSION, validateRecord, validateState, ValidationError } from './validate.ts';

export function uid(): string {
  const c = globalThis.crypto;
  return 'spark-' + (c?.randomUUID?.() ?? Date.now().toString(36) + Math.random().toString(36).slice(2));
}

export function makeRecord(fields: Partial<SparkRecord> = {}, skills?: SkillChecker): SparkRecord {
  const now = new Date().toISOString();
  return validateRecord({
    id: uid(), title: '未命名灵感', body: '', summary: '', kind: 'note',
    project: '', source: '手动记录', created: now, updated: now, status: 'inbox',
    favorite: false, tags: [], parents: [], score: null, evidence: {}, ...fields,
  }, skills);
}

export function initial(seed: { records: SparkRecord[] }): SparkState {
  return {
    version: VERSION, revision: 0,
    records: seed.records.map((r) => ({ ...r, favorite: false, status: 'inbox' })),
    activity: [], settings: { theme: 'paper', motion: true, sound: false },
  };
}

export function select(records: SparkRecord[], filters: SelectFilters = {}): SparkRecord[] {
  const term = String(filters.query ?? '').trim().toLocaleLowerCase();
  const out = records.filter((r) =>
    (filters.status === 'archived' ? r.status === 'archived' : r.status !== 'archived')
    && (!filters.kind || r.kind === filters.kind)
    && (!filters.project || r.project === filters.project)
    && (filters.status !== 'final' || r.status === 'final')
    && (filters.status !== 'inbox' || r.status === 'inbox')
    && (filters.status !== 'favorites' || r.favorite)
    && (!term || [r.title, r.body, r.summary, r.project, r.source, ...r.tags]
      .join(' ').toLocaleLowerCase().includes(term)));
  const sort = filters.sort ?? 'updated';
  return out.sort(sort === 'score'
    ? (a, b) => (b.score ?? -1) - (a.score ?? -1)
    : sort === 'title'
      ? (a, b) => a.title.localeCompare(b.title, 'zh')
      : (a, b) => b.updated.localeCompare(a.updated));
}

export interface Stats {
  total: number; sessions: number; documents: number;
  final: number; favorites: number; projects: number; collisions: number;
}

export function stats(records: SparkRecord[]): Stats {
  const live = records.filter((r) => r.status !== 'archived');
  return {
    total: live.length,
    sessions: live.filter((r) => r.kind === 'session').length,
    documents: live.filter((r) => r.kind === 'document').length,
    final: live.filter((r) => r.status === 'final').length,
    favorites: live.filter((r) => r.favorite).length,
    projects: new Set(live.map((r) => r.project).filter(Boolean)).size,
    collisions: live.filter((r) => r.kind === 'collision').length,
  };
}

export function exportPayload(state: SparkState, skills?: SkillChecker): BackupPayload {
  return { format: 'sparkroom-backup', exportedAt: new Date().toISOString(), state: validateState(state, skills) };
}

export function readBackup(text: string, skills?: SkillChecker): SparkState {
  if (typeof text !== 'string') throw new ValidationError('备份内容必须是文本');
  if (new TextEncoder().encode(text).byteLength > 40_000_000) throw new ValidationError('备份超过 40 MB');
  let value: unknown;
  try {
    value = JSON.parse(text);
  } catch {
    throw new ValidationError('文件不是有效的 JSON');
  }
  const v = value as { format?: string; state?: SparkState } | null;
  if (!v || v.format !== 'sparkroom-backup') throw new ValidationError('请选择闪光点导出的完整备份');
  return validateState(v.state, skills);
}
