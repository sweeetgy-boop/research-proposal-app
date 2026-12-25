import type { FeatureManifest } from "@/app/feature";
import { OUTCOMES_KIND, latestPlanId, proposalRunId } from "./model";

/** 예상 성과 추천 (ADR 0097). 서버 스위치 이름은 `outcomes`(`config/outcomes.yaml enabled`).
 *  메뉴 자리는 없다 — 네 자리의 패널로 연다: 과제 폴더(`projectPanels`), ② 유사과제 확인 결과 아래(`panels` slot precheck),
 *  연구계획서 화면의 연구개발비 표 아래(`panels` slot plan), ⑥ 최종 마무리(`panels` slot finalize — 체크 제안만). 로그인한 누구나(사번·공용 계정) 자기 것만. */
export const feature: FeatureManifest = {
  id: "outcomes",
  routes: [{ path: "/outcomes/:docId", auth: "login", crumb: "예상 성과(안)", lazy: () => import("./OutcomesDoc") }],
  docKinds: [{ kind: OUTCOMES_KIND, label: "예상 성과(안)", open: (doc) => `/outcomes/${doc.doc_id}` }],
  projectPanels: [
    {
      id: "outcomes",
      lazy: () => import("./ProjectPanel"),
      order: 30,
      when: (p) => proposalRunId(p) !== null || latestPlanId(p) !== null,
    },
  ],
  panels: [
    { slot: "precheck", id: "outcomes", lazy: () => import("./PrecheckPanel"), order: 30 },
    { slot: "plan", id: "outcomes", lazy: () => import("./PlanPanel"), order: 30 },
    { slot: "finalize", id: "outcomes", lazy: () => import("./FinalizePanel"), order: 30 },
  ],
};
