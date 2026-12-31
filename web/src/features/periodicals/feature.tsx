import type { FeatureManifest } from "@/app/feature";

/** 주간·월간 정기 보고서 (ADR 0147) — 메뉴는 없고 연구동향보고서 화면의 [주간·월간] 탭으로 들어온다.
 *  서버 스위치 이름은 `periodicals`(`config/periodicals.yaml enabled`). 보기는 로그인한 모두, 만들기는 서버가 `can_make` 로 알려 준 사람만. */
export const feature: FeatureManifest = {
  id: "periodicals",
  adminTabs: [{ id: "periodical-costs", label: "정기 보고서 비용", lazy: () => import("./CostsTab"), order: 25 }],
  routes: [
    { path: "/trends/periodicals", auth: "login", crumb: "주간·월간", lazy: () => import("./IssueList") },
    { path: "/trends/periodicals/:id", auth: "login", crumb: "정기 보고서", lazy: () => import("./IssueScreen") },
  ],
};
