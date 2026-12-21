/** 관리자 화면 "원문공개 확인" 탭 (ADR 0106 덧붙임, 2026-12-21 소유자 결정) — 원문공개 칸이 없어 연구과제 홍보문 종료 단계
 *  목록에서 빠지는 공시 요약문. 건별로 [공개 확인]을 켜면 그 요약문이 목록에 나오고, 끄면 다시 빠진다.
 *  확인은 '알 수 없음'만 풀어 준다 — 비공개 표시·사내 전용·진행 중인 요약문은 이 목록에 없고 켤 수도 없다(서버가 정한다).
 *  관리자 토큰만(서버도 403). 글은 수집 자료(비신뢰) — 글자로만 그린다. 내부 번호는 그리지 않는다. */
import * as React from "react";
import { useQueryClient } from "@tanstack/react-query";
import { FileQuestion } from "lucide-react";
import { EmptyState } from "@/components/EmptyState";
import { ProblemBanner } from "@/components/ProblemBanner";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Checkbox } from "@/components/ui/checkbox";
import { SkeletonBlock } from "@/components/ui/skeleton";
import { promoKeys, setDisclosure, useDisclosure, type DisclosureList, type DisclosureRow } from "./api";

function Row({ row, onError }: { row: DisclosureRow; onError: (e: unknown) => void }) {
  const qc = useQueryClient();
  const [busy, setBusy] = React.useState(false);
  const id = React.useId();
  const meta = [row.year ? String(row.year) : "", row.department].filter(Boolean).join(" · ");
  const toggle = async (on: boolean) => {
    setBusy(true);
    onError(null);
    try {
      const out = await setDisclosure(row.ref.doc_id, on);
      qc.setQueryData<DisclosureList>(promoKeys.disclosure, (old) => {
        if (!old) return old;
        const rows = old.rows.map((r) => (r.ref.doc_id === row.ref.doc_id ? out.row : r));
        const onCount = rows.filter((r) => r.on).length;
        return { ...old, rows, on_count: onCount, hidden_count: rows.length - onCount };
      });
    } catch (e) {
      onError(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <li className="flex items-start gap-3 rounded-lg border p-3">
      <Checkbox id={id} checked={row.on} disabled={busy} onChange={(e) => void toggle(e.target.checked)} className="mt-0.5" />
      <label htmlFor={id} className="min-w-0 cursor-pointer">
        <span className="block break-words font-medium">{row.title || "제목 없는 요약문"}</span>
        <span className="block break-words text-sm text-muted-foreground">
          {meta}
          {meta ? " · " : ""}
          {row.on ? `공개 확인 켬${row.on_since ? ` (${row.on_since})` : ""}` : "공개 확인 끔 — 목록에서 빠짐"}
        </span>
      </label>
    </li>
  );
}

export default function DisclosureTab() {
  const q = useDisclosure();
  const [error, setError] = React.useState<unknown>(null);
  const data = q.data;
  return (
    <section className="space-y-4" aria-labelledby="promo-disclosure-title">
      <div>
        <h2 id="promo-disclosure-title" className="text-lg font-semibold">
          원문공개 여부를 알 수 없는 공시 요약문
        </h2>
        <p className="mt-1 text-sm text-muted-foreground">
          원문공개 칸이 없는 공시 요약문은 연구과제 홍보문 종료 단계 목록에서 빠집니다. 원문이 공개된 과제임을 확인한 요약문만 [공개 확인]을
          켜십시오. 끄면 다시 빠집니다. 비공개로 표시된 요약문·사내 전용·진행 중인 과제는 여기에 나오지 않습니다.
        </p>
      </div>
      {q.isPending && <SkeletonBlock lines={3} />}
      <ProblemBanner error={q.error ?? error} onRetry={() => q.refetch()} />
      {data?.broken_notice && (
        <Alert variant="warning" role="alert">
          <AlertDescription>{data.broken_notice}</AlertDescription>
        </Alert>
      )}
      {data && (
        <p className="text-sm" data-testid="promo-disclosure-counts">
          모두 {data.count}건 · 공개 확인 켬 {data.on_count}건 · 목록에서 빠짐 {data.hidden_count}건
        </p>
      )}
      {data && data.rows.length === 0 && (
        <EmptyState icon={FileQuestion} title="원문공개 여부를 알 수 없는 요약문이 없습니다" description="모든 공시 요약문에 원문공개 칸이 있습니다." />
      )}
      {data && data.rows.length > 0 && (
        <ul className="space-y-2" aria-label="원문공개 여부를 알 수 없는 공시 요약문">
          {data.rows.map((r) => (
            <Row key={r.ref.doc_id} row={r} onError={setError} />
          ))}
        </ul>
      )}
    </section>
  );
}
