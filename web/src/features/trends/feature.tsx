import type { FeatureManifest } from "@/app/feature";

/** 연구동향보고서 (ADR 0100) — 주제 한 줄로 요청한 시점에 찾은 자료만 써서 만든다(미리 쌓지 않는다).
 *  서버 스위치 이름은 `trends`(`config/trends.yaml enabled`). 로그인한 누구나 — 공용 계정은 사내 전용 자료가 빠진다.
 *  화면은 lazy 로만 가리킨다(이 파일은 첫 화면 묶음에 들어간다). */
export const feature: FeatureManifest = {
  id: "trends",
  menu: { slot: "trends", to: "/trends", label: "연구동향보고서" },
  routes: [
    { path: "/trends", auth: "login", crumb: "연구동향보고서", lazy: () => import("./TrendList") },
    { path: "/trends/:id", auth: "login", crumb: "보고서", lazy: () => import("./TrendReport") },
  ],
  docKinds: [{ kind: "trend_report", label: "연구동향보고서", open: (doc) => `/trends/${doc.doc_id}` }],
  projectActions: [
    { id: "trends-new", label: "연구동향보고서 만들기", to: (project) => `/trends?project=${encodeURIComponent(project.id)}`, order: 50 },
  ],
};
