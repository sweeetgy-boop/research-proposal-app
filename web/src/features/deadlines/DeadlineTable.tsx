/** 규정 기한 표 — 이름·날짜·남은 날·근거 조항·생략 가능·덧붙임. 좁은 화면에서는 줄마다 카드처럼 쌓인다(머리 줄 대신 칸마다 작은 이름).
 *  남은 날은 서버 값(`days_left`)만 쓴다. 과제 이름은 사용자 글일 수 있어 글자로만 그린다. */
import { Link } from "react-router";
import { cn } from "@/lib/utils";
import { daysLeftText, formatDay } from "@/features/projects/model";
import type { BoardRow, ResearchDeadline } from "./api";

export const OPTIONAL_LABEL = "생략 가능";

type Row = ResearchDeadline & Partial<Pick<BoardRow, "project_id" | "project_title">>;

function Small({ children }: { children: string }) {
  return <span className="mr-1 text-xs text-muted-foreground sm:hidden">{children}</span>;
}

const cell = "block py-0.5 align-top sm:table-cell sm:px-2 sm:py-2";
const head = "px-2 py-2 text-left text-xs font-semibold text-muted-foreground";

export function DeadlineTable({ rows, caption, showProject = false }: { rows: Row[]; caption: string; showProject?: boolean }) {
  return (
    <table className="w-full border-collapse text-sm">
      <caption className="sr-only">{caption}</caption>
      <thead className="hidden border-b sm:table-header-group">
        <tr>
          {showProject && (
            <th scope="col" className={head}>
              과제
            </th>
          )}
          <th scope="col" className={head}>
            기한
          </th>
          <th scope="col" className={head}>
            날짜
          </th>
          <th scope="col" className={head}>
            남은 날
          </th>
          <th scope="col" className={head}>
            근거 조항
          </th>
          <th scope="col" className={head}>
            생략
          </th>
          <th scope="col" className={head}>
            덧붙임
          </th>
        </tr>
      </thead>
      <tbody>
        {rows.map((d) => {
          const past = d.days_left < 0;
          const left = daysLeftText(d);
          return (
            <tr
              key={`${d.project_id ?? ""}:${d.key}`}
              data-past={past || undefined}
              data-kind={d.kind}
              className={cn("block border-b py-2 last:border-b-0 sm:table-row sm:py-0", past && "text-muted-foreground")}
            >
              {showProject && (
                <td className={cn(cell, "font-medium")}>
                  <Small>과제</Small>
                  {d.project_id ? (
                    <Link to={`/projects/${d.project_id}`} className="break-words underline-offset-4 hover:underline focus-visible:underline">
                      {d.project_title || "제목 미정"}
                    </Link>
                  ) : (
                    d.project_title
                  )}
                </td>
              )}
              <th scope="row" className={cn(cell, "text-left font-semibold")}>
                {d.label}
              </th>
              <td className={cn(cell, "tabular-nums")}>
                <Small>날짜</Small>
                {formatDay(d.date)}
              </td>
              <td className={cn(cell, "tabular-nums font-semibold")}>
                <Small>남은 날</Small>
                {left}
              </td>
              <td className={cell}>
                <Small>근거 조항</Small>
                {d.basis}
              </td>
              <td className={cell}>
                {d.optional ? (
                  <span className="inline-flex rounded-md bg-apricot px-1.5 py-0.5 text-xs font-semibold text-apricot-foreground">{OPTIONAL_LABEL}</span>
                ) : (
                  <>
                    <span className="hidden text-muted-foreground sm:inline" aria-hidden="true">
                      —
                    </span>
                    <span className="sr-only">해당 없음</span>
                  </>
                )}
              </td>
              <td className={cn(cell, "text-xs text-muted-foreground sm:max-w-80")}>
                {d.reference && (
                  <span className="block" data-testid="deadline-reference">
                    {d.reference.label} {formatDay(d.reference.date)}
                  </span>
                )}
                {d.note}
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

/** 계산에 쓴 약속(주말·공휴일 보정 없음 등) — 서버가 준 문장 그대로 */
export function DeadlineNotes({ notes }: { notes: string[] }) {
  if (notes.length === 0) return null;
  return (
    <ul className="list-disc space-y-1 pl-5 text-xs text-muted-foreground" aria-label="기한 계산 안내">
      {notes.map((n) => (
        <li key={n}>{n}</li>
      ))}
    </ul>
  );
}
