import type { FeatureManifest } from "@/app/feature";
import { sourcesOf } from "./model";

/** 특허 문서 3종 (ADR 0104) — 선행기술 조사서 → 직무발명 신고서 초안 → 특허 명세서·청구항 초안.
 *  서버 스위치 이름은 `patents`(`config/patents.yaml enabled`). 로그인한 누구나(공용 계정은 사내 전용 자료가 빠진다).
 *  모든 문서는 변리사 검토용 초안 — 출원 서류로 바로 쓰는 기능은 없다. 화면은 lazy 로만 가리킨다.
 *  과제 폴더의 [특허 출원 완료] 표시 패널(E1)은 모든 과제에 보인다(앱 밖에서 출원한 특허도 표시). */
export const feature: FeatureManifest = {
  id: "patents",
  menu: { slot: "patents", to: "/patents", label: "특허 문서" },
  routes: [
    { path: "/patents", auth: "login", crumb: "특허 문서", lazy: () => import("./PatentList") },
    { path: "/patents/:id", auth: "login", crumb: "특허 문서", lazy: () => import("./PatentDoc") },
  ],
  docKinds: [
    { kind: "prior_art", label: "선행기술 조사서", open: (doc) => `/patents/${doc.doc_id}` },
    { kind: "invention_disclosure", label: "직무발명 신고서 초안", open: (doc) => `/patents/${doc.doc_id}` },
    { kind: "patent_spec", label: "특허 명세서·청구항 초안", open: (doc) => `/patents/${doc.doc_id}` },
  ],
  projectActions: [
    {
      id: "patents-new",
      label: "특허 문서 만들기",
      to: (project) => `/patents?project=${encodeURIComponent(project.id)}`,
      when: (project) => sourcesOf(project).length > 0,
      order: 60,
    },
  ],
  projectPanels: [{ id: "patent-filing", lazy: () => import("./FilingPanel"), order: 40 }],
};
