/** 可取消碰撞任务 —— app/runtime.js createCollision 的 strict TS 移植。
 *  世代计数（generation）保证取消后的迟到回调不会复活旧状态。 */

export type CollisionPhase = 'ready' | 'running' | 'result' | 'saving' | 'saved';

export interface CollisionSnapshot<T> {
  phase: CollisionPhase;
  result: T | null;
}

type Timer = ReturnType<typeof setTimeout>;

export interface CollisionJob<T> {
  start(value: T, duration: number): boolean;
  cancel(): void;
  save(persist: (value: T) => void): boolean;
  snapshot(): CollisionSnapshot<T>;
}

export function createCollision<T>({ changed = () => {},
  setTimer = setTimeout, clearTimer = clearTimeout }: {
  changed?: (s: CollisionSnapshot<T>) => void;
  setTimer?: (fn: () => void, ms: number) => Timer;
  clearTimer?: (t: Timer) => void;
} = {}): CollisionJob<T> {
  let phase: CollisionPhase = 'ready';
  let result: T | null = null;
  let timer: Timer | null = null;
  let generation = 0;
  const notify = (): void => changed({ phase, result });

  function cancel(): void {
    generation++;
    if (timer !== null) clearTimer(timer);
    timer = null;
    phase = 'ready';
    result = null;
    notify();
  }

  function start(value: T, duration: number): boolean {
    if (phase === 'running' || phase === 'saving') return false;
    const ticket = ++generation;
    result = null;
    phase = 'running';
    notify();
    const finish = (): void => {
      if (ticket !== generation) return;
      timer = null;
      result = value;
      phase = 'result';
      notify();
    };
    if (duration > 0) timer = setTimer(finish, duration);
    else finish();
    return true;
  }

  function save(persist: (value: T) => void): boolean {
    if (phase !== 'result' || !result) return false;
    phase = 'saving';
    notify();
    try {
      persist(result);
      phase = 'saved';
      notify();
      return true;
    } catch (error) {
      phase = 'result';
      notify();
      throw error;
    }
  }

  return { start, cancel, save, snapshot: () => ({ phase, result }) };
}
