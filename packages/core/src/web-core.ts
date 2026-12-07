/** Web 装配层（core 面）—— app/core.js 的生成来源（39 号文迁移B）。
 *  build.py 用 esbuild 把本文件打成 IIFE 写进 app/core.js；手改产物会在 CI 的
 *  「重新生成 + git diff」漂移检查里当场变红。
 *  SkillChecker 注入：core 的 validate/compose 需要 isSkill/fingerprint/parse，
 *  这里绑定本包 skills.ts 的同名实现——与旧 app/core.js 依赖 app/skills.js 的
 *  行为逐条一致（见 tools/core-parity.mjs）。 */

import { exportPayload as exportPayloadCore, initial, makeRecord as makeRecordCore,
         readBackup as readBackupCore, select, stats, uid } from './domain.ts';
import { escape, markdown } from './render.ts';
import { fingerprint, isSkillLike, parse } from './skills.ts';
import { VERSION, validateRecord as validateRecordCore, validateState as validateStateCore } from './validate.ts';
import { createModelAccess } from './model-access.ts';
import type { SkillChecker, SparkRecord, SparkState } from './types.ts';

const skills: SkillChecker = { isSkill: (r) => isSkillLike(r), fingerprint, parse };
const modelAccess = createModelAccess();

export const Spark = {
  VERSION,
  escape,
  uid,
  validateRecord: (input: unknown): SparkRecord => validateRecordCore(input, skills),
  validateState: (input: unknown): SparkState => validateStateCore(input, skills),
  makeRecord: (fields: Partial<SparkRecord> = {}): SparkRecord => makeRecordCore(fields, skills),
  initial,
  select,
  stats,
  exportPayload: (state: SparkState) => exportPayloadCore(state, skills),
  readBackup: (text: string) => readBackupCore(text, skills),
  markdown,
  modelAccess,
};
