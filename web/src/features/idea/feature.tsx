import type { FeatureManifest } from "@/app/feature";

/** 새 제안서(①~③ 입력 흐름) — 화면은 App.tsx 의 `/new…` 그대로, 메뉴 자리만 차지한다 */
export const feature: FeatureManifest = {
  id: "proposal-new",
  menu: { slot: "new", to: "/new", label: "새 제안서" },
};
