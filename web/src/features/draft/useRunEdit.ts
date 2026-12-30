/** ④ 직접 수정에서 고치는 글과 그 임시 저장 (ADR 0143).
 *
 *  고치기 시작한 버전(`base`)을 글과 함께 묶는다: 고치는 동안에는 그 버전을 보이고, 임시 저장도 저장도 그 번호로 보낸다. 다른 창이 새
 *  버전을 만들면 서버가 409 로 막고, 화면은 알린 뒤 사람이 누를 때만 옮긴다. 임시 저장은 이 창이 아는 표식을 함께 보내 다른 창의 것을
 *  덮지 않는다. */
import * as React from "react";
import { useQueryClient } from "@tanstack/react-query";
import { isApiError } from "@/api/client";
import { deleteWorking, getDraft, getVersion, getWorking, putWorking, saveVersion } from "@/api/endpoints";
import { keys, useDraft, useVersion, useWorking } from "@/api/hooks";
import type { DraftOut, ReviewComment, VersionOut, WorkingIn, WorkingOut, WorkingSection } from "@/api/types";
import { useBeforeLogout } from "@/auth/beforeLogout";
import { isLoggedIn } from "@/auth/session";
import { emptyEditState, fromWorking, isDirty, toEditRequest, toWorking, type EditState } from "./editModel";
import { keepEdit, takeEdit } from "./keptEdit";
import { editsSince, moveEdits, sameTexts, settle, type Mine } from "./moveEdits";

export type SaveState = { kind: "idle" } | { kind: "saving" } | { kind: "saved"; at: string } | { kind: "error"; error: unknown };
const nothing = (): Mine => ({ state: emptyEditState(), base: null, left: [] });
const quiet = () => undefined;
/** 임시 저장의 글 — 응답을 잃은 뒤 서버의 것이 이 창이 보낸 것인지 가린다 */
const copyText = (w: Pick<WorkingIn, "note"> & { sections?: object[] }) => JSON.stringify([(w.sections as WorkingSection[] | undefined)?.map((s) => [s.section, s.texts]), w.note ?? ""]);

