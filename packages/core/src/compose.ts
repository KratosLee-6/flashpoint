/** 组合草稿 —— app/skills.js compose/augment 的 strict TS 移植（行为逐条对齐）。 */
import type { SkillChecker, SparkRecord } from './types.ts';
import { fingerprint, isSkillLike, normalize, parse, LABELS } from './skills.ts';

export interface SourceRef {
  id: string;
  sha256: string | null;
}

export interface ComposeResult {
  title: string;
  copy: string;
  next: string;
  body: string;
  parents: [string, string];
  sources: [SourceRef, SourceRef];
  matches: Array<{ output: { text: string; line: number }; input: { text: string; line: number } }>;
  warnings: string[];
  contracts: [unknown, unknown];
  method: 'skill-declarations-v1';
}

/** record 必须满足 isSkillLike + 指纹一致（调用方持有 SkillChecker）。 */
export function assertSkill(record: SparkRecord, skills: SkillChecker): void {
  if (!isSkillLike(record)) throw new Error('请选择两份已导入的 Skill');
  if (record.evidence.sha256 !== skills.fingerprint(record.body)) {
    throw new Error('来源指纹不一致，请重新导入 Skill');
  }
}

export function compose(a: SparkRecord, b: SparkRecord, _skills?: SkillChecker): ComposeResult {
  if (!isSkillLike(a) || !isSkillLike(b)) throw new Error('请选择两份已导入的 Skill');
  if (a.id === b.id || a.body === b.body) throw new Error('请选择两份内容不同的 Skill');
  if (a.evidence.sha256 !== fingerprint(a.body) || b.evidence.sha256 !== fingerprint(b.body)) {
    throw new Error('来源指纹不一致，请重新导入 Skill');
  }
  const A = parse(a.body);
  const B = parse(b.body);
  const matches: Array<{ output: { text: string; line: number }; input: { text: string; line: number } }> = [];
  for (const output of A.fields.outputs) {
    for (const input of B.fields.inputs) {
      if (normalize(output.text) === normalize(input.text)) matches.push({ output, input });
    }
  }
  const missing = B.fields.inputs.filter((input) => !matches.some((m) => m.input === input));
  const warnings = [...A.warnings.map((w) => 'A：' + w), ...B.warnings.map((w) => 'B：' + w)];
  if (!matches.length) warnings.push('没有找到 A 输出与 B 输入的同名声明；暂不能认定可以直接串联');
  if (missing.length) warnings.push('B 尚有 ' + missing.length + ' 项输入需要外部补充');
  warnings.push('同名声明不代表格式、语义或运行环境兼容；约束与依赖仍须逐项核对');
  const refs = (side: string, items: Array<{ line: number; text: string }>): string =>
    items.map((x) => '- ' + side + ' L' + x.line + '：' + x.text).join('\n') || '- 未声明；待补充';
  const title = (A.name + ' × ' + B.name + ' · 组合草稿').slice(0, 160);
  const summary = matches.length
    ? '找到 ' + matches.length + ' 组同名输入/输出声明，可作为 A → B 的候选衔接点。'
    : '两份真实 Skill 已读取，但尚无可直接衔接的同名声明。';
  const sections = [
    `---\nname: spark-combination-${String(a.evidence.sha256).slice(0, 8)}-${String(b.evidence.sha256).slice(0, 8)}\ndescription: ${JSON.stringify(title + '，未执行的组合草稿，使用前须完成验收。')}\n---`,
    `# ${title}`,
    '> 本地声明规则分析 · 未调用模型 · 未执行 Skill · 待验证草稿',
    `## 组合目标\n先执行 A「${A.name}」，检查产物后再交给 B「${B.name}」。此顺序是候选流程，不代表已验证兼容。`,
    `## 原始用途\n- A：${A.description || '未声明'}\n- B：${B.description || '未声明'}`,
    '## 候选衔接\n' + (matches.map((m) =>
      `- A L${m.output.line}「${m.output.text}」 ↔ B L${m.input.line}「${m.input.text}」：仅声明同名`).join('\n')
      || '- 无同名声明，先确认转换步骤或补全输入输出。'),
    '## 尚需补齐的 B 输入\n' + refs('B', missing),
    '## 输入\n' + refs('A', A.fields.inputs) + '\n' + refs('B', missing),
    '## 输出\n' + refs('B', B.fields.outputs),
    '## 约束\n' + refs('A', A.fields.constraints) + '\n' + refs('B', B.fields.constraints),
    '## 依赖\n' + refs('A', A.fields.dependencies) + '\n' + refs('B', B.fields.dependencies),
    '## 原始步骤线索\n' + refs('A', A.fields.steps) + '\n' + refs('B', B.fields.steps),
    '## 待验证工作流\n1. 核对 A/B 的全部原文、约束和外部依赖。\n2. 准备 A 的输入和 B 额外需要的输入。\n3. 人工运行 A，检查候选衔接产物的真实格式与内容。\n4. 必要时编写并测试转换步骤，再人工运行 B。\n5. 对 B 的结果按原技能要求验收；失败时记录原因，不标记成功。',
    '## 验收清单\n- [ ] A 的输入、依赖和约束均已满足\n- [ ] A 的输出符合 B 实际输入要求\n- [ ] B 的额外输入已补齐\n- [ ] 两侧约束已人工检查，没有未解决的冲突\n- [ ] 使用真实样例执行并保留证据',
    '## 未决事项\n' + warnings.map((w) => '- ' + w).join('\n'),
    `## 来源\n- A：${a.id} / SHA-256 ${a.evidence.sha256 || '未记录'}\n- B：${b.id} / SHA-256 ${b.evidence.sha256 || '未记录'}\n- 行号对应本次保存的完整来源文本；人工补充如有追加，也包含在来源文本中。`,
  ];
  return {
    title, copy: summary,
    next: missing.length ? '先补齐 B 的缺失输入，再核对候选衔接。' : '先核对声明、约束与真实产物，再执行最小样例。',
    body: sections.join('\n\n'), parents: [a.id, b.id],
    sources: [{ id: a.id, sha256: a.evidence.sha256 || null }, { id: b.id, sha256: b.evidence.sha256 || null }],
    matches, warnings, contracts: [A, B], method: 'skill-declarations-v1',
  };
}

export function augment(text: string, notes: { inputs?: string; outputs?: string; constraints?: string }): string {
  let out = text;
  for (const key of ['inputs', 'outputs', 'constraints'] as const) {
    const value = notes[key];
    if (value?.trim()) {
      if (value.length > 1600) throw new Error('每项补充不超过 1,600 字符');
      out += '\n\n## ' + (LABELS[key]) + '（人工补充）\n' + value.trim().split(/\r?\n/)
        .map((line) => '- ' + line.replace(/^[-*+]\s+/, '')).join('\n');
    }
  }
  parse(out);
  return out;
}
