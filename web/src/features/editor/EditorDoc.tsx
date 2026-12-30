/** 연 문서 한 벌 — 칸을 서식 순서대로 그리고, 저장·실행 취소·나가기를 잇는다. 문서를 새로 열면(최신 열기·되돌리기)
 *  `key` 가 바뀌어 통째로 새로 만들어진다. 그 밖에는 편집기의 글을 다시 넣지 않는다. */
import * as React from "react";
import { useBeforeLogout } from "@/auth/beforeLogout";
import { useQuery } from "@tanstack/react-query";
import { Lock } from "lucide-react";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { openDoc, type Cell, type EditDoc, type Pictures } from "./api";
import { ChoiceCell } from "./ChoiceCell";
import type { Desk } from "./desk";
import { drop, sending, shown, stow, type MineCell } from "./kept";
import { conflictTitle, grouped, madeByApp } from "./model";
import RewritePanel from "./RewritePanel";
import { rewriteOptions, rewriteOptionsKey } from "./rewriteApi";
import { StaticBlocks } from "./StaticBlocks";
import { TableCell } from "./TableCell";
import { TextCell } from "./TextCell";
import { Toolbar } from "./Toolbar";

export interface DocActions {
  /** 새 버전이 생겼거나 자동 저장이 됐다 — 다른 화면의 캐시를 새로 읽게 */
  onWritten: () => void;
  onSaved: (version: number, created: boolean) => void;
  /** 충돌 — 내 글을 들고 비교 화면으로 / 최신만 열기 */
  onCompare: (mine: MineCell[]) => void;
  onLatest: () => void;
  onCopy: (mine: MineCell[]) => void;
  onVersions: () => void;
  /** 다시 로그인하고 저장을 잇는다 */
  onLogin: () => void;
  onLeave: (go: string, retry: () => Promise<boolean>) => void;
}

/** 화면을 떠나는 링크인가 — 새 창·내려받기·다른 사이트는 아니다 */
function leavingTo(event: MouseEvent): string | null {
  if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return null;
  const a = event.target instanceof Element ? event.target.closest("a") : null;
  if (!a || !a.href || a.target === "_blank" || a.hasAttribute("download")) return null;
  const url = new URL(a.href);
  if (url.origin !== location.origin || (url.pathname === location.pathname && url.search === location.search)) return null;
  return url.pathname + url.search + url.hash;
}

