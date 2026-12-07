/** Web 装配层（skills 面）—— app/skills.js 的生成来源（39 号文迁移B）。
 *  API 形状与旧 app/skills.js 逐键一致：
 *  {fingerprint, MAX_BYTES, parse, compose, isSkill, augment, normalize, LABELS}。
 *  build.py 用 esbuild 打成 IIFE 写进 app/skills.js；手改产物会在 CI 漂移检查里变红。 */

import { augment, compose } from './compose.ts';
import { fingerprint, isSkillLike, LABELS, MAX_BYTES, normalize, parse } from './skills.ts';
import type { SparkRecord } from './types.ts';

export const SparkSkills = {
  fingerprint,
  MAX_BYTES,
  parse,
  compose: (a: SparkRecord, b: SparkRecord) => compose(a, b),
  isSkill: isSkillLike,
  augment,
  normalize,
  LABELS,
};
