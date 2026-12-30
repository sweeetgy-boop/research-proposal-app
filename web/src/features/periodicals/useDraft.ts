/** 고치던 글 — 저장 응답이 와도 쓰던 칸을 다시 채우지 않는다(한글 조합이 끊긴다). 다른 사람이 고친 자리만 얹는다. */
import * as React from "react";
import { useContent, type Content, type MakeIssue } from "./api";
import { merge, same, setAt, type Clash } from "./model";

interface State {
  draft: Content;
  /** 저장된 글과 맞춰진 때의 내 글 */
  clean: Content;
  /** 그때 저장돼 있던 글 — 서버가 다듬어 내 글과 조금 다를 수 있다 */
  base: Content;
  clashes: Clash[];
}
const fresh = (content: Content): State => ({ draft: content, clean: content, base: content, clashes: [] });

/** 저장된 글이 바뀌었으면 얹는다 */
function caughtUp(s: State, content: Content): State {
  if (same(s.base, content)) return s;
  if (same(s.draft, s.clean)) return fresh(content);
  const { merged, clashes } = merge(s.clean, s.draft, s.base, content);
  return { draft: merged, clean: content, base: content, clashes };
}

export interface Draft {
  content: Content | null;
  dirty: boolean;
  clashes: Clash[];
  edit: (change: (c: Content) => Content) => void;
  /** 겹친 자리 하나를 정한다 — 저장된 글로 바꾸거나 내 글을 둔다 */
  settle: (clash: Clash, theirs: boolean) => void;
  /** 저장하고, 남김없이 닿았으면 true */
  save: () => Promise<boolean>;
  saving: boolean;
  error: unknown;
}

export function useDraft(issue: MakeIssue): Draft {
  const [state, setState] = React.useState<State | null>(() => (issue.content ? fresh(issue.content) : null));
  const put = useContent(issue.id);
  // 저장 번호로 본다 — 저장 직후 화면이 앞 응답을 한 번 더 들고 와도 옛 글을 남의 고침으로 여기지 않게
  const [seen, setSeen] = React.useState(issue.version);
  // 저장하는 동안에는 응답을 받은 쪽(save)이 맞춘다 — 서버가 다듬은 내 글을 남의 고침으로 보지 않게
  const [saving, setSaving] = React.useState(false);
  if (issue.version > seen && !saving) {
    setSeen(issue.version);
    if (issue.content) setState(state ? caughtUp(state, issue.content) : fresh(issue.content));
  }
  const now = React.useRef(state);
  React.useLayoutEffect(() => {
    now.current = state;
  });
  const dirty = !!state && !same(state.draft, state.clean);

  const save = async () => {
    const at = now.current;
    if (!at || same(at.draft, at.clean)) return true;
    if (at.clashes.length) return false;
    const sent = at.draft;
    setSaving(true);
    try {
      const out = await put.mutateAsync({ base_version: issue.version, content: sent });
      const stored = out.content;
      if (stored) setState((s) => (s ? { ...s, clean: sent, base: stored } : fresh(stored)));
      setSeen(out.version);
      return same(now.current?.draft, sent);
    } catch {
      return false; // 까닭은 error 로 보인다
    } finally {
      setSaving(false);
    }
  };
  return {
    content: state?.draft ?? null,
    dirty,
    clashes: state?.clashes ?? [],
    edit: (change) => setState((s) => s && { ...s, draft: change(s.draft) }),
    settle: (clash, theirs) =>
      setState((s) => s && { ...s, draft: theirs ? setAt(s.draft, clash.path, clash.theirs) : s.draft, clashes: s.clashes.filter((c) => c !== clash) }),
    save,
    saving,
    error: put.error,
  };
}
