/** 보면서 고치는 편집 화면 — `/editor/:docRef` (ADR 0133). 문서를 열고, 비교·이전 버전·나가기 창을 다룬다. */
import "./editor.css";
import * as React from "react";
import { flushSync } from "react-dom";
import { Link, useLocation, useNavigate, useParams, useSearchParams } from "react-router";
import { useQueryClient } from "@tanstack/react-query";
import { useCrumbTitle } from "@/app/crumbTitle";
import { useDocKinds } from "@/app/useFeatures";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { SkeletonBlock } from "@/components/ui/skeleton";
import { useToast } from "@/components/ui/toast";
import { isApiError } from "@/api/client";
import { ProblemBanner } from "@/components/ProblemBanner";
import { useLoginDialog } from "@/features/auth/loginContext";
import { formatDate } from "@/lib/utils";
import { autosave, discard, loadPictures, openDoc, restoreVersion, saveVersion, type EditDoc, type Leftover, type Pictures } from "./api";
import { Compare } from "./Compare";
import { Desk } from "./desk";
import { EditorDoc, type DocActions } from "./EditorDoc";
import { drop, pending, sent, stow, useKept, type MineCell } from "./kept";
import { asClipboard, clock, leftoverCells, overlay, sameContent, textOf } from "./model";
import { type Place, placeOf } from "./places";
import { VersionsDialog } from "./VersionsDialog";

/** 떠나기 전에 마지막 저장을 기다리는 상한 */
const LEAVE_WAIT_MS = 4_000;
/** 같은 문서를 다시 열 때, 앞 화면이 떠나며 보낸 저장을 기다리는 상한 */
const REOPEN_WAIT_MS = 15_000;
/** 화면을 바꾸는 사이 내 자동 저장이 또 갔으면 다시 읽는 횟수 */
const SHOW_TRIES = 3;
/** 뒤늦게 닿은 저장을 이으려다 읽지 못했으면 다시 읽기까지 — 처음은 곧, 그 뒤로는 천천히 */
const REJOIN_RETRY_MS = [500, 3_000] as const;

interface Opened { doc: EditDoc; desk: Desk; pictures: Pictures; touched: readonly string[] }
/** 무엇을 최신 글과 견주는가. old = 서버에 글만 남은 이전 글 */
interface Comparing { latest: EditDoc; mine: readonly MineCell[]; old: boolean }
/** 최신 글 위에 얹을 칸. seen = 고를 때 본 글 — 그 뒤 그 칸이 또 바뀌었으면 얹지 않고 다시 견준다 */
interface Lay { mine: readonly MineCell[]; keys: ReadonlySet<string>; seen: EditDoc; old: boolean }
/** 되돌릴 수 없는 버리기 앞의 물음 */
interface Asking { title: string; text: string; yes: string; go: () => void }

/** `keys` 가운데 두 글 사이에 바뀐 칸이 있는가 */
function moved(from: EditDoc, to: EditDoc, keys: ReadonlySet<string>): boolean {
  const now = new Map(to.cells.map((c) => [c.key, c.blocks]));
  return from.cells.some((c) => keys.has(c.key) && !sameContent(c.blocks, now.get(c.key) ?? []));
}

/** 그 칸으로 내려가 커서를 둔다. 볼 수만 있는 칸이면 칸에 초점을 둔다 */
function reach(desk: Desk, place: Place): void {
  const box = document.querySelector<HTMLElement>(`[data-cell="${CSS.escape(place.key)}"]`);
  if (!box) return;
  if (!desk.goTo(place)) box.focus({ preventScroll: true });
  const at = window.getSelection()?.focusNode;
  const line = at && box.contains(at) ? (at instanceof Element ? at : at.parentElement) : null;
  (line?.closest("p") ?? box).scrollIntoView?.({ block: "center" });
}

export default function EditorScreen() {
  const { docRef = "" } = useParams();
  return <Opening key={docRef} docRef={docRef} />;
}

