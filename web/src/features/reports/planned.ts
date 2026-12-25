/** "계획했던 성과"와 확인한 과제 분야 (ADR 0124) — 둘 다 예상 성과(안) 기능의 것을 읽기만 한다.
 *  계획했던 성과는 참고로만 보인다: 보고서 값·한글 파일에 넣는 길이 없다. 분야는 **사용자가 확인한 값**만 쓴다(앱의 짐작은 과제 응답에 없다). */
import { useQuery } from "@tanstack/react-query";
import { request } from "@/api/client";
import type { ProjectRef } from "@/app/feature";
import { outcomeKeys } from "@/features/outcomes/api";
import { isLockedDoc } from "@/lib/lockedDoc";
import type { ReportDoc, ReportSection } from "./api";
import { isEmpty, load } from "./model";

export interface PlannedItem {
  title: string;
  /** 성과 종류 이름 */
  kind_label: string;
}
export interface PlannedGroup {
  /** 이 묶음이 가리키는 보고서 칸(별지 제6호 항목 key) */
  key: string;
  label: string;
  items: PlannedItem[];
}
const OUTCOMES_KIND = "expected_outcomes";
const NO_GROUPS: PlannedGroup[] = [];

export const getPlanned = (projectId: string) =>
  request<{ groups: PlannedGroup[]; unreadable?: number }>(`/v1/reports/projects/${encodeURIComponent(projectId)}/planned`);

/** 예상 성과(안) 문서가 있는 과제만 묻는다. 고른 것이 바뀌면(예상 성과 목록이 새로 읽히면) 함께 새로 읽는다 */
export function usePlanned(project: ProjectRef) {
  const docs = (project.documents ?? []).filter((d) => d.kind === OUTCOMES_KIND);
  const ids = docs.filter((d) => !isLockedDoc(d)).map((d) => d.doc_id);
  const q = useQuery({
    queryKey: [...outcomeKeys.list(project.id), "planned", ids.join(",")],
    queryFn: () => getPlanned(project.id),
    enabled: ids.length > 0,
  });
  return {
    groups: (ids.length > 0 && q.data?.groups) || NO_GROUPS,
    failed: ids.length > 0 && q.isError && !q.data,
    retry: () => void q.refetch(),
    /** 잠겨서 빠진 예상 성과(안) 문서 수 */
    locked: docs.length - ids.length,
    /** 서버가 읽지 못해 빠진 예상 성과(안) 문서 수 */
    unreadable: (ids.length > 0 && q.data?.unreadable) || 0,
  };
}

export interface ConfirmedField {
  key: string;
  label: string;
}
/** 과제에서 사용자가 확인한 분야 — 과제 응답 칸 `outcomes {field, field_label}`. 확인 전·기능 꺼짐이면 null */
export function confirmedField(project: ProjectRef): ConfirmedField | null {
  const found = project.outcomes as { field?: unknown; field_label?: unknown } | null | undefined;
  return typeof found?.field === "string" && typeof found.field_label === "string" ? { key: found.field, label: found.field_label } : null;
}

export const FIELD_KEY = "field";
/** 보고서에서 "고르지 않음"으로 저장해도 빈칸과 구별되지 않는다 — 분야를 빈칸으로 내보내는 길 */
export const BLANK_FIELD_HOW = "빈칸으로 내려면 예상 성과(안)에서 분야 확인을 지우십시오.";
type Values = Record<string, unknown>;

/** 분야 칸에 미리 골라 보일 값 — 저장된 값이 비어 있고 그 선택지가 서식에 있을 때만. 서식과 맞지 않는 값도 빈칸이 아니다 */
export function fieldToShow(sections: ReportSection[], values: Values, confirmed: ConfirmedField | null): string | null {
  const s = sections.find((x) => x.key === FIELD_KEY && x.kind === "choice");
  if (!s || !confirmed || !s.options?.some((o) => o.key === confirmed.key)) return null;
  const now = load([s], values);
  return !now.misfit[FIELD_KEY] && isEmpty(s, now.state) ? confirmed.key : null;
}
/** 저장할 값에 미리 고른 분야를 더한다 — 가장 새 값에 이미 고른 분야가 있으면(다른 창에서 먼저 저장) 그대로 둔다 */
export function withField(sections: ReportSection[], values: Values, confirmed: ConfirmedField | null): Values {
  const key = fieldToShow(sections, values, confirmed);
  return key ? { ...values, [FIELD_KEY]: [key] } : values;
}
/** 지금 저장된 보고서를 내려받으면 서버가 분야 칸을 확인한 값으로 채우는가(서버 `report_phase.with_confirmed_field`) */
export function fieldFilledInFile(doc: ReportDoc, confirmed: ConfirmedField | null): boolean {
  const v = ((doc.content?.values ?? {}) as Values)[FIELD_KEY];
  return !!confirmed && !!doc.form_id && (v === undefined || v === null || v === "" || (Array.isArray(v) && v.length === 0));
}
