/** 사용 실적 API (ADR 0101) — `GET /v1/admin/usage`(관리자 토큰만). 응답은 건수뿐이다 — 사람·제목·본문은 오지 않는다. */
import { useQuery } from "@tanstack/react-query";
import { request } from "@/api/client";
import { useSessionEpoch } from "@/features/notifications/sessionTag";

export type UsageGroup = "day" | "week" | "month";

export interface UsageQuery {
  since?: string;
  until?: string;
  group?: UsageGroup;
  includeTest?: boolean;
}

export interface UsageSeriesRow {
  start: string;
  end: string;
  users: number;
  proposals: number;
  /** 작업 문서 만든 건수 — 과제 폴더가 꺼져 있으면 null */
  documents: number | null;
}

export interface UsageReport {
  period: { since: string; until: string; group: UsageGroup; days: number };
  include_test: boolean;
  work_docs: boolean;
  users: { total: number; staff: number; guest: number; admin: number };
  proposals: { created: number; finalized: number };
  documents: { kind: string; label: string; count: number | null }[];
  features: { feature: string; label: string; count: number | null }[];
  /** 오류·건의 기능이 꺼져 있으면 null */
  feedback: { bug: number; idea: number } | null;
  series: UsageSeriesRow[];
}

export function usagePath(q: UsageQuery): string {
  const params = new URLSearchParams();
  if (q.since) params.set("since", q.since);
  if (q.until) params.set("until", q.until);
  if (q.group) params.set("group", q.group);
  if (q.includeTest) params.set("include_test", "true");
  const text = params.toString();
  return `/v1/admin/usage${text ? `?${text}` : ""}`;
}

export const getUsage = (q: UsageQuery) => request<UsageReport>(usagePath(q));

export const USAGE_ROOT = "usage";
/** 끝의 꼬리표는 로그인마다 달라진다 — 관리자가 로그아웃한 뒤 같은 탭의 다음 사람에게 숫자가 보이지 않게 */
export const usageKeys = {
  report: (q: UsageQuery, epoch: number) => [USAGE_ROOT, "admin", q.since ?? "", q.until ?? "", q.group ?? "", !!q.includeTest, epoch] as const,
};

export function useUsage(q: UsageQuery) {
  const epoch = useSessionEpoch();
  return useQuery({
    queryKey: usageKeys.report(q, epoch),
    queryFn: () => getUsage(q),
    staleTime: 30_000,
    retry: false,
  });
}