export function EditorDoc({ doc, desk, pictures, touched, actions }: { doc: EditDoc; desk: Desk; pictures: Pictures; touched: readonly string[]; actions: DocActions }) {
  React.useSyncExternalStore(desk.subscribe, desk.snapshot);
  const root = React.useRef<HTMLDivElement>(null);
  const act = React.useRef(actions);
  React.useLayoutEffect(() => {
    act.current = actions;
  });
  const [busy, setBusy] = React.useState(false);
  const { session } = desk;
  const { status } = session;
  const [rewriting, setRewriting] = React.useState(false);
  const ai = useQuery({ queryKey: rewriteOptionsKey, queryFn: rewriteOptions, staleTime: Infinity, retry: false, enabled: doc.editable && doc.ai });

  React.useEffect(() => {
    desk.setAside(rewriting);
    return () => desk.setAside(false);
  }, [desk, rewriting]);

  const save = React.useCallback(async () => {
    if (!session.unversioned || session.halted || desk.shut) return;
    setBusy(true);
    try {
      await desk.finishTyping();
      const out = await session.save();
      if (out.ok) act.current.onSaved(out.version, out.created);
    } finally {
      setBusy(false);
    }
  }, [desk, session]);

  // 얹은 칸은 처음부터 "고친 칸". 이 화면이 그 글을 들고 난 다음에야 보관함에서 뺀다 — 열다가 그만두면 보관함에 그대로 있다
  React.useLayoutEffect(() => {
    for (const key of touched) desk.changed(key);
    shown(doc);
  }, [desk, doc, touched]);
  /** 새 버전에서 앱이 다시 만든 것 — 볼 수만 있는 칸의 글과 문단 뒤의 출처 번호. 고칠 수 있는 칸의 글은 다시 넣지 않는다 */
  const [fixed, setFixed] = React.useState<ReadonlyMap<string, Cell>>(new Map());
  React.useEffect(() => {
    let here = true;
    const refresh = async (version: number) => {
      const now = await openDoc(doc.ref, { version }).catch(() => null);
      if (!here || !now || version !== session.version) return; // 못 읽으면 전의 것을 그대로 — 다시 열면 보인다
      setFixed(new Map(now.cells.filter((c) => c.state !== "editable").map((c) => [c.key, c])));
      desk.remark(now);
    };
    let last = doc.version;
    desk.onSaved = (out, asVersion) => {
      act.current.onWritten();
      if (asVersion && out.version !== last && madeByApp(doc)) void refresh(out.version);
      last = out.version;
      if (out.rebased) desk.say("그 사이 그림이나 사진이 바뀌었습니다. 글은 그대로이고, 바뀐 그림은 문서를 다시 열면 보입니다.");
    };
    return () => {
      here = false;
    };
  }, [desk, doc, session]);

  // 화면을 떠날 때 — 레이아웃 효과라 칸(편집기)이 사라지기 전에 글을 읽는다
  React.useLayoutEffect(() => {
    session.start();
    return () => {
      session.stop();
      if (desk.retired) return;
      const kept = stow(desk);
      if (!kept) return;
      sending(
        doc.ref,
        session.leave().then((ok) => {
          if (ok && !session.halted) drop(doc.ref, kept);
          act.current.onWritten();
        }),
      );
    };
  }, [desk, doc.ref, session]);

  useBeforeLogout(async () => {
    await desk.finishTyping();
    return session.flush();
  });

  React.useEffect(() => {
    const warn = (e: BeforeUnloadEvent) => {
      if (!session.unsent) return;
      void session.flush();
      e.preventDefault();
    };
    const hide = () => void session.leave(true);
    const away = () => document.visibilityState === "hidden" && session.unsent && !session.halted && void session.flush();
    const online = () => session.status.kind === "offline" && void session.resume();
    const click = (e: MouseEvent) => {
      const to = leavingTo(e);
      if (!to || !session.unsent) return;
      e.preventDefault();
      e.stopPropagation();
      act.current.onLeave(to, async () => {
        await desk.finishTyping();
        return session.flush();
      });
    };
    window.addEventListener("beforeunload", warn);
    window.addEventListener("pagehide", hide);
    document.addEventListener("visibilitychange", away);
    window.addEventListener("online", online);
    document.addEventListener("click", click, true);
    return () => {
      window.removeEventListener("beforeunload", warn);
      window.removeEventListener("pagehide", hide);
      document.removeEventListener("visibilitychange", away);
      window.removeEventListener("online", online);
      document.removeEventListener("click", click, true);
    };
  }, [desk, session]);

  // 한글 조합과 단축키 — 편집기보다 먼저 본다(capture)
  React.useEffect(() => {
    const el = root.current!;
    const aside = (e: Event) => e.target instanceof Element && !!e.target.closest("[data-aside]"); // AI 고치기의 입력 칸
    const start = (e: Event) => !aside(e) && desk.setComposing(true);
    const end = (e: Event) => !aside(e) && desk.setComposing(false);
    const keys = (e: KeyboardEvent) => {
      const apple = /Mac|iPhone|iPad/.test(navigator.userAgent);
      if (!(apple ? e.metaKey : e.ctrlKey) || e.altKey) return;
      // 다른 창이나 위쪽 검색 칸에서 누른 것은 그쪽의 것이다
      const at = e.target instanceof HTMLElement ? e.target : document.body;
      if ((!el.contains(at) || at.closest("[data-aside]")) && (at.isContentEditable || at.matches("input, textarea, select") || document.querySelector('dialog[open], [role="dialog"]'))) return;
      const act_ =
        e.code === "KeyZ" ? () => (e.shiftKey ? desk.redo() : desk.undo()) : e.code === "KeyY" && !e.shiftKey ? () => desk.redo() : e.code === "KeyS" && !e.shiftKey ? () => void save() : null;
      if (!act_) return;
      e.preventDefault();
      e.stopPropagation();
      act_();
    };
    el.addEventListener("compositionstart", start, true);
    el.addEventListener("compositionend", end, true);
    el.addEventListener("focusout", end, true);
    window.addEventListener("keydown", keys, true);
    return () => {
      el.removeEventListener("compositionstart", start, true);
      el.removeEventListener("compositionend", end, true);
      el.removeEventListener("focusout", end, true);
      window.removeEventListener("keydown", keys, true);
    };
  }, [desk, save]);

  const spoken = ["dirty", "saving", "auto", "clean"].includes(status.kind) ? "" : "저장하지 못한 글이 있습니다.";
  return (
    <div ref={root} className="space-y-4" data-testid="editor-doc">
      <div className="sticky top-16 z-20 space-y-2">
        <Toolbar desk={desk} busy={busy} readOnly={!doc.editable} rewriting={rewriting} onRewrite={ai.data?.actions.length ? () => setRewriting(!rewriting) : undefined} onSave={() => void save()} onVersions={actions.onVersions} />
        <p role="status" className="sr-only">{spoken}</p>
        {status.kind === "conflict" && (
          <Alert variant="warning" role="alert" data-testid="editor-conflict">
            <div className="space-y-2">
              <AlertTitle>{conflictTitle(status.conflict)}</AlertTitle>
              <AlertDescription>
                내 글은 이 화면에 그대로 있고 아무것도 덮어쓰지 않았습니다.
                {status.conflict?.cells.length ? ` 바뀐 칸: ${status.conflict.cells.map((c) => c.title).join(", ")}` : ""}
              </AlertDescription>
              <div className="flex flex-wrap gap-2">
                <Button size="sm" onClick={() => actions.onCompare(desk.mine())}>비교하고 고르기</Button>
                <Button size="sm" variant="outline" onClick={() => actions.onCopy(desk.mine())}>내 글 복사</Button>
                <Button size="sm" variant="outline" onClick={() => actions.onLatest()}>최신 글 열기</Button>
              </div>
            </div>
          </Alert>
        )}
        {status.kind === "offline" && (
          <Alert variant="warning">
            <div className="flex flex-1 flex-wrap items-center justify-between gap-2">
              <span>{status.detail || "서버에 닿지 않아 저장하지 못했습니다."} 이어서 써도 됩니다 — 연결되면 저장합니다. 이 창을 닫지 마십시오.</span>
              <Button size="sm" variant="outline" onClick={() => void session.resume()}>지금 다시 시도</Button>
            </div>
          </Alert>
        )}
        {status.kind === "login" && (
          <Alert variant="warning" role="alert">
            <div className="flex flex-1 flex-wrap items-center justify-between gap-2">
              <span>로그인이 풀렸습니다. 쓰던 글은 이 화면에 그대로 있습니다 — 다시 로그인하면 이어서 저장합니다.</span>
              <Button size="sm" onClick={actions.onLogin}>다시 로그인</Button>
            </div>
          </Alert>
        )}
        {(status.kind === "locked" || status.kind === "gone") && (
          <Alert variant="warning" role="alert">
            <div className="flex flex-1 flex-wrap items-center justify-between gap-2">
              <span>{status.detail || "지금은 고칠 수 없습니다."} 쓰던 글은 이 화면에 그대로 있습니다.</span>
              <span className="flex gap-2">
                <Button size="sm" variant="outline" onClick={() => actions.onCopy(desk.mine())}>내 글 복사</Button>
                {status.kind === "locked" && <Button size="sm" onClick={() => void session.resume()}>다시 시도</Button>}
              </span>
            </div>
          </Alert>
        )}
        {status.kind === "rejected" && (
          <Alert variant="destructive" role="alert">
            <span>{status.detail || "저장하지 못했습니다."} 고치면 다시 저장합니다.</span>
          </Alert>
        )}
        {rewriting && (
          <div data-aside className="relative max-h-[55vh] overflow-y-auto overscroll-contain rounded-xl shadow-card">
            <RewritePanel
              docRef={doc.ref}
              version={session.version}
              rev={session.rev}
              passage={desk.rewritable ? desk.passage() : null}
              settle={() => desk.picked()}
              currentId={(id) => desk.ids.current(id)}
              onApply={(key, changes) => desk.replace(key, changes)}
              onClose={() => setRewriting(false)}
            />
          </div>
        )}
        {desk.messages.length > 0 && (
          <Alert variant="info" data-testid="editor-messages">
            <div className="flex flex-1 items-start justify-between gap-2">
              <ul className="space-y-1">
                {desk.messages.map((m) => (
                  <li key={m} className="break-words">{m}</li>
                ))}
              </ul>
              <Button size="sm" variant="ghost" onClick={() => desk.hush()}>안내 닫기</Button>
            </div>
          </Alert>
        )}
      </div>

      <article aria-label={doc.title} className="space-y-8 rounded-lg border bg-card px-3 py-6 shadow-card sm:px-10 sm:py-10">
        {grouped(doc.cells).map(({ group, cells }, i) => (
          <section key={`${group}/${i}`} className="space-y-5" aria-label={group || undefined}>
            {group && <h2 className="border-b pb-1 text-lg font-bold">{group}</h2>}
            {cells.map((cell) => (
              <CellBox key={cell.key} cell={(cell.state !== "editable" && fixed.get(cell.key)) || cell} open={doc.editable} desk={desk} pictures={pictures} />
            ))}
          </section>
        ))}
      </article>
    </div>
  );
}

