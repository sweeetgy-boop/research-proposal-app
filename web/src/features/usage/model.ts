/** 사용 실적 화면의 순수 계산 (ADR 0101) — 칸 이름, 기간 바로 고르기, 입력 확인, 막대 높이. */
import type { UsageGroup, UsageReport, UsageSeriesRow } from "./api";

export const GROUP_LABEL: Record<UsageGroup, string> = { day: "일", week: "주", month: "월" };
const WEEKDAY = ["일", "월", "화", "수", "목", "금", "토"];
const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/;
export const MAX_DAYS = 366;

function parts(iso: string): { y: number; m: number; d: number; w: number } {
  const [y, m, d] = iso.split("-").map(Number) as [number, number, number];
  return { y, m, d, w: new Date(Date.UTC(y, m - 1, d)).getUTCDay() };
}

/** 한국 날짜 오늘(YYYY-MM-DD) — 기기 시간대와 관계없이 */
export function kstToday(now: number = Date.now()): string {
  return new Date(now + 9 * 3_600_000).toISOString().slice(0, 10);
}

export function addDays(iso: string, days: number): string {
  const { y, m, d } = parts(iso);
  return new Date(Date.UTC(y, m - 1, d + days)).toISOString().slice(0, 10);
}

export function daysBetween(since: string, until: string): number {
  const a = parts(since);
  const b = parts(until);
  return Math.round((Date.UTC(b.y, b.m - 1, b.d) - Date.UTC(a.y, a.m - 1, a.d)) / 86_400_000) + 1;
}

/** 오늘까지 최근 n일 */
export function lastDays(days: number, today: string = kstToday()): { since: string; until: string } {
  return { since: addDays(today, -(days - 1)), until: today };
}

/** 묶음 칸 이름 — 일 "12. 14.(월)", 주 "12. 14.~12. 20.", 월 "2026년 12월"(잘린 달은 날짜를 붙인다).
 *  withYear(기간이 해를 넘길 때)면 일·주에도 연도를 붙인다 — "2026. 12. 31.(목)", "2026. 12. 28.~2027. 1. 3." */
export function bucketLabel(row: Pick<UsageSeriesRow, "start" | "end">, group: UsageGroup, withYear = false): string {
  const a = parts(row.start);
  const b = parts(row.end);
  const ya = withYear ? `${a.y}. ` : "";
  const yb = withYear ? `${b.y}. ` : "";
  if (group === "day") return `${ya}${a.m}. ${a.d}.(${WEEKDAY[a.w]})`;
  if (group === "week") return `${ya}${a.m}. ${a.d}.~${yb}${b.m}. ${b.d}.`;
  const lastDay = new Date(Date.UTC(a.y, a.m, 0)).getUTCDate();
  const whole = a.d === 1 && b.d === lastDay;
  return whole ? `${a.y}년 ${a.m}월` : `${a.y}년 ${a.m}월 ${a.d}~${b.d}일`;
}

/** 기간이 해를 넘기는가 — 칸 이름에 연도를 붙일지 */
export function crossesYear(period: { since: string; until: string }): boolean {
  return period.since.slice(0, 4) !== period.until.slice(0, 4);
}

/** 입력한 기간의 문제 — 없으면 null. 서버도 다시 본다(여기는 [조회] 전에 알려 줄 뿐) */
export function periodProblem(since: string, until: string): string | null {
  if (!since || !until) return "시작일과 끝일을 모두 넣어 주십시오.";
  if (!ISO_DATE.test(since) || !ISO_DATE.test(until)) return "날짜를 2026-12-01 꼴로 넣어 주십시오.";
  if (since > until) return "시작일이 끝일보다 늦습니다.";
  if (daysBetween(since, until) > MAX_DAYS) return `한 번에 ${MAX_DAYS}일까지 볼 수 있습니다.`;
  return null;
}

/** 작업 문서(제안서 밖) 건수 합 — 과제 폴더가 꺼져 셀 수 없으면 null */
export function workDocTotal(report: UsageReport): number | null {
  if (!report.work_docs) return null;
  return report.documents.filter((d) => d.kind !== "proposal").reduce((n, d) => n + (d.count ?? 0), 0);
}

/** 막대 하나의 값 = 그 칸에 만든 제안서 + 작업 문서 */
export function madeIn(row: UsageSeriesRow): number {
  return row.proposals + (row.documents ?? 0);
}

/** 막대 높이(0~100 %) — 가장 큰 칸이 100. 0건 칸은 0 */
export function barPercents(rows: UsageSeriesRow[]): number[] {
  const values = rows.map(madeIn);
  const top = Math.max(0, ...values);
  return values.map((v) => (top > 0 ? Math.round((v / top) * 100) : 0));
}

export const countText = (n: number | null | undefined): string => (n === null || n === undefined ? "—" : n.toLocaleString("ko-KR"));
