/** 보면서 고치는 편집 화면 — `/editor/:docRef` (ADR 0133). 문서를 열고, 비교·이전 버전·나가기 창을 다룬다. */
import "./editor.css";
import * as React from "react";
import { Link, useNavigate, useParams } from "react-router";
import { useQueryClient } from "@tanstack/react-query";
import { useCrumbTitle } from "@/app/crumbTitle";
import { useDocKinds } from "@/app/useFeatures";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { SkeletonBlock } from "@/components/ui/skeleton";
import { useToast } from "@/components/ui/toast";
import { ProblemBanner } from "@/components/ProblemBanner";
import { useLoginDialog } from "@/features/auth/loginContext";
import { formatDate } from "@/lib/utils";
import { autosave, discard, loadPictures, openDoc, restoreVersion, saveVersion, type CellPatch, type EditDoc, type Leftover, type Pictures } from "./api";
import { Compare } from "./Compare";
import { Desk } from "./desk";
import { EditorDoc, type DocActions } from "./EditorDoc";
import { keepMine, keptOf } from "./kept";
import { asClipboard, leftoverCells, overlay, textOf } from "./model";
import { VersionsDialog } from "./VersionsDialog";

/** 떠나기 전에 마지막 저장을 기다리는 상한 */
const LEAVE_WAIT_MS = 4_000;

