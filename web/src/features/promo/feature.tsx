import type { FeatureManifest } from "@/app/feature";

/** 연구과제 홍보문 (ADR 0106, 덧붙임 — 시작·중간·종료) — 보도자료·사내 소식·영상 대본 초안.
 *  기능 id·주소·문서 종류는 처음 이름(`promo`) 그대로 — 이름표만 "연구과제 홍보문"이라 기존 문서·주소·즐겨찾기가 그대로 열린다.
 *  서버 스위치 이름은 `promo`(`config/promo.yaml enabled`). 로그인한 누구나.
 *  과제 폴더 [홍보문 만들기]는 모든 과제 단계에서 — 화면이 과제 단계에 맞는 홍보 단계를 기본으로 고르고 바꿀 수 있다.
 *  관리자 화면 탭 "원문공개 확인" — 원문공개 칸 없는 공시 요약문을 건별로 종료 단계 목록에 넣는다(관리자 토큰만, 서버도 403).
 *  화면은 lazy 로만 가리킨다(이 파일은 첫 화면 묶음에 들어간다). */
export const feature: FeatureManifest = {
  id: "promo",
  menu: { slot: "promo", to: "/promo", label: "연구과제 홍보문" },
  routes: [
    { path: "/promo", auth: "login", crumb: "연구과제 홍보문", lazy: () => import("./PromoList") },
    { path: "/promo/:id", auth: "login", crumb: "초안", lazy: () => import("./PromoDoc") },
  ],
  docKinds: [{ kind: "promo", label: "연구과제 홍보문", open: (doc) => `/promo/${doc.doc_id}` }],
  projectActions: [
    {
      id: "promo-new",
      label: "홍보문 만들기",
      to: (project) => `/promo?project=${encodeURIComponent(project.id)}`,
      order: 80,
    },
  ],
  adminTabs: [{ id: "promo-disclosure", label: "원문공개 확인", lazy: () => import("./DisclosureTab"), order: 60 }],
};
