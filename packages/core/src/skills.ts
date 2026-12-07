/** Skill 解析层 —— app/skills.js parse/fingerprint/isSkill 的 strict TS 移植。
 *  行为逐条对齐：frontmatter 提取、章节别名、围栏跳过、声明截断、指纹（SHA-256）。 */

export const MAX_BYTES = 256_000;
export const MAX_CHARS = 180_000;

export const LABELS: Record<SectionKey, string> = {
  inputs: '输入', outputs: '输出', constraints: '约束', steps: '步骤', dependencies: '依赖',
};

export type SectionKey = 'inputs' | 'outputs' | 'constraints' | 'steps' | 'dependencies';

const SECTION_KEYS: readonly SectionKey[] = ['inputs', 'outputs', 'constraints', 'steps', 'dependencies'];

const ALIASES: Record<SectionKey, RegExp> = {
  inputs: /^(inputs?|输入)(?:\s|$|[（(/:：])|^输入与参数$/,
  outputs: /^(outputs?|输出)(?:\s|$|[（(/:：])/,
  constraints: /^(constraints?|restrictions?|约束|限制)(?:\s|$|[（(/:：])/,
  steps: /^(steps?|workflow|instructions?|步骤|工作流|执行步骤|调用流程)(?:\s|$|[（(/:：])/,
  dependencies: /^(dependencies|requirements|依赖|依赖项|依赖安装)(?:\s|$|[（(/:：])/,
};

export interface Declaration {
  text: string;
  line: number;
  quote: string;
}

export interface ParsedSkill {
  name: string;
  description: string;
  fields: Record<SectionKey, Declaration[]>;
  warnings: string[];
}

export class SkillParseError extends Error {}

export function parse(text: string): ParsedSkill {
  if (typeof text !== 'string' || !text.trim()) {
    throw new SkillParseError('请提供非空的 SKILL.md 内容');
  }
  if (text.length > MAX_CHARS || new TextEncoder().encode(text).length > MAX_BYTES) {
    throw new SkillParseError('单份 Skill 超过大小限制（180,000 字符 / 256 KB）');
  }
  if (/[\u0000\uFFFD]/.test(text)) {
    throw new SkillParseError('请选择有效的 UTF-8 Markdown 文件');
  }
  const lines = text.replace(/^\uFEFF/, '').split(/\r?\n/);
  const fields = Object.fromEntries(
    SECTION_KEYS.map((k) => [k, [] as Declaration[]]),
  ) as Record<SectionKey, Declaration[]>;
  const warnings: string[] = [];
  let name = '';
  let description = '';
  let start = 0;

  if (lines[0]?.trim() === '---') {
    const end = lines.findIndex((line, i) => i > 0 && line.trim() === '---');
    if (end < 0) throw new SkillParseError('文件头缺少结束的 ---');
    for (let i = 1; i < end; i++) {
      const match = lines[i]!.match(/^(name|description):\s*(.*)$/);
      if (!match) continue;
      let value = match[2]!.trim();
      if (/^[|>][-+]?$/.test(value)) {
        value = '';
        while (i + 1 < end && /^\s+\S/.test(lines[i + 1]!)) {
          value += (value ? ' ' : '') + lines[++i]!.trim();
        }
      } else {
        value = value.replace(/^(['"])(.*)\1$/, '$2');
      }
      if (match[1] === 'name') name = value;
      else description = value;
    }
    start = end + 1;
  }

  let section: SectionKey | null = null;
  let level = 0;
  let fence: string | null = null;
  for (let i = start; i < lines.length; i++) {
    const line = lines[i]!;
    const marker = line.match(/^\s{0,3}(`{3,}|~{3,})/);
    if (marker) {
      if (!fence) fence = marker[1]!;
      else if (marker[1]![0] === fence[0] && marker[1]!.length >= fence.length) fence = null;
      continue;
    }
    if (fence) continue;
    const heading = line.match(/^(#{1,6})\s+(.+?)\s*#*$/);
    if (heading) {
      const hashes = heading[1]!;
      const titleRaw = heading[2]!;
      if (!name && hashes.length === 1) name = titleRaw;
      const title = titleRaw.toLowerCase().trim();
      const kind = SECTION_KEYS.find((key) => ALIASES[key].test(title));
      if (kind) {
        section = kind;
        level = hashes.length;
      } else if (hashes.length <= level) {
        section = null;
      }
      continue;
    }
    if (!description && !section && line.trim()) description = line.trim();
    if (section && line.trim()) {
      const item = line.trim().replace(/^(?:[-*+]\s+|\d+[.)]\s+)/, '').trim();
      if (item.length > 280 || fields[section].length >= 6) {
        warnings.push(LABELS[section] + '有超长或超量声明，未用于自动比较；请查看原文');
        continue;
      }
      fields[section].push({ text: item, line: i + 1, quote: line.trim() });
    }
  }
  if (!name.trim() || name.length > 160) {
    throw new SkillParseError('请用 name 文件头或一级标题提供 Skill 名称（不超过 160 字符）');
  }
  for (const key of ['inputs', 'outputs', 'constraints'] as const) {
    if (!fields[key].length) warnings.push('未识别' + LABELS[key] + '声明，需要补充或人工确认');
  }
  if (/\]\((?:\.\.?\/|scripts\/|references\/)/.test(text)) {
    warnings.push('引用的脚本或资料尚未导入，也不会执行');
  }
  return { name, description: description.slice(0, 1000), fields, warnings: [...new Set(warnings)] };
}

export function normalize(s: string): string {
  return s.normalize('NFKC').trim().replace(/^`([^`]+)`$/, '$1').replace(/\s+/g, ' ');
}

/** record.evidence 形状判定（与 validate.ts 的 skill-source 证据配合）。 */
export function isSkillLike(record: unknown): boolean {
  const r = record as { kind?: string; evidence?: { type?: string; schema?: number } } | null;
  return r?.kind === 'document' && r?.evidence?.type === 'skill-source' && r?.evidence?.schema === 1;
}

/** SHA-256 over UTF-8 —— 同步实现（备份校验路径需要），与 app/skills.js 位级一致。 */
export function fingerprint(text: string): string {
  const bytes = new TextEncoder().encode(text);
  const length = Math.ceil((bytes.length + 9) / 64) * 64;
  const data = new Uint8Array(length);
  data.set(bytes);
  data[bytes.length] = 128;
  const view = new DataView(data.buffer);
  view.setUint32(length - 8, Math.floor(bytes.length / 0x20000000));
  view.setUint32(length - 4, (bytes.length * 8) >>> 0);
  const K = [
    0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
    0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
    0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
    0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
    0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
    0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
    0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
    0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
  ];
  const hash = [0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19];
  const w = new Uint32Array(64);
  const rotate = (x: number, n: number): number => (x >>> n) | (x << (32 - n));
  for (let offset = 0; offset < length; offset += 64) {
    for (let i = 0; i < 16; i++) w[i] = view.getUint32(offset + i * 4);
    for (let i = 16; i < 64; i++) {
      const x = w[i - 15]!, y = w[i - 2]!;
      w[i] = (w[i - 16]! + (rotate(x, 7) ^ rotate(x, 18) ^ (x >>> 3)) + w[i - 7]!
        + (rotate(y, 17) ^ rotate(y, 19) ^ (y >>> 10))) >>> 0;
    }
    let [a, b, c, d, e, f, g, h] = hash;
    for (let i = 0; i < 64; i++) {
      const t1 = (h! + (rotate(e!, 6) ^ rotate(e!, 11) ^ rotate(e!, 25))
        + ((e! & f!) ^ (~e! & g!)) + K[i]! + w[i]!) >>> 0;
      const t2 = ((rotate(a!, 2) ^ rotate(a!, 13) ^ rotate(a!, 22))
        + ((a! & b!) ^ (a! & c!) ^ (b! & c!))) >>> 0;
      h = g; g = f; f = e; e = (d! + t1) >>> 0; d = c; c = b; b = a; a = (t1 + t2) >>> 0;
    }
    [a, b, c, d, e, f, g, h].forEach((v, i) => { hash[i] = ((hash[i] ?? 0) + (v ?? 0)) >>> 0; });
  }
  return hash.map((n) => n.toString(16).padStart(8, '0')).join('');
}
