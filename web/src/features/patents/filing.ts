/** [특허 출원 완료] 표시 (ADR 0104 덧붙임 — E1) — `GET/PUT /v1/patents/projects/{project_id}/filing`.
 *  과제마다 켬/끔, 켠 날짜만 저장(출원번호 같은 다른 값은 보내지도 받지도 않는다). 켜 두면 시작·중간 단계 홍보문의
 *  "출원 전 기술 세부 내용 공개 주의"가 사라진다. 특허 문서가 없는 과제(앱 밖에서 출원)에도 켤 수 있다. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { request } from "@/api/client";
import { keys } from "@/api/hooks";
import { projectKeys } from "@/features/projects/api";

const enc = encodeURIComponent;

export interface FilingState {
  has_patent_docs: boolean;
  filed: boolean;
  /** 켠 날짜 "YYYY-MM-DD" — 꺼져 있으면 null */
  filed_on: string | null;
}

export const FILING_TITLE = "특허 출원 완료 표시";
export const FILING_CONFIRM = "출원 완료로 표시하면 홍보문에서 출원 전 주의가 사라집니다.";
export const FILING_NOTE =
  "이 과제의 특허를 출원했으면 표시해 두십시오. 앱 밖에서 출원한 특허도 표시할 수 있습니다. 표시에는 켠 날짜만 남습니다.";
export const CAUTION_NOTE =
  "특허 문서가 있거나 예상 성과(안)에서 특허를 고른 과제는, 출원 완료로 표시하기 전까지 시작·중간 단계 홍보문에 '출원 전 기술 세부 내용 공개 주의'가 뜹니다.";

export const FILED_NOTE = "출원 완료로 표시한 과제의 시작·중간 단계 홍보문에는 '출원 이후 추가된 개선 내용은 공개 전 확인' 안내 한 줄만 보입니다.";

/** "2026-12-21" → "2026. 12. 21." (시간대와 무관하게 글자로만) */
export function filedOnLabel(iso: string | null | undefined): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso ?? "");
  return m ? `${m[1]}. ${Number(m[2])}. ${Number(m[3])}.` : "";
}

/** 지금 상태를 한 줄로 */
export function filingSummary(state: FilingState): string {
  if (!state.filed) return "출원 완료 표시 없음";
  const day = filedOnLabel(state.filed_on);
  return day ? `출원 완료로 표시함 · ${day}` : "출원 완료로 표시함";
}

export const filingKey = (projectId: string) => [...keys.runs, "patent-filing", projectId] as const;
const path = (projectId: string) => `/v1/patents/projects/${enc(projectId)}/filing`;

export const getFiling = (projectId: string) => request<FilingState>(path(projectId));
export const putFiling = (projectId: string, filed: boolean) =>
  request<FilingState>(path(projectId), { method: "PUT", body: { filed } });

export function useFiling(projectId: string) {
  return useQuery({ queryKey: filingKey(projectId), queryFn: () => getFiling(projectId), staleTime: 0, refetchOnMount: "always" });
}

/** 켜기·끄기 — 끝나면 이 표시와 과제(응답 칸 `patents`)를 새로 읽는다 */
export function useSetFiling(projectId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (filed: boolean) => putFiling(projectId, filed),
    onSuccess: (state) => {
      qc.setQueryData(filingKey(projectId), state);
      void qc.invalidateQueries({ queryKey: projectKeys.one(projectId) });
      void qc.invalidateQueries({ queryKey: projectKeys.all });
    },
  });
}
