/** 알림 API (ADR 0093) — `/v1/notifications…`. 본인 알림함과 알림 설정만 다룬다. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { request } from "@/api/client";
import { useSessionEpoch } from "./sessionTag";

const V = "/v1";
const enc = encodeURIComponent;

export interface NotificationItem {
  id: string;
  /** deadline | share | feedback | system — 화면에는 `kind_label` 을 쓴다 */
  kind: string;
  kind_label: string;
  /** 한 줄 제목 — 앱 안 알림함에만 보인다(메일에는 실리지 않는다) */
  title: string;
  /** 앱 안 경로 */
  link: string;
  created_at: string;
  read: boolean;
}
export interface NotificationList {
  items: NotificationItem[];
  unread: number;
  total: number;
}
export interface NotifyPrefs {
  /** 본인의 사내 업무메일 주소(없으면 null) */
  email: string | null;
  mail_off: boolean;
  /** 이 계정이 메일 알림을 받을 수 있는 종류인가(사번 계정) */
  can_mail: boolean;
  /** 서버가 메일을 보낼 수 있는가 */
  mail_ready: boolean;
}
export interface NotifyPrefsIn {
  email: string | null;
  mail_off: boolean;
}

/** 뒤에서 주기적으로 읽는 요청이다 — 세션이 끝났어도(401) 화면을 로그인 창으로 바꾸지 않는다(쓰던 글을 지키려고).
 *  사용자가 다음에 무엇을 누를 때 종전처럼 로그인 창이 뜬다. */
export const listNotifications = () => request<NotificationList>(`${V}/notifications`, { keepSessionOn401: true });
export const markRead = (id: string) => request<{ ok: boolean; unread: number }>(`${V}/notifications/${enc(id)}/read`, { method: "POST" });
export const markAllRead = () => request<{ marked: number; unread: number }>(`${V}/notifications/read-all`, { method: "POST" });
export const getPrefs = () => request<NotifyPrefs>(`${V}/notifications/prefs`);
export const savePrefs = (body: NotifyPrefsIn) => request<NotifyPrefs>(`${V}/notifications/prefs`, { method: "PUT", body });

/** 캐시 키 — 끝에 로그인마다 달라지는 꼬리표(`useSessionEpoch`)가 붙는다. 다른 사람이 같은 탭에서 로그인해도
 *  앞사람의 알림·주소가 보이지 않는다 */
export const NOTIFY_ROOT = "notifications";
export const notifyKeys = {
  list: (epoch: number) => [NOTIFY_ROOT, "list", epoch] as const,
  prefs: (epoch: number) => [NOTIFY_ROOT, "prefs", epoch] as const,
};

/** 알림함을 다시 읽는 간격 — 화면을 열어 둔 동안 새 알림이 종에 뜬다 */
export const POLL_MS = 60_000;

/** 본인 알림함 — 로그인했을 때만 부른다 */
export function useNotifications(enabled: boolean) {
  const epoch = useSessionEpoch();
  return useQuery({ queryKey: notifyKeys.list(epoch), queryFn: listNotifications, enabled, refetchInterval: POLL_MS, staleTime: 15_000, retry: false });
}

export function useMarkRead() {
  const qc = useQueryClient();
  const epoch = useSessionEpoch();
  return useMutation({
    mutationFn: (id: string) => markRead(id),
    onSuccess: (out, id) => {
      qc.setQueryData<NotificationList>(notifyKeys.list(epoch), (old) =>
        old ? { ...old, unread: out.unread, items: old.items.map((i) => (i.id === id ? { ...i, read: true } : i)) } : old,
      );
    },
  });
}

export function useMarkAllRead() {
  const qc = useQueryClient();
  const epoch = useSessionEpoch();
  return useMutation({
    mutationFn: markAllRead,
    onSuccess: () => {
      qc.setQueryData<NotificationList>(notifyKeys.list(epoch), (old) =>
        old ? { ...old, unread: 0, items: old.items.map((i) => ({ ...i, read: true })) } : old,
      );
    },
  });
}

export function usePrefs() {
  const epoch = useSessionEpoch();
  return useQuery({ queryKey: notifyKeys.prefs(epoch), queryFn: getPrefs, staleTime: 0, refetchOnMount: "always" });
}

export function useSavePrefs() {
  const qc = useQueryClient();
  const epoch = useSessionEpoch();
  return useMutation({
    mutationFn: (body: NotifyPrefsIn) => savePrefs(body),
    onSuccess: (out) => qc.setQueryData(notifyKeys.prefs(epoch), out),
  });
}
