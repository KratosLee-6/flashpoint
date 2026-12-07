/** 模型接入（39 号文 B3）—— 设置页录入，碰撞工作区取用。
 *  硬约束：只存在于本机内存——不写入资料库、不写入 localStorage/sessionStorage、
 *  不进日志、不随备份导出。换端点即作废密钥——旧密钥不跨端点复用。
 *  （从 app/core.js 移植，行为逐条对齐；app/core.test.cjs 经生成产物继续守卫。） */

export interface ModelAccessView {
  endpoint: string;
  model: string;
  hasKey: boolean;
}

export interface ModelAccessInput {
  endpoint?: string;
  model?: string;
  key?: string;
}

export interface ModelAccessStore {
  read(): ModelAccessView;
  set(input: ModelAccessInput): ModelAccessView;
  takeKey(endpoint: string): string;
  clear(): void;
}

export function createModelAccess(): ModelAccessStore {
  let access: { endpoint: string; model: string; key: string } | null = null;
  const store: ModelAccessStore = {
    read: () => access
      ? { endpoint: access.endpoint, model: access.model, hasKey: Boolean(access.key) }
      : { endpoint: '', model: '', hasKey: false },
    set: (input) => {
      const next = {
        endpoint: String(input.endpoint ?? '').trim(),
        model: String(input.model ?? '').trim(),
        key: String(input.key ?? ''),
      };
      if (access && access.endpoint && access.endpoint !== next.endpoint) next.key = '';
      access = next.endpoint || next.model || next.key ? next : null;
      return store.read();
    },
    takeKey: (endpoint) => (access && access.endpoint === endpoint ? access.key : ''),
    clear: () => { access = null; },
  };
  return store;
}
