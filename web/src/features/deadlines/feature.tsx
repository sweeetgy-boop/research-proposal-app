import type { FeatureManifest } from "@/app/feature";

/** 기한 관리 (ADR 0096) — 과제 폴더의 규정 기한 패널(근거 조항·생략 가능·덧붙임)과 내 과제 전체 기한 화면 `/deadlines`.
 *  서버 스위치 이름은 `deadlines`(`config/deadlines.yaml enabled`). 메뉴 자리는 없다 — 과제 폴더의 동작 버튼에서 간다.
 *  기한 알림은 서버가 하루 한 번 알림함으로 보낸다(화면 쪽 일 없음). */
export const feature: FeatureManifest = {
  id: "deadlines",
  routes: [{ path: "/deadlines", auth: "login", crumb: "내 과제 기한", lazy: () => import("./DeadlineBoard") }],
  projectPanels: [{ id: "deadlines", lazy: () => import("./DeadlinePanel"), order: 10 }],
  projectActions: [{ id: "deadlines-all", label: "내 과제 전체 기한 보기", to: () => "/deadlines", order: 90 }],
};