function Opening({ docRef }: { docRef: string }) {
  const navigate = useNavigate();
  const qc = useQueryClient();
  const login = useLoginDialog();
  const { toast } = useToast();
  const { open: addressOf } = useDocKinds();
  const { state: here } = useLocation() as { state: { from?: string } | null };
  const cameFrom = here?.from;
  const [params, setParams] = useSearchParams();
  const at = params.get("at");
  /** 찾아온 자리가 이 문서에 없다 */
  const [lost, setLost] = React.useState(false);
  const [opened, setOpened] = React.useState<Opened | null>(null);
  const [error, setError] = React.useState<unknown>(null);
  /** 저장된 글과 갈라진 내 글 — 고르거나 버릴 때까지 */
  const kept = useKept(docRef);
  const [comparing, setComparing] = React.useState<Comparing | null>(null);
  const [asking, setAsking] = React.useState<Asking | null>(null);
  const [versions, setVersions] = React.useState(false);
  const [leaving, setLeaving] = React.useState<string | null>(null);
  const [leftover, setLeftover] = React.useState<Leftover[]>([]);
  const [busy, setBusy] = React.useState(false);
  const desk = React.useRef<Desk | null>(null);

  /** 화면의 글을 바꾸는 **유일한 길**. `lay` 는 최신 글 위에 얹을 칸. 바꾸기 직전에 지금 화면의 저장 안 된 글을 보관함에 넣는다.
   *  기다림 없이 한 번에 그린다(flushSync) — 그리는 사이에 친 글쇠가 사라진 칸으로 가지 않게 */
  const draw = React.useCallback((latest: EditDoc, pictures: Pictures, lay?: Lay) => {
    const old = desk.current;
    if (lay && moved(lay.seen, latest, lay.keys)) {
      old?.pause(false);
      toast("그 사이 고른 칸의 저장된 글이 또 바뀌었습니다. 다시 비교해 주십시오.", "info");
      setComparing({ latest, mine: lay.mine, old: lay.old });
      return;
    }
    const spot = old?.spot() ?? null;
    if (old && !old.retired) {
      stow(old);
      old.retired = true;
    }
    const { doc, changed } = lay ? overlay(latest, lay.mine, lay.keys) : { doc: latest, changed: [] };
    const next = new Desk(doc, { autosave: (body, opts) => autosave(doc.ref, body, opts), version: (body) => saveVersion(doc.ref, body) }, undefined, spot);
    desk.current = next;
    flushSync(() => {
      setLeftover(doc.leftover);
      setOpened({ doc, desk: next, pictures, touched: changed });
    });
  }, [toast]);
  /** 사람이 고른 일(열기·최신 글·얹기·되돌리기) — 기다릴 것을 다 기다린 뒤 그린다. 최신 글은 여기서 읽는다: 읽는 사이 이 화면의
   *  자동 저장이 또 갔으면 읽은 글이 이미 옛것이라, 그대로 열면 자기 저장과 부딪힌다 */
  const show = React.useCallback(async (read: () => Promise<EditDoc>, lay?: Lay) => {
    const now = desk.current;
    const live = () => now !== null && !now.retired && !now.session.halted;
    let latest: EditDoc;
    let pictures: Pictures;
    try {
      for (let i = 1; ; i++) {
        await now?.finishTyping();
        if (i === SHOW_TRIES) now?.pause(true); // 쉬지 않고 치고 있다 — 마지막 한 번은 글을 멈추고 읽는다
        if (now && live()) await now.session.flush();
        latest = await read();
        pictures = await loadPictures(latest);
        await now?.finishTyping();
        if (i >= SHOW_TRIES || !now || !live() || !now.session.ahead(latest)) break;
      }
    } catch (e) {
      now?.pause(false);
      throw e;
    }
    draw(latest, pictures, lay);
  }, [draw]);
  const [slow, setSlow] = React.useState(false);
  const load = React.useCallback(async () => {
    setError(null);
    try {
      setSlow(pending(docRef) !== undefined);
      await sent(docRef, REOPEN_WAIT_MS);
      await show(() => openDoc(docRef, { first: !desk.current }));
    } catch (e) {
      setError(e);
    }
  }, [docRef, show]);
  /** 기다리다 먼저 연 뒤에 앞 화면의 저장이 닿았다 — 내 저장이지 남의 것이 아니다. 그 글 위에 여기서 고친 칸을 얹어 잇는다.
   *  **사람이 시킨 일이 아니므로 하던 입력을 끊지 않는다**: 한글을 조합하는 동안에는 몇 분이 걸려도 그대로 두고, 조합이 저절로 끝난
   *  뒤에만 그린다. 그동안의 자동 저장은 서버의 새 번호로 이어 간다 */
  const rejoin = React.useCallback(async (wanted: () => boolean) => {
    const now = desk.current;
    if (!now) return;
    const { session } = now;
    const gone = () => !wanted() || desk.current !== now || now.retired;
    let behind = false;
    for (let failed = 0; ; ) {
      try {
        if (!behind) {
          await session.turn();
          const server = await openDoc(docRef);
          if (gone() || (server.version <= session.version && server.rev <= session.rev)) return;
          now.follow(server);
          behind = true;
        }
        await now.quiet();
        await session.turn();
        if (gone()) return;
        const latest = await openDoc(docRef);
        const pictures = await loadPictures(latest);
        await now.quiet();
        if (gone()) return;
        if (!session.halted && session.ahead(latest)) continue;
        const mine = now.moving();
        if (!session.latest(latest) && moved(now.known(), latest, session.mine)) {
          session.clash();
          return setComparing({ latest, mine, old: false });
        }
        return draw(latest, pictures, { mine, keys: new Set(session.mine), seen: latest, old: false });
      } catch (e) {
        if (gone() || (isApiError(e) && e.status === 404)) return;
        await new Promise((r) => setTimeout(r, REJOIN_RETRY_MS[failed++ ? 1 : 0]));
      }
    }
  }, [docRef, draw]);
  React.useEffect(() => {
    let here = true;
    void load().then(() => pending(docRef)?.then(() => (here ? rejoin(() => here) : undefined)).catch(() => undefined));
    return () => {
      here = false;
    };
  }, [docRef, load, rejoin]);

  // 자리로 바로 가기 — 문서를 그린 뒤 그 칸에 커서를 두고 주소에서 지운다(새로 고침·뒤로 가기로 다시 뛰지 않게)
  React.useEffect(() => {
    if (at === null || !opened) return;
    const place = placeOf(opened.doc, at);
    setLost(place === null);
    if (place) reach(opened.desk, place);
    setParams((now) => (now.delete("at"), now), { replace: true, state: here });
  }, [at, here, opened, setParams]);

  const doc = opened?.doc ?? null;
  useCrumbTitle(doc?.title);

  /** 같은 문서를 보던 기존 화면이 새 글을 읽게 */
  const refresh = React.useCallback(() => {
    void qc.invalidateQueries({ predicate: (q) => q.queryKey.includes(docRef) || q.queryKey[0] === "projects" || q.queryKey[0] === "runs" });
  }, [docRef, qc]);

  const copy = async (text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      toast("내 글을 복사했습니다.", "success");
    } catch {
      toast("복사하지 못했습니다. 비교 화면에서 글을 골라 복사하십시오.", "error");
    }
  };
  const titled = (cells: readonly MineCell[]) => asClipboard(cells.map((c) => ({ title: doc?.cells.find((x) => x.key === c.key)?.title ?? "", text: textOf(c.blocks) })));
  /** 그 자리에서 다시 로그인 — 멈춰 있던 저장을 잇고, 하려던 일을 한다 */
  const relogin = (then?: () => void) =>
    login?.open(
      () => {
        if (desk.current?.session.status.kind === "login") void desk.current.session.resume();
        then?.();
      },
      { again: true },
    );
  /** 하지 못한 까닭 — 로그인이 풀렸으면 그 자리에서 다시 로그인하고 이어서 한다 */
  const failed = (e: unknown, retry: () => void) => {
    if (isApiError(e) && e.status === 401) relogin(retry);
    else toast(e instanceof Error && e.message ? e.message : "하지 못했습니다. 잠시 뒤 다시 해 보십시오.", "error");
  };
  const compare = async (mine: readonly MineCell[], old = false): Promise<void> => {
    const now = desk.current;
    try {
      // 지금 화면에 더 쓴 글을 되도록 먼저 서버에 — 닿지 않은 글은 얹을 때 보관함으로 간다
      await now?.finishTyping();
      if (now && !now.session.halted) await now.session.flush();
      setComparing({ latest: await openDoc(docRef), mine, old });
    } catch (e) {
      failed(e, () => void compare(mine, old));
    }
  };
  const latest = async (): Promise<void> => {
    try {
      await show(() => openDoc(docRef));
    } catch (e) {
      failed(e, () => void latest());
    }
  };
  const apply = async (from: Comparing, keys: ReadonlySet<string>): Promise<void> => {
    setComparing(null);
    try {
      await show(() => openDoc(docRef), { mine: from.mine, keys, seen: from.latest, old: from.old });
    } catch (e) {
      setComparing(from);
      failed(e, () => void apply(from, keys));
    }
  };

  const actions: DocActions = {
    onWritten: refresh,
    onSaved: (version, created) => {
      toast(created ? `v${version}(으)로 저장했습니다.` : "바뀐 글이 없어 새 버전을 만들지 않았습니다.", "success");
    },
    onCompare: (cells) => void compare(cells),
    onLatest: () => void latest(),
    onCopy: (cells) => void copy(titled(cells)),
    onVersions: () => setVersions(true),
    onLogin: () => relogin(),
    onLeave: (to, retry) => {
      const tooLong = new Promise<boolean>((done) => setTimeout(() => done(false), LEAVE_WAIT_MS));
      void Promise.race([retry(), tooLong]).then((ok) => (ok ? navigate(to) : setLeaving(to)));
    },
  };

  /** 문서를 통째로 바꾸는 일 — 하는 동안 글을 못 치게 하고, 끝나면 새로 연다 */
  const swap = async (work: (d: Desk) => Promise<unknown>, done: string) => {
    const now = desk.current;
    if (!now) return;
    setBusy(true);
    try {
      await now.finishTyping();
      now.pause(true);
      await work(now);
      await load();
      refresh();
      toast(done, "success");
    } catch (e) {
      now.pause(false);
      failed(e, () => void now.session.resume());
    } finally {
      setVersions(false);
      setBusy(false);
    }
  };
  const restore = (version: number) =>
    swap(async ({ session }) => {
      if (session.unversioned && !(await session.save()).ok) {
        const { status } = session;
        const why = "detail" in status && status.detail ? ` ${status.detail}` : "";
        throw new Error(`지금 고치던 글을 먼저 저장하지 못해 되돌리지 않았습니다.${why}`);
      }
      await session.exclusive((at) => restoreVersion(docRef, version, at));
    }, `v${version}의 내용으로 새 버전을 만들었습니다.`);
  const discardMine = () =>
    swap(async (now) => {
      // 버릴 글을 먼저 보내지 않는다 — 서버가 받지 않은 칸도 버릴 수 있어야 한다
      await now.session.exclusive((at) => discard(docRef, at));
      now.session.stop();
      now.retired = true; // 사람이 버리겠다고 골랐다 — 보관하지 않는다
    }, "저장하지 않은 고침을 버렸습니다.");
  const dropLeftover = async (left: Leftover): Promise<void> => {
    try {
      await desk.current?.session.exclusive((at) => discard(docRef, at, left.id));
      setLeftover((all) => all.filter((x) => x.id !== left.id));
    } catch (e) {
      failed(e, () => void dropLeftover(left));
    }
  };

  if (error) return <ProblemBanner error={error} onRetry={() => (isApiError(error) && error.status === 401 && desk.current ? relogin(() => void load()) : void load())} />;
  if (!opened || !doc) {
    return (
      <div className="space-y-3">
        {slow && <p role="status" className="text-sm text-muted-foreground">앞서 쓰던 글을 저장하고 있습니다. 끝나면 이어서 엽니다.</p>}
        <SkeletonBlock lines={10} />
      </div>
    );
  }
  const home = doc.kind === "proposal" ? `/runs/${encodeURIComponent(doc.ref)}/edit` : (addressOf({ doc_id: doc.ref, kind: doc.kind }) ?? cameFrom); // 자기 화면이 없는 문서(보고서)는 온 곳으로
  return (
    <div className="mx-auto max-w-4xl space-y-4">
      <header className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="text-sm text-muted-foreground">{doc.kind_label}</p>
          <h1 className="break-words text-xl font-bold">{doc.title}</h1>
        </div>
        {home && (
          <Link to={home} className="text-sm font-semibold text-primary-soft-foreground underline underline-offset-4">
            기존 화면으로
          </Link>
        )}
      </header>
      {lost && (
        <Alert variant="info" role="status">
          <span>찾는 자리가 없어졌습니다. 맨 위에서 열었습니다.</span>
        </Alert>
      )}
      {!doc.editable && (
        <Alert variant="warning">
          <span>{doc.reason || "지금은 고칠 수 없습니다."}</span>
        </Alert>
      )}
      {[...new Set(doc.notices.map((n) => n.message))].filter(Boolean).map((message) => (
        <Alert key={message} variant="info">
          <span>{message}</span>
        </Alert>
      ))}
      {kept.length > 0 && (
        <Alert variant="warning" data-testid="editor-mine">
          <div className="min-w-0 flex-1 space-y-2">
            <AlertTitle>저장된 글과 다른 내 글을 보관하고 있습니다</AlertTitle>
            <AlertDescription>이 창을 닫으면 사라집니다. 비교해서 얹거나 복사해 두십시오.</AlertDescription>
            <ul className="space-y-2">
              {kept.map((k) => (
                <li key={k.id} className="space-y-2 rounded-md border bg-card p-3">
                  <p className="text-sm">
                    <span className="font-semibold">{clock(k.at)}</span> · {k.cells.map((c) => doc.cells.find((x) => x.key === c.key)?.title ?? "").filter(Boolean).join(", ")}
                  </p>
                  <div className="flex flex-wrap gap-2">
                    <Button size="sm" onClick={() => void compare(k.cells)}>비교하고 고르기</Button>
                    <Button size="sm" variant="outline" onClick={() => void copy(titled(k.cells))}>내 글 복사</Button>
                    <Button
                      size="sm"
                      variant="ghost"
                      onClick={() => setAsking({ title: "보관한 내 글을 버릴까요?", text: "이 글은 여기에만 있습니다. 버리면 되돌릴 수 없습니다.", yes: "버리기", go: () => drop(docRef, k.id) })}
                    >
                      내 글 버리기
                    </Button>
                  </div>
                </li>
              ))}
            </ul>
          </div>
        </Alert>
      )}
      {leftover.length > 0 && (
        <Alert variant="info" data-testid="editor-leftover">
          <div className="min-w-0 flex-1 space-y-2">
            <AlertTitle>저장하지 않은 이전 글이 있습니다</AlertTitle>
            <AlertDescription>그 뒤 문서가 바뀌어 따로 두었습니다. 지울 때까지 남아 있습니다.</AlertDescription>
            <ul className="space-y-2">
              {leftover.map((left) => {
                const when = `v${left.base_version}을 고치던 글 (${formatDate(left.saved_at)})`;
                const cells = leftoverCells(left, doc, opened.desk.newId).map((c) => ({ ...c, own: true }));
                return (
                  <li key={left.id} className="space-y-2 rounded-md border bg-card p-3">
                    <details>
                      <summary className="cursor-pointer font-semibold">{when}</summary>
                      <div className="mt-2 max-h-72 space-y-3 overflow-y-auto" tabIndex={0} role="group" aria-label={when}>
                        {left.cells.map((c) => (
                          <div key={c.key}>
                            <p className="font-semibold">{c.title}</p>
                            <p className="whitespace-pre-wrap break-words">{c.text}</p>
                          </div>
                        ))}
                      </div>
                    </details>
                    <div className="flex flex-wrap gap-2">
                      {doc.editable && cells.length > 0 && (
                        <Button size="sm" variant="outline" onClick={() => void compare(cells, true)}>
                          비교하고 가져오기
                        </Button>
                      )}
                      <Button size="sm" variant="outline" onClick={() => void copy(asClipboard(left.cells))}>복사</Button>
                      <Button size="sm" variant="ghost" onClick={() => setAsking({ title: "이전 글을 지울까요?", text: `${when}입니다. 지우면 되돌릴 수 없습니다.`, yes: "지우기", go: () => void dropLeftover(left) })}>
                        지우기
                      </Button>
                    </div>
                  </li>
                );
              })}
            </ul>
          </div>
        </Alert>
      )}
      <EditorDoc key={opened.desk.screen} doc={doc} desk={opened.desk} pictures={opened.pictures} touched={opened.touched} actions={actions} />

      {comparing && (
        <Compare
          latest={comparing.latest}
          mine={comparing.mine}
          old={comparing.old}
          onClose={() => setComparing(null)}
          onCopy={(text) => void copy(text)}
          onApply={(keys) => void apply(comparing, keys)}
        />
      )}
      {versions && (
        <VersionsDialog
          doc={doc}
          current={opened.desk.session.version}
          unsaved={opened.desk.session.unversioned}
          busy={busy}
          onClose={() => setVersions(false)}
          onLogin={relogin}
          onDiscard={() => setAsking({ title: "저장하지 않은 고침을 버릴까요?", text: "마지막 버전 뒤로 고친 글이 모두 사라집니다. 되돌릴 수 없습니다.", yes: "버리기", go: () => void discardMine() })}
          onRestore={(v) => void restore(v)}
        />
      )}
      {asking && (
        <Dialog
          open
          onClose={() => setAsking(null)}
          title={asking.title}
          footer={
            <>
              <Button variant="outline" onClick={() => setAsking(null)}>그대로 두기</Button>
              <Button
                variant="destructive"
                onClick={() => {
                  asking.go();
                  setAsking(null);
                }}
              >
                {asking.yes}
              </Button>
            </>
          }
        >
          <p className="text-sm">{asking.text}</p>
        </Dialog>
      )}
      {leaving && (
        <Dialog
          open
          onClose={() => setLeaving(null)}
          title="저장하지 못한 글이 있습니다"
          description="지금 나가면 마지막으로 고친 글이 서버에 남지 않습니다."
          footer={
            <>
              <Button variant="outline" onClick={() => navigate(leaving)}>
                그래도 나가기
              </Button>
              <Button onClick={() => setLeaving(null)}>머물기</Button>
            </>
          }
        >
          <p className="text-sm">이 창을 닫지 않는 동안은 글을 보관합니다. 이 문서를 다시 열면 비교해서 얹을 수 있습니다.</p>
        </Dialog>
      )}
    </div>
  );
}