const CellBox = React.memo(function CellBox({ cell, open, desk, pictures }: { cell: Cell; /** 문서 전체를 고칠 수 있는가 */ open: boolean; desk: Desk; pictures: Pictures }) {
  const id = React.useId();
  const [labelledBy, describedBy] = [`${id}-t`, `${id}-d`];
  const table = cell.blocks.find((b) => b.kind === "table");
  const choice = cell.blocks.find((b) => b.kind === "choice");
  const own = cell.state === "editable";
  const body =
    !own || !open ? (
      <StaticBlocks cell={cell} pictures={pictures} />
    ) : cell.shape === "table" && table ? (
      <TableCell cell={cell} block={table} desk={desk} describedBy={describedBy} />
    ) : cell.shape === "choice" && choice ? (
      <ChoiceCell cell={cell} block={choice} desk={desk} labelledBy={labelledBy} describedBy={describedBy} />
    ) : (
      <TextCell cell={cell} desk={desk} pictures={pictures} labelledBy={labelledBy} describedBy={describedBy} />
    );
  return (
    <div data-cell={cell.key} data-state={cell.state} tabIndex={-1} className={own ? "space-y-1" : "space-y-1 rounded-md bg-muted p-3"}>
      <h3 id={labelledBy} className="flex flex-wrap items-center gap-2 font-semibold">
        {cell.title}
        {cell.required && own && <span className="text-xs font-normal text-muted-foreground">(필수)</span>}
        {!own && <Lock className="size-4 text-muted-foreground" aria-hidden="true" />}
      </h3>
      {!own ? (
        <p id={describedBy} className="text-xs text-muted-foreground">{cell.reason || "이 칸은 볼 수만 있습니다."}</p>
      ) : (
        <span id={describedBy} className="sr-only">{hintFor(cell)}</span>
      )}
      {body}
    </div>
  );
});

function hintFor(cell: Cell): string {
  if (cell.shape === "table") return "표의 칸마다 글을 씁니다. 굵은 글씨는 없습니다.";
  if (cell.shape === "choice") return "고르는 칸입니다.";
  return [cell.shape === "line" ? "한 줄 칸입니다." : "문단마다 Enter 로 나눕니다.", cell.allow.bold ? "굵은 글씨를 쓸 수 있습니다." : "굵은 글씨는 없습니다."].join(" ");
}
