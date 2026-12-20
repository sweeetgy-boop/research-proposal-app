import type { FeatureManifest } from "@/app/feature";

/** 성과 홍보문 초안 (ADR 0106) — 완료 과제의 공시 요약문 하나를 골라 보도자료·사내 소식·영상 대본 초안을 만든다.
 *  서버 스위치 이름은 `promo`(`config/promo.yaml enabled`). 로그인한 누구나 — 고를 수 있는 것은 공개된 공시 요약문뿐이다.
 *  화면은 lazy 로만 가리킨다(이 파일은 첫 화면 묶음에 들어간다). */
export const feature: FeatureManifest = {
  id: "promo",
  menu: { slot: "promo", to: "/promo", label: "성과 홍보문" },
  routes: [
    { path: "/promo", auth: "login", crumb: "성과 홍보문", lazy: () => import("./PromoList") },
    { path: "/promo/:id", auth: "login", crumb: "초안", lazy: () => import("./PromoDoc") },
  ],
  docKinds: [{ kind: "promo", label: "성과 홍보문", open: (doc) => `/promo/${doc.doc_id}` }],
  // 완료 단계 과제의 폴더에서만 — 공시 요약문은 과제가 끝난 뒤에 나온다
  projectActions: [
    {
      id: "promo-new",
      label: "성과 홍보문 만들기",
      to: (project) => `/promo?project=${encodeURIComponent(project.id)}`,
      when: (project) => project.stage === "done",
      order: 80,
    },
  ],
};
