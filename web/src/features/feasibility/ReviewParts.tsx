/** 검토서·자가 점검이 함께 쓰는 조각 — 세칙 제14조① 4개 기준 표, 세칙 제13조② 필수 기재사항, 중복성 표, 의견 목록, 안내.
 *  글은 사용자·AI·수집 자료 글이라 `UntrustedText` 로만 그린다. 중복성 표의 과제는 제목·자료원으로만(내부 번호 없음). */
import { Info, TriangleAlert } from "lucide-react";
import { DocRef } from "@/components/DocRef";
import { UntrustedText } from "@/components/UntrustedText";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { StatusChip } from "@/components/ui/status-chip";
import { cn } from "@/lib/utils";
import type {
  CriterionRow,
  Opinion,
  OverlapRow,
  RequiredCheck,
  ReviewBody,
} from "./api";
import {
  basisText,
  CRITERIA_BASIS,
  missingRequired,
  REQUIRED_BASIS,
  requiredTone,
  rowTitles,
  verdictTone,
} from "./model";

export const card = "rounded-xl border bg-card p-4 shadow-card sm:p-5";
const th =
  "border-b px-2 py-2 text-left text-xs font-semibold text-muted-foreground";
const td = "border-b px-2 py-2 align-top text-sm";

export function Notices({ body }: { body: ReviewBody }) {
  const notices = body.notices ?? [];
  if (notices.length === 0) return null;
  const failed = body.ai?.status === "failed";
  return (
    <Alert variant={failed ? "warning" : "info"} data-testid="feas-notices">
      {failed ? (
        <TriangleAlert aria-hidden="true" />
      ) : (
        <Info aria-hidden="true" />
      )}
      <AlertDescription>
        <ul className="list-disc space-y-1 pl-4">
          {notices.map((n, i) => (
            <UntrustedText key={i} as="li" text={n} />
          ))}
        </ul>
      </AlertDescription>
    </Alert>
  );
}

export function CriteriaTable({
  rows,
  overlap,
}: {
  rows: CriterionRow[];
  overlap?: OverlapRow[];
}) {
  return (
    <section
      aria-labelledby="feas-criteria-title"
      className={cn(card, "space-y-2")}
      data-testid="feas-criteria"
    >
      <h2 id="feas-criteria-title" className="text-base font-semibold">
        제안서 평가 기준 ({CRITERIA_BASIS})
      </h2>
      <p className="text-xs text-muted-foreground">
        충족 여부는 AI의 참고 판단입니다. 근거는 제안서 항목과 유사과제 검색
        결과뿐입니다.
      </p>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[34rem] border-collapse">
          <caption className="sr-only">
            제안서 평가 기준 4개와 참고 판단
          </caption>
          <thead>
            <tr>
              <th scope="col" className={th}>
                기준
              </th>
              <th scope="col" className={cn(th, "w-28")}>
                참고 판단
              </th>
              <th scope="col" className={th}>
                근거
              </th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r, i) => (
              <tr key={r.key}>
                <th scope="row" className={cn(td, "text-left font-medium")}>
                  {i + 1}. {r.label}
                </th>
                <td className={td}>
                  <StatusChip status={verdictTone(r.verdict)}>
                    {r.verdict_label}
                  </StatusChip>
                </td>
                <td className={td}>
                  {r.reason ? (
                    <UntrustedText as="p" text={r.reason} />
                  ) : (
                    <p className="text-muted-foreground">근거 문장 없음</p>
                  )}
                  {basisText(r, overlap) && (
                    <UntrustedText
                      as="p"
                      className="mt-1 text-xs text-muted-foreground"
                      text={basisText(r, overlap)}
                    />
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

export function RequiredTable({ checks }: { checks: RequiredCheck[] }) {
  const missing = missingRequired(checks);
  return (
    <section
      aria-labelledby="feas-required-title"
      className={cn(card, "space-y-2")}
      data-testid="feas-required"
    >
      <h2
        id="feas-required-title"
        className="flex flex-wrap items-center gap-2 text-base font-semibold"
      >
        필수 기재사항 ({REQUIRED_BASIS})
        {missing.length > 0 ? (
          <StatusChip status="reviewing">누락 {missing.length}건</StatusChip>
        ) : (
          <StatusChip status="done">빠진 것 없음</StatusChip>
        )}
      </h2>
      <ul className="grid gap-2 sm:grid-cols-2">
        {checks.map((c) => (
          <li
            key={c.key}
            data-status={c.status}
            className={cn(
              "flex flex-wrap items-start justify-between gap-2 rounded-lg border px-3 py-2 text-sm",
              c.status !== "filled" && "border-warning/40 bg-apricot/40",
            )}
          >
            <span className="min-w-0 flex-1">
              <span className="font-medium">{c.label}</span>
              {c.empty_titles.length > 0 && (
                <span className="block text-xs text-muted-foreground">
                  빈 항목: {c.empty_titles.join(", ")}
                </span>
              )}
            </span>
            <StatusChip status={requiredTone(c.status)}>
              {c.status_label}
            </StatusChip>
          </li>
        ))}
      </ul>
    </section>
  );
}

export function OverlapTable({ body }: { body: ReviewBody }) {
  const rows = body.overlap ?? [];
  return (
    <section
      aria-labelledby="feas-overlap-title"
      className={cn(card, "space-y-2")}
      data-testid="feas-overlap"
    >
      <h2 id="feas-overlap-title" className="text-base font-semibold">
        선행연구·중복성 (유사과제 검색 결과)
      </h2>
      <p className="text-xs text-muted-foreground">
        유사과제 검색의 판정을 그대로 옮깁니다. 앱이 새로 판정하지 않습니다.
      </p>
      {body.overlap_status !== "checked" ? (
        <p className="text-sm text-muted-foreground">
          유사과제 검색을 하지 못했습니다.
        </p>
      ) : rows.length === 0 ? (
        <p className="text-sm text-muted-foreground">
          비슷한 과제를 찾지 못했습니다.
        </p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[34rem] border-collapse">
            <caption className="sr-only">유사과제 검색 결과</caption>
            <thead>
              <tr>
                <th scope="col" className={th}>
                  과제
                </th>
                <th scope="col" className={cn(th, "w-24")}>
                  AI 판정
                </th>
                <th scope="col" className={cn(th, "w-20")}>
                  확인 필요
                </th>
                <th scope="col" className={cn(th, "w-16")}>
                  유사함
                </th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.doc_id} data-blocking={r.blocking || undefined}>
                  <td className={td}>
                    <DocRef docRef={r} compact />
                  </td>
                  <td className={td}>{r.judgment_label || "—"}</td>
                  <td className={td}>{r.blocking ? "예" : "아니오"}</td>
                  <td className={td}>{r.similar ? "예" : "아니오"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

export function Opinions({
  title,
  items,
  overlap,
  empty,
}: {
  title: string;
  items: Opinion[];
  overlap?: OverlapRow[];
  empty: string;
}) {
  return (
    <div className="space-y-1">
      <h3 className="text-sm font-semibold">{title}</h3>
      {items.length === 0 ? (
        <p className="text-sm text-muted-foreground">{empty}</p>
      ) : (
        <ul className="list-disc space-y-1 pl-5 text-sm">
          {items.map((o, i) => {
            const refs = rowTitles(o.rows, overlap);
            return (
              <li key={i}>
                <UntrustedText text={o.text} />
                {refs.length > 0 && (
                  <UntrustedText
                    as="span"
                    className="ml-1 text-xs text-muted-foreground"
                    text={`(${refs.map((t) => `「${t}」`).join(", ")})`}
                  />
                )}
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