interface Opened { doc: EditDoc; desk: Desk; pictures: Pictures; touched: readonly string[]; epoch: number }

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
  const [opened, setOpened] = React.useState<Opened | null>(null);
  const [error, setError] = React.useState<unknown>(null);
  /** 저장된 글과 갈라진 내 글 — 고르거나 버릴 때까지 들고 있다 */
  const [mine, setMine] = React.useState<CellPatch[] | null>(() => keptOf(docRef));
  const [comparing, setComparing] = React.useState<{ latest: EditDoc; mine: CellPatch[]; held: boolean } | null>(null);
  const [versions, setVersions] = React.useState(false);
  const [leaving, setLeaving] = React.useState<string | null>(null);
  const [leftover, setLeftover] = React.useState<Leftover[]>([]);
  const [busy, setBusy] = React.useState(false);
  const epoch = React.useRef(0);
  const desk = React.useRef<Desk | null>(null);

  const show = React.useCallback(async (doc: EditDoc, touched: readonly string[] = []) => {
    const pictures = await loadPictures(doc);
    if (desk.current) desk.current.retired = true;
    desk.current = new Desk(doc, { autosave: (body, opts) => autosave(doc.ref, body, opts), version: (body) => saveVersion(doc.ref, body) });
    setLeftover(doc.leftover);
    setOpened({ doc, desk: desk.current, pictures, touched, epoch: ++epoch.current });
  }, []);
  const load = React.useCallback(async () => {
    setError(null);
    try {
      await show(await openDoc(docRef));
    } catch (e) {
      setError(e);
    }
  }, [docRef, show]);
  React.useEffect(() => void load(), [load]);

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
  const titled = (cells: CellPatch[]) => asClipboard(cells.map((c) => ({ title: doc?.cells.find((x) => x.key === c.key)?.title ?? "", text: textOf(c.blocks) })));
  const hold = (cells: CellPatch[]) => {
    keepMine(docRef, cells);
    setMine(cells.length ? cells : null);
  };
  /** held = 내 글(고르거나 버릴 때까지 보관) / 아니면 남은 이전 글에서 가져온 것 */
  const compare = async (cells: CellPatch[], held = true) => {
    if (held) hold(cells);
    const now = desk.current;
    try {
      // 지금 화면에 더 쓴 글이 있으면 먼저 서버에 — 최신 글 위에 얹으며 문서를 새로 연다
      await now?.finishTyping();
      if (now && !now.session.halted && !(await now.session.flush())) throw new Error();
      setComparing({ latest: await openDoc(docRef), mine: cells, held });
    } catch {
      toast("최신 글을 받지 못했습니다. 잠시 뒤 다시 눌러 주십시오.", "error");
    }
  };

  const actions: DocActions = {
    onWritten: refresh,
    onSaved: (version, created) => {
      toast(created ? `v${version}(으)로 저장했습니다.` : "바뀐 글이 없어 새 버전을 만들지 않았습니다.", "success");
    },
    onCompare: (cells) => void compare(cells),
    onLatest: (cells) => {
      hold(cells);
      void load();
    },
    onCopy: (cells) => void copy(titled(cells)),
    onVersions: () => setVersions(true),
    onLogin: (then) => login?.open(then, { again: true }),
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
      toast(e instanceof Error && e.message ? e.message : "하지 못했습니다. 잠시 뒤 다시 해 보십시오.", "error");
    } finally {
      setVersions(false);
      setBusy(false);
    }
  };
  const restore = (version: number) =>
    swap(async ({ session }) => {
      if (session.unversioned && !(await session.save()).ok) throw new Error("지금 고치던 글을 먼저 저장하지 못해 되돌리지 않았습니다.");
      await session.exclusive((at) => restoreVersion(docRef, version, at));
    }, `v${version}의 내용으로 새 버전을 만들었습니다.`);
  const discardMine = () =>
    swap(async ({ session }) => {
      if (!(await session.flush())) throw new Error("서버에 닿지 않아 버리지 못했습니다. 잠시 뒤 다시 해 보십시오.");
      await session.exclusive((at) => discard(docRef, at));
    }, "저장하지 않은 고침을 버렸습니다.");
  const dropLeftover = async (left: Leftover) => {
    try {
      await desk.current?.session.exclusive((at) => discard(docRef, at, left.id));
      setLeftover((all) => all.filter((x) => x.id !== left.id));
    } catch {
      toast("지우지 못했습니다. 잠시 뒤 다시 해 보십시오.", "error");
    }
  };

  if (error) return <ProblemBanner error={error} onRetry={() => void load()} />;
  if (!opened || !doc) return <SkeletonBlock lines={10} />;
  const home = doc.kind === "proposal" ? `/runs/${encodeURIComponent(doc.ref)}/edit` : addressOf({ doc_id: doc.ref, kind: doc.kind });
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
      {mine && (
        <Alert variant="warning" data-testid="editor-mine">
          <div className="space-y-2">
            <AlertTitle>저장된 글과 다른 내 글을 보관하고 있습니다</AlertTitle>
            <AlertDescription>이 창을 닫으면 사라집니다. 비교해서 얹거나 복사해 두십시오.</AlertDescription>
            <div className="flex flex-wrap gap-2">
              <Button size="sm" onClick={() => void compare(mine)}>비교하고 고르기</Button>
              <Button size="sm" variant="outline" onClick={() => void copy(titled(mine))}>내 글 복사</Button>
              <Button size="sm" variant="ghost" onClick={() => hold([])}>내 글 버리기</Button>
            </div>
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
                const cells = leftoverCells(left, doc, opened.desk.newId);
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
                        <Button size="sm" variant="outline" onClick={() => void compare(cells, false)}>
                          비교하고 가져오기
                        </Button>
                      )}
                      <Button size="sm" variant="outline" onClick={() => void copy(asClipboard(left.cells))}>복사</Button>
                      <Button size="sm" variant="ghost" onClick={() => void dropLeftover(left)}>지우기</Button>
                    </div>
                  </li>
                );
              })}
            </ul>
          </div>
        </Alert>
      )}
      <EditorDoc key={opened.epoch} doc={doc} desk={opened.desk} pictures={opened.pictures} touched={opened.touched} actions={actions} />

      {comparing && (
        <Compare
          latest={comparing.latest}
          mine={comparing.mine}
          held={comparing.held}
          onClose={() => setComparing(null)}
          onCopy={(text) => void copy(text)}
          onApply={(keys) => {
            const out = overlay(comparing.latest, comparing.mine, keys);
            if (comparing.held) hold([]);
            setComparing(null);
            void show(out.doc, out.changed);
          }}
        />
      )}
      {versions && (
        <VersionsDialog
          doc={doc}
          current={opened.desk.session.version}
          unsaved={opened.desk.session.unversioned}
          busy={busy}
          onClose={() => setVersions(false)}
          onDiscard={() => void discardMine()}
          onRestore={(v) => void restore(v)}
        />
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
