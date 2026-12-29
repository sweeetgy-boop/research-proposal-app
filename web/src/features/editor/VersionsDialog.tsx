/** 이전 버전 보기·되돌리기. 되돌리면 그 내용으로 **새 버전**이 생기고 기록은 지워지지 않는다. */
import * as React from "react";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { SkeletonBlock } from "@/components/ui/skeleton";
import { isApiError } from "@/api/client";
import { ProblemBanner } from "@/components/ProblemBanner";
import { formatDate } from "@/lib/utils";
import { listVersions, openDoc, type EditDoc, type VersionLine } from "./api";
import { StaticBlocks } from "./StaticBlocks";

export function VersionsDialog({ doc, current, unsaved, busy, onClose, onLogin, onDiscard, onRestore }: { doc: EditDoc; current: number; unsaved: boolean; busy: boolean; onClose: () => void; onLogin: (then: () => void) => void; onDiscard: () => void; onRestore: (version: number) => void }) {
  const [lines, setLines] = React.useState<VersionLine[] | null>(null);
  const [error, setError] = React.useState<unknown>(null);
  const [picked, setPicked] = React.useState<number | null>(null);
  const [seen, setSeen] = React.useState<EditDoc | null>(null);
  const [again, retry] = React.useReducer((n: number) => n + 1, 0);
  React.useEffect(() => {
    let live = true;
    setError(null);
    listVersions(doc).then((v) => live && setLines(v), (e: unknown) => live && setError(e));
    return () => {
      live = false;
    };
  }, [doc, again]);
  React.useEffect(() => {
    if (picked === null) return;
    let live = true;
    setSeen(null);
    setError(null);
    openDoc(doc.ref, { version: picked }).then((d) => live && setSeen(d), (e: unknown) => live && setError(e));
    return () => {
      live = false;
    };
  }, [doc.ref, picked, again]);

  return (
    <Dialog
      open
      onClose={onClose}
      title="이전 버전"
      description="되돌리면 그 내용으로 새 버전을 만듭니다. 지금까지의 버전은 그대로 남습니다."
      className="w-[min(96vw,56rem)]"
      footer={
        <>
          <Button variant="outline" onClick={onClose}>
            닫기
          </Button>
          <Button disabled={busy || picked === null || picked === current || !seen || !doc.editable} onClick={() => picked !== null && onRestore(picked)}>
            {busy ? "되돌리는 중" : picked === null || picked === current ? "이 버전으로 되돌리기" : `v${picked}(으)로 되돌리기`}
          </Button>
        </>
      }
    >
      {unsaved && (
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2 text-sm">
          <p>지금 고치던 글은 먼저 새 버전으로 저장한 뒤 되돌립니다.</p>
          <Button variant="outline" size="sm" disabled={busy} onClick={onDiscard}>
            저장하지 않은 고침 버리기
          </Button>
        </div>
      )}
      {Boolean(error) && (
        <div className="mb-3 space-y-2">
          <ProblemBanner error={error} onRetry={retry} />
          {isApiError(error) && error.status === 401 && <Button size="sm" onClick={() => onLogin(retry)}>다시 로그인</Button>}
        </div>
      )}
      {!lines && !error && <SkeletonBlock lines={3} />}
      <ul className="space-y-1" aria-label="버전 목록">
        {lines?.map((v) => (
          <li key={v.version}>
            <Button variant={picked === v.version ? "secondary" : "outline"} className="h-auto w-full justify-start gap-3 whitespace-normal py-2 text-left" aria-pressed={picked === v.version} onClick={() => setPicked(v.version)}>
              <span className="shrink-0">v{v.version}</span>
              <span className="font-normal text-muted-foreground">
                {v.at ? formatDate(v.at) : ""} {v.note}
                {v.version === current ? " · 지금 버전" : ""}
              </span>
            </Button>
          </li>
        ))}
      </ul>
      {picked !== null && !seen && !error && <SkeletonBlock lines={4} />}
      {seen && (
        <section aria-label={`v${picked} 내용`} className="mt-4 space-y-4 border-t pt-4" data-testid="version-preview">
          {seen.cells.map((c) => (
            <div key={c.key}>
              <h3 className="text-sm font-semibold">{c.title}</h3>
              <StaticBlocks cell={c} />
            </div>
          ))}
        </section>
      )}
    </Dialog>
  );
}
