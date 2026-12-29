import type { FeatureManifest } from "@/app/feature";

/** 보면서 고치는 편집 화면 (ADR 0133, 서버 ADR 0132). 서버 스위치 이름은 `editor`(`config/editor.yaml enabled`).
 *  메뉴 자리는 없다 — ④ 직접 수정과 연구계획서 화면의 [문서 모양으로 고치기]로 연다(`EditorLink`).
 *  편집기 라이브러리가 무거우니 화면은 lazy 로만 가리킨다. */
export const feature: FeatureManifest = {
  id: "editor",
  routes: [{ path: "/editor/:docRef", auth: "login", crumb: "문서 모양으로 고치기", lazy: () => import("./EditorScreen") }],
};
