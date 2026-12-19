import type { FeatureManifest } from "@/app/feature";

/** 작성 가이드 — 로그인 없이 열린다 */
export const feature: FeatureManifest = {
  id: "guide",
  menu: { slot: "guide", to: "/guide", label: "작성 가이드" },
  routes: [{ path: "/guide", auth: "public", crumb: "작성 가이드", lazy: () => import("@/routes/Guide") }],
};
