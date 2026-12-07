/** 领域类型 —— 与 app/core.js 既有 localStorage 数据结构逐字段对齐（M3-2 单一来源）。 */

export type RecordKind = 'session' | 'document' | 'note' | 'collision' | 'file';
export type RecordStatus = 'inbox' | 'final' | 'archived';

export interface SkillEvidence {
  type: 'skill-source';
  sha256: string;
  [key: string]: unknown;
}

export interface CollisionSourceRef {
  id: string;
  sha256: string;
  [key: string]: unknown;
}

export interface CollisionEvidence {
  method: 'skill-declarations-v1';
  sources: CollisionSourceRef[];
  executed: false;
  [key: string]: unknown;
}

export interface SparkRecord {
  id: string;
  title: string;
  body: string;
  summary: string;
  kind: RecordKind;
  project: string;
  source: string;
  created: string;
  updated: string;
  status: RecordStatus;
  favorite: boolean;
  tags: string[];
  parents: string[];
  score: number | null;
  evidence: Record<string, unknown>;
}

export interface ActivityEntry {
  title: string;
  at: string;
  [key: string]: unknown;
}

export interface Settings {
  theme: 'paper' | 'forest' | 'night';
  motion: boolean;
  sound: boolean;
}

export interface SparkState {
  version: 1;
  revision: number;
  records: SparkRecord[];
  activity: ActivityEntry[];
  settings: Settings;
}

export interface BackupPayload {
  format: 'sparkroom-backup';
  exportedAt: string;
  state: SparkState;
}

/** Skill 相关校验钩子（skills.js 的 TS 等价能力由宿主注入，核心保持零依赖）。 */
export interface SkillChecker {
  isSkill(r: SparkRecord): boolean;
  fingerprint(body: string): string;
  parse(body: string): unknown;
}

export interface SelectFilters {
  query?: string;
  status?: 'all' | 'inbox' | 'final' | 'archived' | 'favorites';
  kind?: string;
  project?: string;
  sort?: 'updated' | 'score' | 'title';
}
