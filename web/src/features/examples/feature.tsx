import type { FeatureManifest } from "@/app/feature";

/** 예시 과제 (ADR 0130) — 지어낸 과제 하나로 미리 써 둔 문서를 읽기만 한다. 메뉴 자리는 없고 연구 작업실 홈의
 *  [예시 보기](`features/home/HomeHero`)로 연다. 서버 스위치 이름은 `examples`(`config/examples.yaml enabled`).
 *  화면은 lazy 로만 가리킨다(이 파일은 첫 화면 묶음에 들어간다). */
export const feature: FeatureManifest = {
  id: "examples",
  routes: [
    { path: "/examples", auth: "login", crumb: "예시 보기", lazy: () => import("./ExampleScreen") },
    { path: "/examples/:id", auth: "login", crumb: "예시 보기", lazy: () => import("./ExampleScreen") },
  ],
};