export function useRunEdit(id: string, editable: boolean, revisions: Map<string, ReviewComment[]>) {
  const qc = useQueryClient();
  const draft = useDraft(id);
  const current = draft.data?.version ?? null;
  const [mine, setMine] = React.useState<Mine>(nothing);
  const shown = mine.base ?? current;
  const version = useVersion(id, shown);
  const latest = useVersion(id, current);
  const working = useWorking(id);
  const sections = React.useMemo(() => version.data?.sections ?? [], [version.data]);
  const dirty = isDirty(mine.state);
  const [autosave, setAutosave] = React.useState<SaveState>({ kind: "idle" });
  /** 다른 창이 임시 저장한 글 — 덮지 않고 보여 준다 */
  const [other, setOther] = React.useState<WorkingOut | null>(null);
  const [answered, setAnswered] = React.useState(false); // "임시 저장이 있습니다" 에 답했다
  const own = React.useRef<string | undefined>(""); // 이 창이 아는 임시 저장의 표식
  const unsure = React.useRef(""); // 보냈으나 답을 받지 못한 글
  const flight = React.useRef<Promise<unknown>>(Promise.resolve());

  const now = React.useRef({ mine, sections, editable, revisions, unsafe: false });
  const unsafe = mine.left.length > 0 || (dirty && (other !== null || autosave.kind === "error"));
  React.useLayoutEffect(() => {
    now.current = { mine, sections, editable, revisions, unsafe };
  });

  const reread = React.useCallback(() => qc.invalidateQueries({ queryKey: keys.run(id) }), [qc, id]);
  const read = React.useCallback((v: number) => qc.fetchQuery({ queryKey: keys.version(id, v), queryFn: () => getVersion(id, v) }), [qc, id]);
  const newest = React.useCallback(async () => read((await qc.fetchQuery({ queryKey: keys.draft(id), queryFn: () => getDraft(id), staleTime: 0 })).version), [qc, id, read]);

  /** 지금 글을 서버에 임시 저장한다. 다른 창의 것이 있으면 덮지 않고 false */
  const send = React.useCallback(async (): Promise<boolean> => {
    const { mine: m, sections: from, editable: can, revisions: rev } = now.current;
    if (!can || !isDirty(m.state) || m.base === null || from.length === 0) return m.left.length === 0;
    if (m.left.length) return false; // 고르지 않은 글이 있으면 서버의 앞선 임시 저장(전체 글)을 그대로 둔다
    const body = toWorking(from, m.state, m.base, rev);
    const before = unsure.current;
    setAutosave({ kind: "saving" });
    try {
      unsure.current = copyText(body);
      let out;
      try {
        out = await putWorking(id, body, own.current);
      } catch (e) {
        if (!isApiError(e) || e.problem.code !== "working_conflict") throw e;
        const found = await getWorking(id);
        if (found.working && ![before, copyText(body)].includes(copyText(found.working))) {
          unsure.current = before;
          setOther(found);
          setAutosave({ kind: "idle" });
          return false;
        }
        out = await putWorking(id, body, found.mark); // 답을 잃은 내 글이거나 그 사이 없어졌다
      }
      unsure.current = "";
      own.current = out.mark;
      setOther(null);
      // saved false = 지금 버전과 같은 글(편집 칸만 열었다) — 서버가 사본을 두지 않는다
      setAutosave(out.saved ? { kind: "saved", at: new Date().toISOString() } : { kind: "idle" });
      void reread(); // ⑤·⑥ 의 "임시 편집 있음" 표시와 새 버전을 바로 알게
      return true;
    } catch (error) {
      setAutosave({ kind: "error", error });
      throw error;
    }
  }, [id, reread]);
  const store = React.useCallback(() => {
    const next = flight.current.catch(quiet).then(send);
    flight.current = next;
    return next;
  }, [send]);

  // 임시 저장(autosave): 편집이 바뀌고 1.5초 뒤 서버 작업 사본에 쓴다 (localStorage 없음)
  React.useEffect(() => {
    if (!editable || !dirty || mine.left.length || sections.length === 0) return;
    const t = window.setTimeout(() => void store().catch(quiet), 1500);
    return () => window.clearTimeout(t);
  }, [mine, dirty, editable, sections, revisions, store]);
  // 1.5초를 기다리지 않고 로그아웃해도 임시 저장이 남게. 서버가 맡지 못하면 false — 로그아웃하기 전에 묻는다
  useBeforeLogout(store);

  // 고쳤다가 되돌려 바뀐 것이 없어지면 서버에 남긴 사본도 지운다 — 안 그러면 ⑤ 최종 검토가 막힌다 (2026-12-14)
  const clean = !dirty && mine.left.length === 0;
  React.useEffect(() => {
    if (!clean) return;
    setAutosave({ kind: "idle" });
    setOther(null);
    flight.current = flight.current.catch(quiet).then(async () => {
      if (!own.current || isDirty(now.current.mine.state)) return;
      const mark = own.current;
      own.current = "";
      await deleteWorking(id, mark).catch(quiet);
      qc.setQueryData(keys.working(id), null);
      await reread();
    });
  }, [clean, id, qc, reread]);

  // 서버가 맡지 못한 글을 두고 화면이 내려가면 이 창의 기억에 둔다
  React.useEffect(
    () => () => {
      const { mine: m, unsafe: risky } = now.current;
      if ((risky || !isLoggedIn()) && m.base !== null) keepEdit(id, { mine: m, mark: own.current });
    },
    [id],
  );
  React.useEffect(() => {
    const back = takeEdit(id);
    if (!back) return;
    own.current = back.mark;
    now.current.mine = back.mine; // 다시 그려지기 전에 "바뀐 것이 없다" 고 보고 사본을 지우지 않게
    setMine(back.mine);
  }, [id]);
  React.useEffect(() => {
    if (!unsafe) return;
    const hold = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", hold);
    return () => window.removeEventListener("beforeunload", hold);
  }, [unsafe]);

  // 그림이 붙은 것처럼 글이 같은 새 버전이면 묻지 않고 옮긴다
  const newer = mine.base !== null && current !== null && current !== mine.base && version.data?.version === mine.base && latest.data?.version === current;
  const same = newer && sameTexts(sections, latest.data?.sections ?? []);
  React.useEffect(() => {
    if (same) setMine((m) => (m.base === null ? m : { ...m, base: current }));
  }, [same, current]);

  const setState = (state: EditState) => setMine((m) => settle({ ...m, state, base: m.base ?? current }));
  const clear = () => setMine(nothing());

  /** 최신 버전 위로 옮긴다 */
  const move = async () => {
    await store().catch(quiet); // 옮기기 전의 글 전체를 서버에 남긴다
    const to = await newest();
    const { mine: m, sections: from, revisions: rev } = now.current;
    setMine(settle({ ...moveEdits(m.state, from, to.sections, rev), base: to.version }));
  };
  /** 함께 고친 칸 하나를 고른다 */
  const choose = (key: string, useMine: boolean) =>
    setMine((m) => {
      const text = m.left.find((x) => x.key === key)?.mine ?? "";
      const state = useMine ? { ...m.state, sectionText: { ...m.state.sectionText, [key]: text } } : m.state;
      return settle({ ...m, state, left: m.left.filter((x) => x.key !== key) });
    });

  const commit = async (): Promise<{ version: number; more: boolean }> => {
    const { mine: m, sections: from, revisions: rev } = now.current;
    const post = (base: number) => saveVersion(id, toEditRequest(m.state, base, rev), own.current);
    try {
      const out: VersionOut = await post(m.base ?? 0).catch(async (e: unknown) => {
        if (!isApiError(e) || e.status !== 409) throw e;
        const to = await newest();
        if (to.version === m.base || !sameTexts(from, to.sections)) throw e;
        return post(to.version); // 그 사이 그림만 붙었다
      });
      own.current = "";
      // 다시 읽는 답이 늦어도 방금 저장한 버전 위에서 이어 쓴다 — 제 저장을 다른 창의 것으로 알리지 않는다
      qc.setQueryData(keys.version(id, out.version), out);
      qc.setQueryData<DraftOut>(keys.draft(id), (d) => d && { ...d, version: out.version });
      qc.setQueryData(keys.working(id), null); // 다른 창의 것이 남아 있으면 다시 읽을 때 보인다
      setOther(null);
      setAnswered(false);
      // 답을 기다리는 동안 더 쓴 글은 남긴다
      const typed = now.current.mine.state;
      const rest = typed === m.state ? nothing() : settle({ state: editsSince(m.state, typed, from, out.sections, rev), base: out.version, left: [] });
      Object.assign(now.current, { mine: rest, sections: out.sections }); // 줄 서 있는 임시 저장은 다시 그려지기 전에 돈다
      setMine(rest);
      return { version: out.version, more: rest.base !== null };
    } finally {
      void reread();
    }
  };
  /** 새 버전으로 저장한다(임시 저장과 한 줄로). 다른 창이 먼저 저장했으면 409 를 던진다 — 고친 글은 그대로다.
   *  more = 답을 기다리는 동안 더 쓴 글이 아직 저장 전이다 */
  const save = () => {
    const next = flight.current.catch(quiet).then(commit);
    flight.current = next;
    return next;
  };

  /** 서버에 남은 임시 저장을 그것을 쓰기 시작한 버전 위에 되살린다 */
  const loadWorking = async () => {
    const found = working.data;
    if (!found || current === null) return;
    const from = await read(found.working.base_version ?? current);
    own.current = found.mark;
    setMine(settle({ state: fromWorking(found.working, from.sections), base: from.version, left: [] }));
    setAnswered(true);
  };
  const dropWorking = async () => {
    setAnswered(true);
    await deleteWorking(id, working.data?.mark).catch(() => setAnswered(false)); // 그 사이 바뀐 글이면 다시 묻는다
    await reread();
  };
  /** 다른 창의 임시 저장을 보고도 이 창의 글로 바꾼다 */
  const replaceOther = () => {
    own.current = other?.mark;
    setOther(null);
    void store().catch(quiet);
  };

  return {
    draft, version, current, shown, sections, dirty, autosave, setState, clear, save, move, choose, loadWorking, dropWorking, replaceOther,
    state: mine.state,
    left: mine.left,
    newer: newer && !same,
    other: dirty ? other : null,
    offered: editable && clean && !answered && working.data ? working.data.working : null,
  };
}
