import type { FeatureManifest } from "@/app/feature";
import { DOC_KIND, DOC_LABEL, editorPath, proposals } from "./model";

/** 제안서 "예상 연구비(안)" (ADR 0115). 서버 스위치 이름은 `budget`(`config/budget.yaml enabled`).
 *  ⑥ 최종 마무리 화면에는 별첨 패널(ADR 0117)을 건다.
 *  메뉴 자리는 없다 — 과제 폴더의 "예상 연구비(안)" 패널에서 제안서마다 [산출내역 쓰기·열기]. 로그인한 누구나(사번·공용 계정)
 *  자기 제안서에서. 화면은 lazy 로만 가리킨다. */
export const feature: FeatureManifest = {
  id: "budget",
  routes: [{ path: "/budget/:docId", auth: "login", crumb: "예상 연구비(안)", lazy: () => import("./BudgetDoc") }],
  docKinds: [{ kind: DOC_KIND, label: DOC_LABEL, open: (doc) => editorPath(doc.doc_id) }],
  projectPanels: [{ id: "budget", lazy: () => import("./ProjectPanel"), order: 35, when: (project) => proposals(project).length > 0 }],
  panels: [{ slot: "finalize", id: "budget-appendix", lazy: () => import("./FinalizePanel"), order: 50 }],
};
