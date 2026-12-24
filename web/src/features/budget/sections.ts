/** 편집기 화면에 다른 기능이 끼우는 자리 (ADR 0115) — **한 줄씩만 더한다**.
 *
 *  - slot "top": 표 위(근거 한 줄·연구기간·예산과목 아래) — 유사과제 연구비 참고 같은 읽을거리
 *  - slot "bottom": 표 아래(요약 위) — 품목·산출근거 제안, 산출근거 도움말 같은 것
 *
 *  화면 코드는 `lazy` 로만 가리킨다(default export 가 `BudgetSectionProps` 를 받는 컴포넌트).
 *  끼운 조각은 `<form>` 을 쓰지 않는다(편집기 전체가 하나의 form 이다). 입력을 바꾸려면 `onChange(next)` 를 부른다 —
 *  금액·단가·수량을 만들어 넣지 않는다(모르는 값은 빈칸).
 *
 *      { id: "reference", slot: "top", lazy: () => import("./ReferencePanel") },   // 예 */
import type { ComponentType } from "react";
import type { BudgetConfig, BudgetInput, EstimateResult } from "./api";

export interface BudgetSectionProps {
  docId: string;
  version: number;
  projectId: string | null;
  runId: string | null;
  config: BudgetConfig;
  /** 지금 화면의 입력(저장 전 고침 포함) */
  input: BudgetInput;
  result: EstimateResult;
  /** 저장하지 않은 고침이 있다 */
  dirty: boolean;
  /** 고칠 수 없는 화면(공유로 열린 문서) */
  readOnly: boolean;
  onChange: (next: BudgetInput) => void;
}

export interface BudgetSection {
  id: string;
  slot: "top" | "bottom";
  /** 작은 수가 먼저(기본 100) */
  order?: number;
  lazy: () => Promise<{ default: ComponentType<BudgetSectionProps> }>;
}

export const sections: BudgetSection[] = [
  { id: "suggest", slot: "bottom", order: 10, lazy: () => import("./SuggestPanel") }, // AI 품목·산출근거 제안 (ADR 0119)
  { id: "help", slot: "bottom", order: 20, lazy: () => import("./HelpPanel") }, // 산출근거 작성 도움말 (ADR 0119)
  { id: "reference", slot: "top", lazy: () => import("./ReferencePanel") }, // 유사과제 연구비 참고 (ADR 0118)
];

export function sectionsFor(slot: BudgetSection["slot"], list: BudgetSection[] = sections): BudgetSection[] {
  return list.filter((s) => s.slot === slot).sort((a, b) => (a.order ?? 100) - (b.order ?? 100));
}
