/** 관리자 화면 틀 API (ADR 0093) — `/v1/admin/…`. 관리자 토큰으로 로그인한 사람만 부를 수 있다(그 밖은 403). */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { request } from "@/api/client";
import type { NotificationItem } from "@/features/notifications/api";
import { useSessionEpoch } from "@/features/notifications/sessionTag";

const V = "/v1";
const enc = encodeURIComponent;

export interface MailFailureRow {
  at: string;
  kind_label: string;
  /** 관리자에게 가던 메일인가(아니면 직원 알림 메일) */
  to_admin: boolean;
  error_label: string;
  /** 더는 보내지 않는가(다시 보내기까지 실패했거나, 다시 보내지 않는 실패) */
  final: boolean;
  /** 그 뒤에 어떻게 했는지 — "잠시 뒤 한 번 다시 보냅니다"·"다시 보냈으나 실패했습니다"·"다시 보내지 않았습니다" */
  note_label?: string;
}
export interface DailyJobRow {
  label: string;
  date: string;
  status_label: string;
}
export interface AdminOverview {
  mail: {
    ready: boolean;
    admin_ready: boolean;
    /** 빠졌거나 꼴이 맞지 않는 설정 항목의 이름(값은 오지 않는다) */
    missing: string[];
  };
  notifications: { enabled: boolean; items: NotificationItem[]; unread: number; total: number };
  mail_failures: { count: number; recent: MailFailureRow[] };
  daily_jobs: DailyJobRow[];
  /** 주간 사진 점검의 마지막 결과 한 줄 (ADR 0144). 꺼져 있으면 null */
  photo_check?: string | null;
}
export interface TestResult {
  stored: boolean;
  /** 메일을 뒤에서 보내도록 맡겼는가 — 실제 결과는 메일 실패 기록에서 본다 */
  mailed: boolean;
  message: string;
}

/** 위쪽 막대의 관리자 단추가 뒤에서 주기적으로 읽는다 — 401 이어도 세션을 지우지 않는다(알림 종과 같다) */
export const getOverview = () => request<AdminOverview>(`${V}/admin/overview`, { keepSessionOn401: true });
export const markAdminRead = (id: string) =>
  request<{ ok: boolean; unread: number }>(`${V}/admin/notifications/${enc(id)}/read`, { method: "POST" });
export const markAllAdminRead = () => request<{ marked: number; unread: number }>(`${V}/admin/notifications/read-all`, { method: "POST" });
export const sendTestNotification = () => request<TestResult>(`${V}/admin/notifications/test`, { method: "POST" });

export const ADMIN_ROOT = "admin";
/** 끝의 꼬리표는 로그인마다 달라진다 — 관리자가 로그아웃한 뒤 같은 탭의 다음 사람에게 캐시가 보이지 않게 */
export const adminKeys = { overview: (epoch: number) => [ADMIN_ROOT, "overview", epoch] as const };

export function useOverview(enabled = true) {
  const epoch = useSessionEpoch();
  return useQuery({ queryKey: adminKeys.overview(epoch), queryFn: getOverview, enabled, refetchInterval: 60_000, staleTime: 15_000, retry: false });
}

export function useAdminAction<T>(fn: () => Promise<T>) {
  const qc = useQueryClient();
  return useMutation({ mutationFn: fn, onSuccess: () => qc.invalidateQueries({ queryKey: [ADMIN_ROOT, "overview"] }) });
}

export function useMarkAdminRead() {
  const qc = useQueryClient();
  return useMutation({ mutationFn: (id: string) => markAdminRead(id), onSuccess: () => qc.invalidateQueries({ queryKey: [ADMIN_ROOT, "overview"] }) });
}
