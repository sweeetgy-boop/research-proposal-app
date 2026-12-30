/** 이전 판 — 그 내용을 새 판으로 저장해 되돌린다. 지워지는 판이 없어 되돌리기도 되돌릴 수 있다. */
import * as React from "react";
import { History } from "lucide-react";
import { ProblemBanner } from "@/components/ProblemBanner";
import { UntrustedText } from "@/components/UntrustedText";
import { Button } from "@/components/ui/button";
import { SkeletonBlock } from "@/components/ui/skeleton";
import { useToast } from "@/components/ui/toast";
import { formatDate } from "@/lib/utils";
import { Ask } from "./Ask";
import { type OwnView, useRestore, useVersions, type Version } from "./api";
import { focusSoon } from "./focus";

export function Versions({ view, locked, open }: { view: OwnView; locked: boolean; open: boolean }) {
  const list = useVersions(view.doc_id, view.version, open);
  const restore = useRestore(view.doc_id);
  const { toast } = useToast();
  const [asking, setAsking] = React.useState<number | null>(null);
  const go = (v: Version) =>
    restore.mutate(
      { base_version: view.version, version: v.version },
      { onSuccess: () => toast(`${v.version}판의 내용으로 되돌렸습니다.`, "success"), onSettled: () => {
          setAsking(null);
          focusSoon("versions-list");
        } },
    );
  return (
    <div className="space-y-3">
      <p className="text-sm text-muted-foreground">되돌리면 그 판의 내용이 새 판으로 저장됩니다. 지금 내용도 이전 판에 남아, 되돌리기도 다시 되돌릴 수 있습니다.</p>
      {locked && <p className="text-sm">쓰는 동안에는 되돌릴 수 없습니다.</p>}
      <ProblemBanner error={list.error} onRetry={() => void list.refetch()} />
      <ProblemBanner error={restore.error} />
      {list.isLoading && <SkeletonBlock className="h-20" />}
      {list.data && (
        <ol id="versions-list" tabIndex={-1} className="divide-y rounded-lg border" aria-label="이전 판">
          {list.data.map((v) => (
            <li key={v.version} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 text-sm" data-testid={`version-${v.version}`}>
              <span className="min-w-0 flex-1 basis-48 break-words">
                <span className="font-medium">{v.version}판</span> <UntrustedText text={v.label} />
                <span className="block text-xs text-muted-foreground">{formatDate(v.saved_at)}</span>
              </span>
              {v.version === view.version ? (
                <span className="text-xs text-muted-foreground">지금 판</span>
              ) : asking === v.version ? (
                <Ask
                  label="되돌리기 확인"
                  yes="되돌리기"
                  disabled={locked || restore.isPending}
                  onYes={() => go(v)}
                  onNo={() => {
                    setAsking(null);
                    focusSoon(`restore-${v.version}`);
                  }}
                >
                  지금 내용이 {v.version}판의 내용으로 바뀝니다.
                </Ask>
              ) : (
                <Button id={`restore-${v.version}`} size="sm" variant="outline" disabled={locked || restore.isPending} onClick={() => setAsking(v.version)} aria-label={`이 판으로 되돌리기 — ${v.version}판`}>
                  <History aria-hidden="true" />이 판으로 되돌리기
                </Button>
              )}
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}
