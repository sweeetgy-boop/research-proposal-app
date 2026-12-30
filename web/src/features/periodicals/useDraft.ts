/** 저장하기 전의 내 것 하나 — 본문, 표지 제목, 고른 소식, 핵심과 심층 주제, 머리 띠, 출처 제목이 모두 이것을 쓴다.
 *  칸마다 기준(고치기 전에 저장돼 있던 것)·내 것·그사이 저장된 것을 견준다.
 *  - 저장 응답이 와도 쓰던 칸을 다시 채우지 않는다(한글 조합이 끊긴다). 저장하는 동안 쓴 것은 저장 전으로 남는다.
 *  - 남이 고친 칸만 얹는다. 함께 고친 칸은 정할 때까지 그 칸의 기준을 옮기지 않는다 — 새 내용이 또 와도 겹침이 이어지고 저장을 막는다. */
import * as React from "react";
import { keptOf, useKeep } from "./kept";
import { getAt, merge, same, setAt, settledPath, type Clash } from "./model";

interface State<T> {
  draft: T;
  /** 기준과 맞춰진 때의 내 것 */
  clean: T;
  /** 그때 저장돼 있던 것 — 서버가 다듬어 내 것과 조금 다를 수 있다 */
  base: T;
  /** 가장 새로 저장된 것 */
  stored: T;
  clashes: Clash[];
  era: string;
}
const fresh = <T,>(stored: T, era: string): State<T> => ({ draft: stored, clean: stored, base: stored, stored, clashes: [], era });

/** 저장된 것이 바뀌었으면 얹는다 */
function caughtUp<T>(s: State<T> | null, stored: T, era: string, mineWins: boolean): State<T> {
  if (!s || s.era !== era) return fresh(stored, era);
  const { merged, clashes } = merge(s.clean, s.draft, s.base, stored);
  if (mineWins) return { draft: merged, clean: stored, base: stored, stored, clashes: [], era };
  const held = (was: T) => clashes.reduce((out, c) => setAt(out, c.path, getAt(was, c.path)), stored);
  return { draft: merged, clean: held(s.clean), base: held(s.base), stored, clashes, era };
}

/** 저장하지 않은 것이 있다고 알린다. `save` 가 없으면 스스로 저장할 수 없는 것이다 */
export type Report = (key: string, dirty: boolean, save?: () => Promise<boolean>) => void;

interface Options<T> {
  issue: { id: string; version: number };
  name: string;
  /** 저장돼 있는 것 — 아직 없으면 null */
  stored: T | null;
  /** 저장하고, 저장된 것을 돌려준다 */
  send: (value: T, base_version: number) => Promise<{ version: number; stored: T | null }>;
  onDirty: Report;
  /** 이것이 바뀌면 고치던 것은 뜻이 없어진다(후보를 새로 받음) */
  era?: string;
  /** 함께 고쳤으면 묻지 않고 내 것으로 — 글이 아닌 것만 */
  mineWins?: boolean;
}
export interface Draft<T> {
  value: T | null;
  dirty: boolean;
  clashes: Clash[];
  edit: (change: (value: T) => T) => void;
  /** 겹친 자리 하나를 정한다 — 저장된 것으로 바꾸거나 내 것을 둔다 */
  settle: (clash: Clash, theirs: boolean) => void;
  /** 저장하고, 남김없이 닿았으면 true */
  save: () => Promise<boolean>;
  saving: boolean;
}

export function useDraft<T>({ issue, name, stored, send, onDirty, era = "", mineWins = false }: Options<T>): Draft<T> {
  const [state, setState] = React.useState<State<T> | null>(() => (stored === null ? null : caughtUp(keptOf<State<T>>(issue.id, name), stored, era, mineWins)));
  // 저장 번호로 본다 — 저장 직후 화면이 앞 응답을 한 번 더 들고 와도 옛것을 남의 고침으로 여기지 않게
  const [seen, setSeen] = React.useState(issue.version);
  // 저장하는 동안에는 응답을 받은 쪽(save)이 맞춘다 — 서버가 다듬은 내 글을 남의 고침으로 보지 않게
  const [saving, setSaving] = React.useState(false);
  if (issue.version > seen && !saving) {
    setSeen(issue.version);
    if (stored !== null) setState(caughtUp(state, stored, era, mineWins));
  }
  const dirty = !!state && (state.clashes.length > 0 || !same(state.draft, state.clean));
  const now = React.useRef({ state, seen, send, dirty });
  React.useLayoutEffect(() => {
    now.current = { state, seen, send, dirty };
  });

  const flight = React.useRef<Promise<boolean> | null>(null);
  const save = React.useCallback(() => {
    const go = async () => {
      const { state: at, seen: version, send: put, dirty: any } = now.current;
      if (!at || !any) return true;
      if (at.clashes.length) return false;
      const sent = at.draft;
      setSaving(true);
      try {
        const out = await put(sent, version);
        setState((s) => (s && out.stored !== null ? { ...s, clean: sent, base: out.stored, stored: out.stored } : s));
        setSeen(out.version);
        return same(now.current.state?.draft, sent);
      } catch {
        return false; // 까닭은 부른 화면이 보인다
      } finally {
        setSaving(false);
      }
    };
    // 저장하는 중에 또 부르면(로그아웃) 그 저장을 기다렸다가 남은 것을 저장한다
    const before = flight.current;
    const next = before ? before.then((ok) => ok || new Promise((done) => setTimeout(done)).then(go)) : go();
    flight.current = next;
    void next.finally(() => {
      if (flight.current === next) flight.current = null;
    });
    return next;
  }, []);

  useKeep(issue.id, name, dirty ? state : null);
  React.useEffect(() => {
    onDirty(name, dirty, save);
    return () => onDirty(name, false);
  }, [name, dirty, save, onDirty]);

  return {
    value: state?.draft ?? null,
    dirty,
    clashes: state?.clashes ?? [],
    edit: (change) => setState((s) => s && { ...s, draft: change(s.draft) }),
    settle: (clash, theirs) =>
      setState((s) => {
        if (!s) return s;
        const path = settledPath(s.draft, s.stored, clash.path);
        const take = (x: T) => setAt(x, path, getAt(s.stored, path));
        const inside = (c: Clash) => path.every((k, i) => c.path[i] === k);
        return { ...s, draft: theirs ? take(s.draft) : s.draft, clean: take(s.clean), base: take(s.base), clashes: s.clashes.filter((c) => !inside(c)) };
      }),
    save,
    saving,
  };
}
