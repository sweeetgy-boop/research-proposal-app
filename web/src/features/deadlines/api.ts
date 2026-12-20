/** 기한 관리 API (ADR 0096) — `/v1/deadlines…`. 남은 날 수(`days_left`)는 서버가 셈한 값만 쓴다(화면에서 날짜를 셈하지 않는다). */
import { useQuery } from "@tanstack/react-query";
import { request } from "@/api/client";
import { keys } from "@/api/hooks";

const V = "/v1";
const enc = encodeURIComponent;

/** 규정 기한 한 줄 */
export interface ResearchDeadline {
  key: string;
  /** kickoff | progress | midterm | final_briefing | completion_report */
  kind: string;
  label: string;
  /** YYYY-MM-DD */
  date: string;
  /** 오늘부터 남은 날 수(지났으면 음수) — 서버가 셈한 값 */
  days_left: number;
  /** 근거 조항(조항 번호) */
  basis: string;
  /** 규정이 생략을 허용한 기한 */
  optional: boolean;
  /** 덧붙임(앱의 해석·주의) */
  note: string;
  /** 기한을 셈한 기준일(중간보고회의 50% 경과 시점) — 날짜 값만 오고 표기는 화면이 `formatDay` 로 */
  reference?: { label: string; date: string } | null;
}

/** 과제 하나의 기한 표 — `GET /v1/deadlines/projects/{id}` */
export interface ProjectDeadlines {
  project_id: string;
  started_on: string | null;
  due_on: string | null;
  today: string;
  deadlines: ResearchDeadline[];
  /** 날짜가 모자라 셈하지 못한 기한이 있을 때의 안내(없으면 빈 글자) */
  hint: string;
  notes: string[];
}

export interface BoardRow extends ResearchDeadline {
  project_id: string;
  project_title: string;
}

/** 내 과제 전체의 다가오는 기한 — `GET /v1/deadlines` */
export interface DeadlineBoard {
  today: string;
  deadlines: BoardRow[];
  undated: { project_id: string; project_title: string; hint: string }[];
  truncated: boolean;
  notes: string[];
}

export interface DeadlineRule {
  kind: string;
  label: string;
  formula: string;
  basis: string;
  needs: string[];
  /** 규정에 없어 앱이 정한 것(없으면 빈 글자) */
  app_reading: string;
}

export interface DeadlineRules {
  rules: DeadlineRule[];
  notes: string[];
}

export const getProjectDeadlines = (id: string) => request<ProjectDeadlines>(`${V}/deadlines/projects/${enc(id)}`);
export const getDeadlineBoard = () => request<DeadlineBoard>(`${V}/deadlines`);
export const getDeadlineRules = () => request<DeadlineRules>(`${V}/deadlines/rules`);

/** 캐시 키 — 제안서 목록 키 아래에 둔다(제안서를 만들면 과제와 함께 새로 읽는다). 과제 하나의 표는 날짜가 키에 들어가
 *  과제 폴더에서 착수일·완료예정일을 고치면 저절로 새로 읽는다 */
export const deadlineKeys = {
  board: [...keys.runs, "deadlines", "board"] as const,
  rules: ["deadlines", "rules"] as const,
  project: (id: string, started: string | null | undefined, due: string | null | undefined) =>
    [...keys.runs, "deadlines", "project", id, started ?? "", due ?? ""] as const,
};

export function useProjectDeadlines(id: string, started: string | null | undefined, due: string | null | undefined) {
  return useQuery({
    queryKey: deadlineKeys.project(id, started, due),
    queryFn: () => getProjectDeadlines(id),
    enabled: id !== "",
    staleTime: 0,
  });
}

export function useDeadlineBoard() {
  return useQuery({ queryKey: deadlineKeys.board, queryFn: getDeadlineBoard, staleTime: 0, refetchOnMount: "always" });
}

export function useDeadlineRules() {
  return useQuery({ queryKey: deadlineKeys.rules, queryFn: getDeadlineRules, staleTime: 5 * 60_000 });
}
