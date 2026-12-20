/** 오류·건의 API (ADR 0098) — 접수는 로그인한 누구나, 목록·상태 바꾸기는 관리자 토큰만(`/v1/admin/feedback…`). */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { request } from "@/api/client";
import { useSessionEpoch } from "@/features/notifications/sessionTag";

const V = "/v1";
const enc = encodeURIComponent;

export type FeedbackKind = "bug" | "idea";
export type FeedbackStatus = "new" | "seen" | "done";

export interface FeedbackIn {
  kind: FeedbackKind;
  text: string;
  /** 앱 안 경로(물음표 뒤 없이) — 서버가 번호 조각을 가린다 */
  path: string;
  /** 사람이 읽는 화면 이름 — 제안서 제목은 넣지 않는다 */
  screen: string;
}

export interface FeedbackRow {
  id: string;
  kind: FeedbackKind;
  kind_label: string;
  text: string;
  screen: string;
  /** 번호를 가린 경로(`/runs/:id/draft`) */
  path: string;
  account_kind: "staff" | "guest" | "admin";
  /** "직원"·"공용 계정"·"관리자" — 사번·이름은 오지 않는다 */
  account_label: string;
  created_at: string;
  app_version: string;
  status: FeedbackStatus;
  status_label: string;
}

export interface FeedbackList {
  items: FeedbackRow[];
  counts: Record<FeedbackStatus | "total", number>;
}

export const MAX_TEXT = 2000;

export const sendFeedback = (body: FeedbackIn) => request<{ id: string }>(`${V}/feedback`, { method: "POST", body });
export const listFeedback = (status?: FeedbackStatus) =>
  request<FeedbackList>(`${V}/admin/feedback${status ? `?status=${status}` : ""}`);
export const setFeedbackStatus = (id: string, status: Exclude<FeedbackStatus, "new">) =>
  request<FeedbackRow>(`${V}/admin/feedback/${enc(id)}/status`, { method: "POST", body: { status } });

export const FEEDBACK_ROOT = "feedback";
/** 끝의 꼬리표는 로그인마다 달라진다 — 관리자가 로그아웃한 뒤 같은 탭의 다음 사람에게 목록이 보이지 않게 */
export const feedbackKeys = {
  list: (status: FeedbackStatus | "all", epoch: number) => [FEEDBACK_ROOT, "admin", status, epoch] as const,
};

export function useFeedbackList(status: FeedbackStatus | "all") {
  const epoch = useSessionEpoch();
  return useQuery({
    queryKey: feedbackKeys.list(status, epoch),
    queryFn: () => listFeedback(status === "all" ? undefined : status),
    staleTime: 15_000,
    retry: false,
  });
}

export function useSetFeedbackStatus() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, status }: { id: string; status: Exclude<FeedbackStatus, "new"> }) => setFeedbackStatus(id, status),
    onSuccess: () => qc.invalidateQueries({ queryKey: [FEEDBACK_ROOT, "admin"] }),
  });
}

export function useSendFeedback() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: sendFeedback,
    onSuccess: () => qc.invalidateQueries({ queryKey: [FEEDBACK_ROOT, "admin"] }),
  });
}
