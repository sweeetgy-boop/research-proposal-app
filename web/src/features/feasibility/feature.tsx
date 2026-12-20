import type { FeatureManifest } from "@/app/feature";
import {
  hasProposal,
  REVIEW_KIND,
  SELF_CHECK_KIND,
  selfCheckPath,
} from "./model";

/** 제안서 검토 = 연구과제 타당성 검토서 (ADR 0094). 서버 스위치 이름은 `feasibility`(`config/feasibility.yaml enabled`).
 *  사번 계정 전용(서버도 403 으로 확인한다). 과제 폴더에는 [제출 전 자가 점검](등급 없음)과 [타당성 검토서 만들기]를 단다. */
export const feature: FeatureManifest = {
  id: "feasibility",
  menu: {
    slot: "review",
    to: "/feasibility",
    label: "제안서 검토",
    staffOnly: true,
  },
  routes: [
    {
      path: "/feasibility",
      auth: "staff",
      crumb: "제안서 검토",
      lazy: () => import("./FeasibilityList"),
    },
    {
      path: "/feasibility/self-check",
      auth: "login",
      crumb: "제출 전 자가 점검",
      lazy: () => import("./SelfCheckStart"),
    },
    {
      path: "/feasibility/:docId",
      auth: "login",
      crumb: "검토서",
      lazy: () => import("./FeasibilityDoc"),
    },
  ],
  docKinds: [
    {
      kind: REVIEW_KIND,
      label: "타당성 검토서",
      open: (doc) => `/feasibility/${doc.doc_id}`,
    },
    {
      kind: SELF_CHECK_KIND,
      label: "자가 점검",
      open: (doc) => `/feasibility/${doc.doc_id}`,
    },
  ],
  projectActions: [
    {
      id: "feasibility-self-check",
      label: "제출 전 자가 점검",
      to: selfCheckPath,
      staffOnly: true,
      when: hasProposal,
      order: 20,
    },
    {
      id: "feasibility-review",
      label: "타당성 검토서 만들기",
      to: (project) => `/feasibility?project=${encodeURIComponent(project.id)}`,
      staffOnly: true,
      when: hasProposal,
      order: 30,
    },
  ],
};
