import type { FeatureManifest } from "@/app/feature";

/** 보고서 중간·완료 (ADR 0106 덧붙임, 2026-12-21 소유자 결정) — 과제 폴더 패널 "보고서".
 *  세칙 별지 제6호서식(「연구완료 (중간) 보고서」)은 중간·완료가 같은 서식이라, 보고서를 붙일 때 "중간 보고서 / 완료 보고서"를
 *  반드시 고르고(문서 content 의 `report_phase`) 나중에 바꿀 수 있다. 연구과제 홍보문이 이 값으로 중간·종료 자료를 고른다.
 *  서버 쪽은 공용 문서 경로(`/v1/projects/{id}/docs`·`/v1/docs/{id}`) + `domain/rules/report_phase` — 별도 스위치 없이 과제 폴더를 따른다.
 *  화면은 lazy 로만 가리킨다. */
export const feature: FeatureManifest = {
  id: "reports",
  enabledKey: "projects",
  projectPanels: [{ id: "reports", lazy: () => import("./ReportPanel"), order: 40 }],
};
