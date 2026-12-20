/** 공유 관리 (ADR 0103) — 문서 주인에게만 보인다. 받는 사람의 사번·권한·메모 이름 → [공유하기], 공유 목록의 권한 바꾸기·거두기.
 *  사번은 보내고 나면 칸에서 지운다(화면·저장소에 남기지 않는다). 목록의 받는 사람은 "직원 n"(+ 내가 붙인 메모 이름). */
import * as React from "react";
import { UserPlus, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { SkeletonBlock } from "@/components/ui/skeleton";
import { ProblemBanner } from "@/components/ProblemBanner";
import { type ShareLevel, useCreateShare, useDocShares, usePatchShare, useRevokeShare } from "./api";
import { LEVEL_OPTIONS, MEMO_NOTE, STAFF_NO_NOTE } from "./model";

export function ShareManager({ docId, memoMax }: { docId: string; memoMax: number }) {
  const list = useDocShares(docId, true);
  const create = useCreateShare(docId);
  const patch = usePatchShare(docId);
  const revoke = useRevokeShare(docId);
  const [staffNo, setStaffNo] = React.useState("");
  const [level, setLevel] = React.useState<ShareLevel>("view");
  const [memo, setMemo] = React.useState("");
  const [done, setDone] = React.useState<string | null>(null);
  const titleId = `share-manager-${docId}`;

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    setDone(null);
    create.mutate(
      { staff_no: staffNo, level, memo },
      {
        onSuccess: (out) => {
          setStaffNo(""); // 사번은 칸에 남기지 않는다
          setMemo("");
          setDone(out.created ? `${out.share.label}에게 공유했습니다.` : `${out.share.label}의 권한을 바꿨습니다.`);
        },
        onError: () => setStaffNo(""),
      },
    );
  };

  const rows = list.data?.shares ?? [];
  return (
    <section aria-labelledby={titleId} className="space-y-3" data-testid="share-manager">
      <h2 id={titleId} className="text-lg font-bold tracking-tight">
        공유 관리
      </h2>
      <form onSubmit={submit} className="grid gap-3 sm:grid-cols-[minmax(0,1fr)_10rem]">
        <div className="space-y-1.5 sm:col-span-2">
          <Label htmlFor={`${titleId}-no`}>받는 사람 사번</Label>
          <Input
            id={`${titleId}-no`}
            value={staffNo}
            onChange={(e) => setStaffNo(e.target.value)}
            autoComplete="off"
            spellCheck={false}
            maxLength={64}
            aria-describedby={`${titleId}-no-note`}
          />
          <p id={`${titleId}-no-note`} className="text-xs text-muted-foreground">
            {STAFF_NO_NOTE}
          </p>
        </div>
        <div className="space-y-1.5">
          <Label htmlFor={`${titleId}-memo`}>메모 이름 (선택)</Label>
          <Input
            id={`${titleId}-memo`}
            value={memo}
            onChange={(e) => setMemo(e.target.value)}
            maxLength={memoMax}
            autoComplete="off"
            aria-describedby={`${titleId}-memo-note`}
          />
          <p id={`${titleId}-memo-note`} className="text-xs text-muted-foreground">
            {MEMO_NOTE}
          </p>
        </div>
        <div className="space-y-1.5">
          <Label htmlFor={`${titleId}-level`}>권한</Label>
          <Select id={`${titleId}-level`} value={level} onChange={(e) => setLevel(e.target.value as ShareLevel)}>
            {LEVEL_OPTIONS.map((o) => (
              <option key={o.value} value={o.value}>
                {o.label}
              </option>
            ))}
          </Select>
        </div>
        <div className="sm:col-span-2">
          <Button type="submit" disabled={!staffNo.trim() || create.isPending}>
            <UserPlus aria-hidden="true" />
            공유하기
          </Button>
        </div>
      </form>
      <ProblemBanner error={create.error ?? patch.error ?? revoke.error} />
      {done && (
        <p role="status" className="text-sm text-success">
          {done}
        </p>
      )}
      {list.isPending ? (
        <SkeletonBlock lines={2} />
      ) : list.error ? (
        <ProblemBanner error={list.error} onRetry={() => list.refetch()} />
      ) : rows.length === 0 ? (
        <p className="text-sm text-muted-foreground">아직 아무에게도 공유하지 않았습니다.</p>
      ) : (
        <ul className="divide-y rounded-lg border" aria-label="공유한 사람">
          {rows.map((s) => {
            const name = s.memo ? `${s.label} (${s.memo})` : s.label;
            return (
              <li key={s.id} className="flex flex-wrap items-center gap-2 px-3 py-2">
                <span className="min-w-0 flex-1 break-words text-sm font-medium">{name}</span>
                <Select
                  aria-label={`${name} 권한`}
                  className="h-9 w-32"
                  value={s.level}
                  disabled={patch.isPending}
                  onChange={(e) => patch.mutate({ id: s.id, level: e.target.value as ShareLevel })}
                >
                  {LEVEL_OPTIONS.map((o) => (
                    <option key={o.value} value={o.value}>
                      {o.label}
                    </option>
                  ))}
                </Select>
                <Button variant="ghost" size="sm" aria-label={`${name} 공유 거두기`} disabled={revoke.isPending} onClick={() => revoke.mutate(s.id)}>
                  <X aria-hidden="true" />
                  거두기
                </Button>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
