import type { FeatureManifest } from "@/app/feature";
import { hasPlan, hasProposal, PLAN_KIND, SELF_EVAL_KIND, selfEvalPath, startPath } from "./model";

/** 연구계획서 이어 쓰기 + 평가 기준 자가 점검 (ADR 0095). 서버 스위치 이름은 `plans`(`config/plans.yaml enabled`).
 *  메뉴 자리는 없다 — 과제 폴더 단추로 연다. 로그인한 누구나(사번·공용 계정) 자기 과제에서. */
export const feature: FeatureManifest = {
  id: "plans",
  routes: [
    { path: "/plans/new", auth: "login", crumb: "연구계획서로 이어 쓰기", lazy: () => import("./PlanStart") },
    { path: "/plans/:docId/self-eval", auth: "login", crumb: "평가 기준으로 자가 점검", lazy: () => import("./SelfEvalStart") },
    { path: "/plans/:docId", auth: "login", crumb: "연구계획서", lazy: () => import("./PlanDoc") },
  ],
  docKinds: [
    { kind: PLAN_KIND, label: "연구계획서", open: (doc) => `/plans/${doc.doc_id}` },
    { kind: SELF_EVAL_KIND, label: "평가 기준 자가 점검", open: (doc) => `/plans/${doc.doc_id}` },
  ],
  projectActions: [
    { id: "plans-from-proposal", label: "연구계획서로 이어 쓰기", to: startPath, when: hasProposal, order: 40 },
    { id: "plans-self-eval", label: "평가 기준으로 자가 점검", to: selfEvalPath, when: hasPlan, order: 45 },
  ],
};
