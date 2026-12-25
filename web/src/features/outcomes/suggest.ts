/** 예상 성과(안) 패널 공용 — 문구·[받기] 호출 (ADR 0097). */
import { useAiCall } from "@/lib/useAiCall";
import { suggestOutcomes, useAfterOutcomes, type OutcomesView, type SuggestBody } from "./api";
import { SHOWN_NAME } from "./model";

export const PANEL_TITLE = SHOWN_NAME;
export const PLAN_HINT =
  "고른 것만 제안서·연구계획서에 넣을 수 있습니다. 제안서에는 과제 폴더에서 넣고, 연구계획서에는 연구계획서를 만든 뒤 연구계획서 화면의 '예상 성과(안)'에서 [기대효과·활용방안에 넣기]를 누르십시오.";

export const WHAT_COMES =
  "성과물의 이름(안)을 추천합니다. 특허·논문은 각 0~5개, 매뉴얼·규정·시제품 같은 다른 종류는 0~3개이고, 맞는 것이 없으면 추천하지 않습니다.";

export const SAVE_CHOICES_FIRST = "고른 것을 먼저 저장해 주십시오. 저장한 것으로 제안합니다.";
export const SAVE_PLAN_FIRST = "연구계획서에 저장하지 않은 고침이 있습니다. 계획서를 먼저 저장해 주십시오.";

/** [예상 성과(안) 받기] — 이때만 검색·AI. 시간 제한 없이 기다리고 경과 초와 [취소] */
export function useSuggest(onDone?: (view: OutcomesView) => void) {
  const after = useAfterOutcomes();
  return useAiCall(async (body: SuggestBody, signal: AbortSignal) => {
    const out = await suggestOutcomes(body, signal);
    after(out.outcomes);
    onDone?.(out.outcomes);
    return out.outcomes;
  });
}

